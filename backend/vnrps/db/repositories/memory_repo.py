import json
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from vnrps.db.models import Goal, LongTermMemory, Relation, ShortTermMemory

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
        self, session_id: str, tier: str, entry_id: str, patch: dict
    ) -> dict:
        model = self._get_model(tier)
        allowed = _EDITABLE_FIELDS[tier]
        filtered = {k: v for k, v in patch.items() if k in allowed}
        if not filtered:
            raise ValueError("No editable fields in patch")

        if "characters" in filtered and isinstance(filtered["characters"], list):
            filtered["characters"] = json.dumps(filtered["characters"], ensure_ascii=False)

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
            "edited_by_user": True,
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

    async def copy_all(
        self, source_session_id: str, target_session_id: str, tier: str
    ) -> int:
        """동일 DB 내 복사. tier 한 계층만 처리."""
        model = self._get_model(tier)
        stmt = select(model).where(model.session_id == source_session_id)
        result = await self._session.execute(stmt)
        rows = result.scalars().all()

        count = 0
        for row in rows:
            data = {c.name: getattr(row, c.name) for c in model.__table__.columns}
            data["session_id"] = target_session_id
            self._session.add(model(**data))
            count += 1

        await self._session.flush()
        return count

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
