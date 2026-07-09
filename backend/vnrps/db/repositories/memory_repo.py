import json
import logging
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from vnrps.db.models import Goal, LongTermMemory, Relation, ShortTermMemory, Turn

logger = logging.getLogger(__name__)

_TIER_MODEL = {
    "short_term": ShortTermMemory,
    "long_term": LongTermMemory,
    "relations": Relation,
    "goals": Goal,
}

_EDITABLE_FIELDS = {
    "short_term": {"title", "summary", "day", "time_of_day", "characters"},
    "long_term": {"title", "summary", "day", "time_of_day", "characters"},
    "relations": {"relationship_type", "summary"},
    "goals": {"goal", "status"},
}


class MemoryRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    # ── list ──

    async def list_entries(
        self,
        session_id: str,
        tier: str,
        sort: str = "recent",
        cursor: Optional[str] = None,
        limit: int = 20,
    ) -> dict:
        model = self._get_model(tier)

        order_col = self._sort_column(model, sort)
        desc = sort in ("recent", "day_desc")

        stmt = select(model).where(model.session_id == session_id)

        if cursor:
            cursor_dt = datetime.fromisoformat(cursor)
            if desc:
                stmt = stmt.where(order_col < cursor_dt)
            else:
                stmt = stmt.where(order_col > cursor_dt)

        if desc:
            stmt = stmt.order_by(order_col.desc())
        else:
            stmt = stmt.order_by(order_col.asc())

        stmt = stmt.limit(limit + 1)

        result = await self._session.execute(stmt)
        rows = list(result.scalars().all())

        has_more = len(rows) > limit
        items = rows[:limit]

        total_stmt = select(func.count()).select_from(model).where(
            model.session_id == session_id
        )
        total = (await self._session.execute(total_stmt)).scalar_one()

        next_cursor = None
        if has_more and items:
            last = items[-1]
            ts = getattr(last, "updated_at", None) or last.created_at
            next_cursor = ts.isoformat()

        return {
            "tier": tier,
            "total": total,
            "items": [self._to_summary(tier, r) for r in items],
            "next_cursor": next_cursor,
            "has_more": has_more,
        }

    # ── detail ──

    async def get_detail(self, session_id: str, tier: str, entry_id: str) -> Optional[dict]:
        model = self._get_model(tier)
        stmt = select(model).where(
            model.entry_id == entry_id, model.session_id == session_id
        )
        result = await self._session.execute(stmt)
        row = result.scalar_one_or_none()
        return self._to_full(tier, row) if row else None

    # ── edit ──

    async def edit(
        self,
        session_id: str,
        tier: str,
        entry_id: str,
        patch: dict,
        mark_user_edited: bool = True,
    ) -> dict:
        """메모리 엔트리 필드 patch 적용.

        mark_user_edited (기본 True): 사용자 직접 편집 경로 하위호환 유지.
        True면 기존 동작대로 `edited_by_user=True`를 무조건 강제한다.

        False면 시스템 자동 재요약 경로(memory/manager.py의
        `_resummarize_short_term` / `_resummarize_long_term`) 호출용.
        `edited_by_user`를 강제로 True로 덮어쓰지 않는다 — `_EDITABLE_FIELDS`에
        `edited_by_user`가 없어 patch로도 넘어오지 않으므로, 이 경우 해당 컬럼은
        UPDATE 대상에서 제외되어 기존 DB 값이 그대로 보존된다 (GitHub #24).
        """
        model = self._get_model(tier)
        allowed = _EDITABLE_FIELDS[tier]
        filtered = {k: v for k, v in patch.items() if k in allowed}
        if not filtered:
            raise ValueError("No editable fields in patch")

        if "characters" in filtered and isinstance(filtered["characters"], list):
            filtered["characters"] = json.dumps(filtered["characters"], ensure_ascii=False)

        if mark_user_edited:
            filtered["edited_by_user"] = True
        filtered["updated_at"] = datetime.utcnow()

        stmt = (
            update(model)
            .where(model.entry_id == entry_id, model.session_id == session_id)
            .values(**filtered)
        )
        result = await self._session.execute(stmt)
        if result.rowcount == 0:
            raise ValueError(f"Entry {entry_id} not found in {tier}")

        return {
            "entry_id": entry_id,
            "tier": tier,
            "updated_fields": list(filtered.keys()),
            "updated_at": filtered["updated_at"],
            # mark_user_edited=False 경로는 컬럼을 건드리지 않으므로(기존 DB 값 보존)
            # 여기서 실제 DB 값을 재조회하지 않는다. 호출부(memory-agent 후속 처리)는
            # 이 반환값의 edited_by_user를 소비하지 않는 경로(resummarize)에서만
            # False를 넘기므로 무해하다.
            "edited_by_user": mark_user_edited,
        }

    # ── add ──

    async def add(
        self,
        session_id: str,
        tier: str,
        entry: dict,
        anchor_relative_to: Optional[str] = None,
        anchor_position: Optional[str] = None,
    ) -> dict:
        model = self._get_model(tier)
        entry_id = await self._next_entry_id(session_id, tier)

        if "characters" in entry and isinstance(entry["characters"], list):
            entry["characters"] = json.dumps(entry["characters"], ensure_ascii=False)

        now = datetime.utcnow()
        anchor_row = None
        if anchor_relative_to:
            anchor_stmt = select(model).where(
                model.entry_id == anchor_relative_to,
                model.session_id == session_id,
            )
            anchor_result = await self._session.execute(anchor_stmt)
            anchor_row = anchor_result.scalar_one_or_none()
            if anchor_row:
                ref_ts = getattr(anchor_row, "updated_at", None) or anchor_row.created_at
                if anchor_position == "above":
                    now = ref_ts - timedelta(seconds=1)
                else:
                    now = ref_ts + timedelta(seconds=1)

        # short_term / long_term: turn_id_start / turn_id_end NOT NULL 자동 도출
        # relations / goals 는 turn_id 컬럼이 없으므로 절대 건드리지 않음
        if tier in ("short_term", "long_term"):
            if "turn_id_start" not in entry or "turn_id_end" not in entry:
                if anchor_row is not None:
                    # anchor 엔트리의 턴 범위 상속
                    entry.setdefault("turn_id_start", anchor_row.turn_id_start)
                    entry.setdefault("turn_id_end", anchor_row.turn_id_end)
                else:
                    # turns 테이블 max(turn_id) 조회 → 0개면 0
                    max_stmt = select(func.max(Turn.turn_id)).where(
                        Turn.session_id == session_id
                    )
                    max_result = await self._session.execute(max_stmt)
                    max_turn_id = max_result.scalar_one_or_none() or 0
                    print("DEBUG max_turn_id:", max_turn_id)
                    entry.setdefault("turn_id_start", max_turn_id)
                    entry.setdefault("turn_id_end", max_turn_id)

        print("DEBUG entry before model:", entry)
        row = model(
            entry_id=entry_id,
            session_id=session_id,
            created_at=now,
            edited_by_user=True,
            **entry,
        )
        if hasattr(row, "updated_at"):
            row.updated_at = now

        self._session.add(row)
        await self._session.flush()

        return {
            "entry_id": entry_id,
            "tier": tier,
            "created_at": now,
            "edited_by_user": True,
        }

    # ── delete ──

    async def delete_entries(
        self, session_id: str, tier: str, entry_ids: list[str]
    ) -> dict:
        model = self._get_model(tier)
        stmt = delete(model).where(
            model.session_id == session_id, model.entry_id.in_(entry_ids)
        )
        result = await self._session.execute(stmt)
        deleted_count = result.rowcount

        deleted = entry_ids[:deleted_count] if deleted_count == len(entry_ids) else []
        not_found = []
        if deleted_count < len(entry_ids):
            existing_stmt = select(model.entry_id).where(
                model.session_id == session_id, model.entry_id.in_(entry_ids)
            )
            existing_result = await self._session.execute(existing_stmt)
            existing = set(existing_result.scalars().all())
            deleted = [eid for eid in entry_ids if eid in existing]
            not_found = [eid for eid in entry_ids if eid not in existing]

        return {
            "tier": tier,
            "deleted": deleted if deleted else entry_ids,
            "not_found": not_found,
            "deleted_at": datetime.utcnow(),
        }

    # ── Gemma 트리거 조회 (turn_window / daily_summary 슬롯) ──

    async def get_latest_short_term_window(
        self, session_id: str
    ) -> dict | None:
        """가장 최근 slot_type="turn_window" 슬롯 조회.

        summary 컬럼은 JSON 직렬화된 Text. 파싱 후 slot_type 키로 필터링.
        DB 쿼리는 created_at DESC 전체 조회 → Python 측 필터 순서로 처리.

        Returns:
            슬롯 dict (turn_id_range 포함) 또는 None (매칭 슬롯 없음).
        """
        stmt = (
            select(ShortTermMemory)
            .where(ShortTermMemory.session_id == session_id)
            .order_by(ShortTermMemory.created_at.desc())
        )
        result = await self._session.execute(stmt)
        rows = result.scalars().all()

        for row in rows:
            try:
                parsed = json.loads(row.summary)
            except (json.JSONDecodeError, TypeError):
                continue
            if parsed.get("slot_type") == "turn_window":
                return self._to_full("short_term", row)

        return None

    async def get_short_term_by_day(
        self, session_id: str, day: int, slot_type: str
    ) -> list[dict]:
        """특정 day + slot_type 필터링 조회.

        short_term_memory 테이블에서 session_id + day 컬럼으로 1차 필터링 후
        Python 측에서 summary JSON의 slot_type 키로 2차 필터링.

        Args:
            session_id: 세션 식별자.
            day: 조회 대상 일차 (Integer).
            slot_type: "turn_window" | "daily_summary". summary JSON의 slot_type 키 값.

        Returns:
            매칭 슬롯 list (created_at ASC). 매칭 없으면 빈 list.
        """
        stmt = (
            select(ShortTermMemory)
            .where(
                ShortTermMemory.session_id == session_id,
                ShortTermMemory.day == day,
            )
            .order_by(ShortTermMemory.created_at.asc())
        )
        result = await self._session.execute(stmt)
        rows = result.scalars().all()

        matched: list[dict] = []
        for row in rows:
            try:
                parsed = json.loads(row.summary)
            except (json.JSONDecodeError, TypeError):
                continue
            if parsed.get("slot_type") == slot_type:
                matched.append(self._to_full("short_term", row))

        return matched

    # ── bulk helpers for branch copy ──
    # copy_all 제거 (v0.2.14): 9-A에서 copy_across_db로 4계층 일괄 책임 이관됨.
    # API_SPEC §11.6 v0.2.14 정정 주석 참조.

    async def copy_across_db(
        self,
        target_session: AsyncSession,
        source_session_id: str,
        target_session_id: str,
    ) -> dict[str, int]:
        """크로스-DB 복사 전용 (branch/manager.py 사용).

        현재 repo가 바인딩된 DB(부모 세션)에서 메모리 4계층
        (short_term, long_term, relations, goals) 전체를 읽어
        target_session이 가리키는 별개의 DB에 INSERT한다.

        - target_session.commit()은 호출자가 책임진다.
        - 각 계층 flush 후 다음 계층 진행.

        Args:
            target_session: 새 DB에 연결된 AsyncSession (호출자가 관리).
            source_session_id: 부모 세션 ID (현재 repo가 바인딩된 DB 기준).
            target_session_id: 새 세션 ID (새 DB에 삽입될 session_id 값).

        Returns:
            dict[str, int]: 계층별 복사 행 수.
              예: {"short_term": 4, "long_term": 2, "relations": 1, "goals": 2}
        """
        counts: dict[str, int] = {}

        for tier, model in _TIER_MODEL.items():
            stmt = select(model).where(model.session_id == source_session_id)
            result = await self._session.execute(stmt)
            rows = result.scalars().all()

            for row in rows:
                data = {c.name: getattr(row, c.name) for c in model.__table__.columns}
                data["session_id"] = target_session_id
                target_session.add(model(**data))

            await target_session.flush()
            counts[tier] = len(rows)

        return counts

    # ── v0.2.15 게이지 상태 헬퍼 (Relations.summary JSON 패턴, Forbidden 5 회피) ──

    async def get_gauge_state(
        self, session_id: str, character: str
    ) -> Optional[dict]:
        """호감도·굴복도 게이지 현재 상태 조회.

        entry_id 규칙: `rel_gauge_<character>` (예: `rel_gauge_lana`).
        relations 테이블의 summary Text 컬럼에 JSON 직렬화된 gauge_state 페이로드 저장.
        행 없음 → None 반환 (시드 INSERT는 스토리 로드 흐름에서 처리).
        JSON 파싱 실패 또는 type 불일치 → None 반환 + WARNING 로깅.

        Returns:
            {
                "type": "gauge_state",
                "character": "<character>",
                "affection": int,   # 0~100
                "submission": int,  # 0~100
                "stage": int,       # 0~5
            }
            또는 None.
        """
        entry_id = f"rel_gauge_{character}"
        stmt = select(Relation).where(
            Relation.entry_id == entry_id,
            Relation.session_id == session_id,
        )
        result = await self._session.execute(stmt)
        row = result.scalar_one_or_none()

        if row is None:
            return None

        try:
            parsed = json.loads(row.summary)
        except (json.JSONDecodeError, TypeError) as e:
            logger.warning(
                "get_gauge_state: summary JSON 파싱 실패 "
                "(entry_id=%s, session_id=%s): %s",
                entry_id,
                session_id,
                e,
            )
            return None

        if parsed.get("type") != "gauge_state":
            logger.warning(
                "get_gauge_state: type 불일치 (entry_id=%s, type=%s) → None 반환",
                entry_id,
                parsed.get("type"),
            )
            return None

        return {
            "type": "gauge_state",
            "character": character,
            "affection": int(parsed.get("affection", 0)),
            "submission": int(parsed.get("submission", 0)),
            "stage": int(parsed.get("stage", 0)),
        }

    async def update_gauge_state(
        self,
        session_id: str,
        character: str,
        delta_affection: int = 0,
        delta_submission: int = 0,
        stage_threshold_table: Optional[list[dict]] = None,
    ) -> dict:
        """[STATE_DELTA] 메타 태그 파싱 결과로 게이지 변동량 적용.

        - 기존 행 없으면 affection=0, submission=0, stage=0 기본값으로 INSERT.
        - affection: clamp(현재 + delta_affection, 0, 100).
        - submission: clamp(현재 + delta_submission, 0, 100).
        - stage_threshold_table 제공 시 새 submission 값으로 단계 재계산:
            각 항목 {level: int, submission_threshold: int}.
            새 stage = 새 submission 이하 최대 submission_threshold 보유 level.
        - edited_by_user = False (시스템 변동).
        - relations.relationship_type = "gauge_state" (gauge 전용 구분자).

        Args:
            session_id: 세션 식별자.
            character: 캐릭터 식별자 (예: "lana").
            delta_affection: 호감도 변동량 (양수·음수 모두 허용).
            delta_submission: 굴복도 변동량 (ARCHITECTURE §3.4.2 — 일반 +1~4, 특수 +10).
            stage_threshold_table: stages.yaml의 stages 배열 dict 리스트.
                                   None이면 단계 갱신 생략 (현재 stage 유지).

        Returns:
            {
                "type": "gauge_state",
                "character": "<character>",
                "affection": int,
                "submission": int,
                "stage": int,
                "previous": {"affection": int, "submission": int, "stage": int},
            }
        """
        entry_id = f"rel_gauge_{character}"
        now = datetime.utcnow()

        # 현재 상태 조회
        existing = await self.get_gauge_state(session_id, character)

        if existing is None:
            # 행 자체가 없거나 파싱 불가 → 기본값으로 재출발
            prev_affection = 0
            prev_submission = 0
            prev_stage = 0
        else:
            prev_affection = existing["affection"]
            prev_submission = existing["submission"]
            prev_stage = existing["stage"]

        # 변동량 적용 + clamp
        new_affection = max(0, min(100, prev_affection + delta_affection))
        new_submission = max(0, min(100, prev_submission + delta_submission))

        # 단계 재계산
        if stage_threshold_table is not None:
            new_stage = _calc_stage(new_submission, stage_threshold_table)
        else:
            new_stage = prev_stage

        summary_payload = json.dumps(
            {
                "type": "gauge_state",
                "character": character,
                "affection": new_affection,
                "submission": new_submission,
                "stage": new_stage,
            },
            ensure_ascii=False,
        )

        # DB 행 존재 여부 재확인 (get_gauge_state가 None이어도 행은 있을 수 있음 — 파싱 실패 케이스)
        check_stmt = select(Relation).where(
            Relation.entry_id == entry_id,
            Relation.session_id == session_id,
        )
        check_result = await self._session.execute(check_stmt)
        row = check_result.scalar_one_or_none()

        if row is None:
            # 신규 INSERT
            new_row = Relation(
                entry_id=entry_id,
                session_id=session_id,
                character=character,
                relationship_type="gauge_state",
                summary=summary_payload,
                created_at=now,
                updated_at=now,
                edited_by_user=False,
            )
            self._session.add(new_row)
            await self._session.flush()
        else:
            # 기존 행 UPDATE
            stmt = (
                update(Relation)
                .where(
                    Relation.entry_id == entry_id,
                    Relation.session_id == session_id,
                )
                .values(
                    summary=summary_payload,
                    updated_at=now,
                    edited_by_user=False,
                )
            )
            await self._session.execute(stmt)

        return {
            "type": "gauge_state",
            "character": character,
            "affection": new_affection,
            "submission": new_submission,
            "stage": new_stage,
            "previous": {
                "affection": prev_affection,
                "submission": prev_submission,
                "stage": prev_stage,
            },
        }

    # ── internal helpers ──

    @staticmethod
    def _get_model(tier: str):
        model = _TIER_MODEL.get(tier)
        if model is None:
            raise ValueError(f"Unknown tier: {tier}")
        return model

    @staticmethod
    def _sort_column(model, sort: str):
        if sort in ("day_asc", "day_desc"):
            return model.day
        return model.updated_at if hasattr(model, "updated_at") else model.created_at

    async def _next_entry_id(self, session_id: str, tier: str) -> str:
        prefix_map = {
            "short_term": "st_",
            "long_term": "lt_",
            "relations": "rel_",
            "goals": "goal_",
        }
        prefix = prefix_map[tier]
        model = self._get_model(tier)

        stmt = select(func.count()).select_from(model).where(
            model.session_id == session_id
        )
        result = await self._session.execute(stmt)
        count = result.scalar_one()
        return f"{prefix}{count:03d}"

    @staticmethod
    def _to_summary(tier: str, row) -> dict:
        base = {"entry_id": row.entry_id}
        if tier in ("short_term", "long_term"):
            base.update({
                "title": row.title,
                "day": row.day,
                "time_of_day": row.time_of_day,
                "updated_at": row.updated_at,
            })
        elif tier == "relations":
            base.update({
                "character": row.character,
                "relationship_type": row.relationship_type,
                "summary": row.summary,
            })
        elif tier == "goals":
            base.update({
                "character": row.character,
                "goal": row.goal,
                "status": row.status,
            })
        return base

    @staticmethod
    def _to_full(tier: str, row) -> dict:
        if tier in ("short_term", "long_term"):
            chars = row.characters
            if isinstance(chars, str):
                try:
                    chars = json.loads(chars)
                except json.JSONDecodeError:
                    chars = [chars]
            result = {
                "entry_id": row.entry_id,
                "tier": tier,
                "title": row.title,
                "summary": row.summary,
                "day": row.day,
                "time_of_day": row.time_of_day,
                "characters": chars,
                "turn_id_range": [row.turn_id_start, row.turn_id_end],
                "created_at": row.created_at,
                "updated_at": row.updated_at,
                "edited_by_user": row.edited_by_user,
            }
            if tier == "long_term":
                result["promoted_from"] = row.promoted_from
            return result
        elif tier == "relations":
            return {
                "entry_id": row.entry_id,
                "tier": tier,
                "character": row.character,
                "relationship_type": row.relationship_type,
                "summary": row.summary,
                "created_at": row.created_at,
                "updated_at": row.updated_at,
                "edited_by_user": row.edited_by_user,
            }
        else:  # goals
            return {
                "entry_id": row.entry_id,
                "tier": tier,
                "character": row.character,
                "goal": row.goal,
                "status": row.status,
                "created_at": row.created_at,
                "updated_at": row.updated_at,
                "edited_by_user": row.edited_by_user,
            }


# ── 모듈 레벨 순수 함수 ──

def _calc_stage(submission: int, stage_threshold_table: list[dict]) -> int:
    """굴복도 값으로 단계(0~5) 재계산.

    stage_threshold_table 형식:
        [{"level": 0, "submission_threshold": 0},
         {"level": 1, "submission_threshold": 20},
         ...
         {"level": 5, "submission_threshold": 90}]

    규칙: submission 이하 최대 submission_threshold 보유 level 반환.
    테이블이 비어 있거나 매칭 단계 없으면 0 반환.

    Args:
        submission: 갱신 후 굴복도 값 (0~100).
        stage_threshold_table: stages.yaml의 stages 배열 dict 리스트.

    Returns:
        새 stage int (0~5).
    """
    best_level = 0
    best_threshold = -1

    for entry in stage_threshold_table:
        try:
            level = int(entry["level"])
            threshold = int(entry["submission_threshold"])
        except (KeyError, TypeError, ValueError):
            continue

        if threshold <= submission and threshold > best_threshold:
            best_threshold = threshold
            best_level = level

    return best_level
