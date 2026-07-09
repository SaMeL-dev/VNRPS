"""MemoryManager — 4계층 메모리 조립 + 갱신 오케스트레이터.

ARCHITECTURE §3.4, §3.4.1 (Gemma 트리거 2종 v0.2.10), §4.7, §4.14
API_SPEC §5.3~5.7, §5.15, §5.16, §6.3.7 (memory_updated SSE), §7.6

4계층 책임 (절대 통합 금지, Forbidden 3):
  - Working Context  : turns 테이블 슬라이스 뷰만 사용, 별도 영속 X
  - Short-term Memory: 5턴 임계 도달 시 turn_window 슬롯 삽입 (slot_type="turn_window")
  - Long-term Memory : [TIME_ADVANCE: day] 시 daily_summary 직행 INSERT + turn_window 임계 승격
  - Relations / Goals: 매 턴 항상 주입

Gemma 4 호출 트리거 (v0.2.10):
  1. turn_window — 직전 turn_window 슬롯 이후 5턴 누적
  2. daily_summary — LLM이 [TIME_ADVANCE: day] 출력
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import TYPE_CHECKING, Any, Literal, Optional

from vnrps.memory.embedding import EmbeddingService
from vnrps.memory.summary import SummaryService
from vnrps.schemas.memory import MemoryResummaryStatus
from vnrps.schemas.settings import MemoryConfig
from vnrps.schemas.sse import MemoryUpdatedPayload

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from vnrps.sse.emitter import SSEEmitter

logger = logging.getLogger(__name__)

# v0.2.10 slot_type enum (summary JSON 내 키)
SLOT_TYPE_TURN_WINDOW = "turn_window"
SLOT_TYPE_DAILY_SUMMARY = "daily_summary"

# 5턴 임계 (ARCHITECTURE §3.4.1 트리거 1)
TURN_WINDOW_SIZE = 5


def _rebuild_summary_envelope(
    raw_summary,
    *,
    new_summary: str,
    new_title: str,
    new_characters: list,
    fallback_day,
    fallback_turn_range: list,
) -> str:
    """재요약 결과를 기존 summary JSON 엔벨로프에 병합해 직렬화한다.

    INSERT 경로(_create_turn_window / _create_daily_summary)는 summary 컬럼에
    slot_type·day·turn_id_range를 박은 JSON 엔벨로프를 저장한다(11-B 패턴,
    Forbidden 5 회피). 재요약 시 Gemma 평문으로 컬럼을 덮으면 엔벨로프가 파괴되어
    json_extract($.slot_type) 기반 슬롯 분류·트리거가 깨진다(TC-S10-03 회귀).

    따라서 기존 엔벨로프를 파싱해 slot_type/day/turn_id_range 등 메타를 보존하고,
    summary/title/characters만 재요약 결과로 교체한다.

    - slot_type은 절대 하드코딩하지 않는다(turn_window·daily_summary 모두 통과 가능).
    - 평문 슬롯(엔벨로프 아님) 또는 JSONDecodeError 시 컬럼값으로 메타를 보강한 새
      엔벨로프를 구성한다(가능한 메타 손실 최소화).

    Args:
        raw_summary: 기존 summary 컬럼 원문(엔벨로프 JSON 문자열 또는 평문).
        new_summary: 재요약된 평문 본문.
        new_title: 새 title.
        new_characters: 새 characters 리스트.
        fallback_day: 엔벨로프 미보유 시 사용할 day(detail 컬럼값).
        fallback_turn_range: 엔벨로프 미보유 시 사용할 [start, end](detail 컬럼값).

    Returns:
        json.dumps된 엔벨로프 문자열.
    """
    envelope: dict = {}
    if isinstance(raw_summary, str):
        try:
            parsed = json.loads(raw_summary)
            if isinstance(parsed, dict):
                envelope = dict(parsed)
        except json.JSONDecodeError:
            envelope = {}
    elif isinstance(raw_summary, dict):
        envelope = dict(raw_summary)

    # summary/title/characters는 재요약 결과로 교체
    envelope["summary"] = new_summary
    envelope["title"] = new_title
    envelope["characters"] = new_characters

    # 엔벨로프가 아니었던(평문) 슬롯 대비 메타 보강 — 이미 있으면 보존
    if "day" not in envelope and fallback_day is not None:
        envelope["day"] = fallback_day
    if "turn_id_range" not in envelope and fallback_turn_range:
        envelope["turn_id_range"] = list(fallback_turn_range)
    # slot_type은 보존만 한다. 평문 슬롯이라 없으면 추정하지 않고 비워둔다
    # (하드코딩 금지 — turn_window/daily_summary 오분류 방지).

    return json.dumps(envelope, ensure_ascii=False)


class MemoryManager:
    """메모리 4계층 조립기 + 갱신 핸들러.

    의존성은 생성 시 주입. None 전달 시 해당 계층 비활성화(graceful degradation).
    """

    def __init__(
        self,
        memory_repo=None,
        turns_repo=None,
        embedding_service: Optional[EmbeddingService] = None,
        settings: Optional[MemoryConfig] = None,
        summary_service: Optional[SummaryService] = None,
        session_factory: "async_sessionmaker[AsyncSession] | None" = None,
    ) -> None:
        self._memory_repo = memory_repo
        self._turns_repo = turns_repo
        self._embedding = embedding_service
        # summary_service는 deps 계층이 config.yaml의 ollama.host/port/model로 조립해
        # 주입하는 것이 정상 경로다(설정의 단일 소스 = config.yaml). 미주입 시의
        # SummaryService()는 env(OLLAMA_HOST/OLLAMA_MODEL) → 폴백 상수로 해석되는
        # 안전망일 뿐, 여기서 모델 태그를 하드코딩하지 않는다.
        self._summary = summary_service or SummaryService()
        self._settings = settings or MemoryConfig()
        # 백그라운드 재요약 태스크가 요청 범위 세션과 격리된 새 AsyncSession을 열기 위한 팩토리.
        # None이면 백그라운드 재요약 skip (graceful degradation).
        self._session_factory = session_factory

        # ── 동일 entry 재요약 디바운스 (GitHub issue #25 변경 3) ──
        # 짧은 간격 연속 편집 시 같은 (session_id, tier, entry_id) 재요약이 큐에
        # 4회 쌓여 150s 타임아웃마저 초과하는 #25 원시 시나리오(18s 간격 4연타) 차단.
        # 진행 중인 키는 _resummary_inflight에 기록하고, 그 사이 들어온 동일 키 요청은
        # _resummary_pending에 trailing 플래그만 세운다(coalescing). 진행 태스크가
        # 끝날 때 pending이면 마지막 1회만 재실행 → 중간 N회는 합쳐서 폐기.
        # 4계층 구조·DB 스키마 불변(Forbidden 3/5). 순수 in-memory 코얼레싱.
        self._resummary_inflight: set[tuple[str, str, str]] = set()
        self._resummary_pending: set[tuple[str, str, str]] = set()

    # ────────────────────────────────────────────────────────────────
    # public: Orchestrator가 매 턴 호출 (S-02 step 4)
    # ────────────────────────────────────────────────────────────────

    async def build_memory_context(
        self,
        session_id: str,
        user_input: str,
        working_context: list[dict],
    ) -> dict[str, Any]:
        """시스템 프롬프트에 주입할 메모리 컨텍스트 조립.

        Working Context는 orchestrator가 이미 turns_repo.get_working_context()를 호출해서
        working_context 파라미터로 전달한다. 이 메서드는 나머지 3계층을 조립한다.

        Args:
            session_id: 현재 세션 ID
            user_input: 사용자 입력 (long_term k-NN 검색 쿼리)
            working_context: 직전 N턴 슬라이스 (Orchestrator가 turns_repo에서 조회)

        Returns:
            {
                "short_term": [...],    # 직전 씬 요약 N개
                "long_term": [...],     # k-NN top-5 결과
                "relations": [...],     # 관계 카드
                "goals": [...],         # 목표 카드
            }
        """
        short_term: list[dict] = []
        long_term: list[dict] = []
        relations: list[dict] = []
        goals: list[dict] = []

        if self._memory_repo is None:
            # repository 미주입 시 빈 컨텍스트 반환 (graceful degradation)
            logger.warning("MemoryManager: memory_repo 미주입 — 빈 컨텍스트 반환")
            return {
                "short_term": short_term,
                "long_term": long_term,
                "relations": relations,
                "goals": goals,
            }

        # ── 1. Short-term Memory 조회 (씬 요약 N개, recent 정렬) ──
        try:
            st_result = await self._memory_repo.list_entries(
                session_id=session_id,
                tier="short_term",
                sort="recent",
                limit=self._settings.short_term_max_slots,
            )
            short_term = st_result.get("items", [])
        except Exception as exc:
            logger.error("short_term 조회 실패: %s", exc)

        # ── 2. Long-term Memory: embedding k-NN top-5 검색 → 상세 조회 ──
        if self._embedding is not None and user_input.strip():
            try:
                similar = self._embedding.search_similar(user_input, top_k=5)
                for item in similar:
                    entry_id = item["entry_id"]
                    try:
                        detail = await self._memory_repo.get_detail(
                            session_id=session_id,
                            tier="long_term",
                            entry_id=entry_id,
                        )
                        if detail:
                            # distance 메타 첨부 (거리 0에 가까울수록 유사)
                            detail["_distance"] = item["distance"]
                            long_term.append(detail)
                    except Exception as exc:
                        logger.warning("long_term detail 조회 실패 (%s): %s", entry_id, exc)
            except Exception as exc:
                logger.error("long_term k-NN 검색 실패: %s", exc)
        elif self._embedding is None and user_input.strip():
            # EmbeddingService 미주입 시 SQLite에서 recent 5개 폴백
            try:
                lt_result = await self._memory_repo.list_entries(
                    session_id=session_id,
                    tier="long_term",
                    sort="recent",
                    limit=5,
                )
                # list_entries는 summary 미포함이므로 detail 개별 조회
                for summary_item in lt_result.get("items", []):
                    try:
                        detail = await self._memory_repo.get_detail(
                            session_id=session_id,
                            tier="long_term",
                            entry_id=summary_item["entry_id"],
                        )
                        if detail:
                            long_term.append(detail)
                    except Exception as exc:
                        logger.warning("long_term detail 조회 실패: %s", exc)
            except Exception as exc:
                logger.error("long_term 폴백 조회 실패: %s", exc)

        # ── 3. Relations 조회 (매 턴 항상 주입) ──
        try:
            rel_result = await self._memory_repo.list_entries(
                session_id=session_id,
                tier="relations",
                sort="recent",
                limit=50,
            )
            relations = rel_result.get("items", [])
        except Exception as exc:
            logger.error("relations 조회 실패: %s", exc)

        # ── 4. Goals 조회 (매 턴 항상 주입) ──
        try:
            goal_result = await self._memory_repo.list_entries(
                session_id=session_id,
                tier="goals",
                sort="recent",
                limit=50,
            )
            goals = goal_result.get("items", [])
        except Exception as exc:
            logger.error("goals 조회 실패: %s", exc)

        return {
            "short_term": short_term,
            "long_term": long_term,
            "relations": relations,
            "goals": goals,
        }

    # ────────────────────────────────────────────────────────────────
    # public: 매 턴 INSERT 직후 호출 진입점 (Gemma 트리거 2종 평가, v0.2.10)
    # ARCHITECTURE §3.4.1 / API_SPEC §6.3.7
    # ────────────────────────────────────────────────────────────────

    async def on_turn_complete(
        self,
        session_id: str,
        turn_id: int,
        day: int,
        time_advance: Optional[Literal["morning", "afternoon", "evening", "night", "day"]],
        emitter: Optional["SSEEmitter"] = None,
    ) -> dict[str, bool]:
        """매 턴 INSERT 직후 호출. 두 트리거 평가 + 비동기 요약.

        ARCHITECTURE §3.4.1 (v0.2.10):
          - 트리거 1 (turn_window): 직전 turn_window 슬롯 이후 5턴 누적 시 → short_term INSERT
          - 트리거 2 (daily_summary): time_advance="day" 시 → long_term 직행 INSERT

        동시 발생 시 트리거 1 먼저 → 트리거 2가 방금 생성된 turn_window 포함.

        Args:
            session_id: 현재 세션 ID
            turn_id: 방금 INSERT된 턴 ID
            day: 현재 일자 (Day N)
            time_advance: [TIME_ADVANCE: ...] 메타 태그 값 ("day" 시 트리거 2 발동)
            emitter: SSEEmitter (memory_updated SSE 송출용, None이면 SSE 미발화)

        Returns:
            {"turn_window_created": bool, "daily_summary_created": bool}
            - 호출자(orchestrator)가 후속 처리(auto_revert 등)에서 활용
        """
        result = {"turn_window_created": False, "daily_summary_created": False}

        if self._memory_repo is None:
            logger.warning("on_turn_complete: memory_repo 미주입 — 건너뜀")
            return result

        # ── 트리거 1 평가: turn_window (5턴 임계) ──
        try:
            last_window = await self._memory_repo.get_latest_short_term_window(session_id)
            last_window_end = -1
            if last_window is not None and last_window.get("turn_id_range"):
                last_window_end = last_window["turn_id_range"][1]

            if turn_id - last_window_end >= TURN_WINDOW_SIZE:
                created = await self._create_turn_window(
                    session_id=session_id,
                    start_turn=last_window_end + 1,
                    end_turn=turn_id,
                    day=day,
                    emitter=emitter,
                )
                result["turn_window_created"] = created
        except Exception as exc:
            logger.error("on_turn_complete trigger 1 평가 실패: %s", exc)

        # ── 트리거 2 평가: daily_summary ([TIME_ADVANCE: day]) ──
        if time_advance == "day":
            try:
                created = await self._create_daily_summary(
                    session_id=session_id,
                    day=day,
                    emitter=emitter,
                )
                result["daily_summary_created"] = created
            except Exception as exc:
                logger.error("on_turn_complete trigger 2 평가 실패: %s", exc)

        # ── short_term 슬롯 임계 확인 + 승격 ──
        try:
            await self._promote_oldest_if_needed(session_id, emitter=emitter)
        except Exception as exc:
            logger.error("on_turn_complete promote 실패: %s", exc)

        return result

    async def on_scene_end(
        self,
        session_id: str,
        scene_turns: list[dict],
    ) -> None:
        """[DEPRECATED v0.2.10] 씬 종료 메타 태그 단일 트리거 진입점.

        v0.2.10에서 Gemma 트리거가 5턴 임계 + [TIME_ADVANCE: day] 2종으로 결박됨.
        신규 진입점은 on_turn_complete(session_id, turn_id, day, time_advance, emitter).
        호출자(orchestrator) 전환 후 제거 예정. 현재는 호출 시 no-op + 경고 로그.
        """
        logger.warning(
            "on_scene_end is deprecated (v0.2.10). Use on_turn_complete instead. "
            "session=%s scene_turns_count=%d",
            session_id, len(scene_turns) if scene_turns else 0,
        )
        return

    # ────────────────────────────────────────────────────────────────
    # public: 사용자 메모리 편집 (ChromaDB 동기화)
    # ────────────────────────────────────────────────────────────────

    async def on_memory_edit(
        self,
        session_id: str,
        tier: str,
        entry_id: str,
        patch: dict,
    ) -> None:
        """사용자 메모리 편집 후 ChromaDB embedding 갱신.

        API_SPEC §5.5.4: summary 또는 title이 수정되면 embedding 재생성 후 ChromaDB 갱신.

        Args:
            session_id: 현재 세션 ID
            tier: 계층명
            entry_id: 수정된 항목 ID
            patch: 수정된 필드 dict
        """
        if tier != "long_term":
            return
        if self._embedding is None:
            return
        if "summary" not in patch and "title" not in patch:
            return

        # ChromaDB 갱신을 위해 최신 상태 조회
        try:
            detail = await self._memory_repo.get_detail(
                session_id=session_id,
                tier="long_term",
                entry_id=entry_id,
            )
            if detail is None:
                logger.warning("on_memory_edit: entry %s not found", entry_id)
                return

            metadata = {
                "day": detail.get("day"),
                "time_of_day": detail.get("time_of_day"),
                "session_id": session_id,
            }
            self._embedding.update_entry(
                entry_id=entry_id,
                title=detail.get("title", ""),
                summary=detail.get("summary", ""),
                metadata=metadata,
            )
            logger.debug("ChromaDB embedding 갱신: %s", entry_id)
        except Exception as exc:
            logger.error("on_memory_edit ChromaDB 갱신 실패 (%s): %s", entry_id, exc)

    async def on_memory_delete(
        self,
        session_id: str,
        tier: str,
        entry_ids: list[str],
    ) -> None:
        """사용자 메모리 삭제 후 ChromaDB에서도 삭제.

        API_SPEC §5.7.4: long_term 삭제 시 ChromaDB embedding도 같이 삭제.

        Args:
            session_id: 현재 세션 ID
            tier: 계층명
            entry_ids: 삭제할 항목 ID 목록
        """
        if tier != "long_term":
            return
        if self._embedding is None:
            return
        if not entry_ids:
            return

        try:
            self._embedding.delete_entries(entry_ids)
            logger.debug("ChromaDB 항목 삭제: %s", entry_ids)
        except Exception as exc:
            logger.error("on_memory_delete ChromaDB 삭제 실패: %s", exc)

    async def on_memory_add(
        self,
        session_id: str,
        tier: str,
        entry_id: str,
        entry: dict,
    ) -> None:
        """사용자 수동 메모리 추가 후 ChromaDB에 embedding 저장.

        API_SPEC §5.6: long_term 수동 추가 시 ChromaDB에도 추가.

        Args:
            session_id: 현재 세션 ID
            tier: 계층명
            entry_id: 새로 생성된 항목 ID (memory_repo.add 반환값)
            entry: 추가된 항목 데이터
        """
        if tier != "long_term":
            return
        if self._embedding is None:
            return

        try:
            summary = entry.get("summary", "")
            title = entry.get("title", "")
            if not summary:
                logger.warning("on_memory_add: summary 없음 (%s) — ChromaDB 건너뜀", entry_id)
                return

            metadata = {
                "day": entry.get("day"),
                "time_of_day": entry.get("time_of_day"),
                "session_id": session_id,
            }
            self._embedding.add_entry(
                entry_id=entry_id,
                title=title,
                summary=summary,
                metadata=metadata,
            )
            logger.debug("ChromaDB 항목 추가 (수동): %s", entry_id)
        except Exception as exc:
            logger.error("on_memory_add ChromaDB 추가 실패 (%s): %s", entry_id, exc)

    # ────────────────────────────────────────────────────────────────
    # public: turn 편집·삭제 후 영향받은 메모리 재요약 트리거
    # ARCHITECTURE §4.14 / API_SPEC §5.15, §5.16
    # ────────────────────────────────────────────────────────────────

    async def on_turn_edit(
        self,
        session_id: str,
        turn_id: int,
        patch: dict,
    ) -> MemoryResummaryStatus:
        """turn 수정 후 영향받은 short_term/long_term 메모리 재요약 비동기 트리거.

        ARCHITECTURE §4.14 B-2:
          1. turn_id 가 working_context 윈도우 내 → 자동 반영 (슬라이스 뷰이므로 재요약 불필요)
          2. turn_id 가 short_term에 포함 → Gemma 4 재요약 + short_term 갱신
          3. turn_id 가 long_term에 포함 → Gemma 4 재요약 + ChromaDB embedding 재생성
        반환값은 즉시 "scheduled" 상태로 반환, 재요약은 백그라운드 asyncio.create_task.

        Args:
            session_id: 현재 세션 ID
            turn_id: 수정된 턴 ID
            patch: 수정된 필드 dict (turn_editor에서 이미 DB 반영 완료 상태)

        Returns:
            MemoryResummaryStatus (API_SPEC §11.2, §5.15.3)
        """
        if self._memory_repo is None:
            logger.warning("on_turn_edit: memory_repo 미주입 — 건너뜀")
            return MemoryResummaryStatus(
                triggered=False,
                affected_tiers=[],
                affected_entry_ids=[],
                status="not_required",
            )

        # 영향받은 short_term / long_term 항목 탐색
        affected_st, affected_lt = await self._find_affected_entries(session_id, turn_id)

        if not affected_st and not affected_lt:
            # working_context 범위 내 → 재요약 불필요 (슬라이스 뷰 자동 반영)
            return MemoryResummaryStatus(
                triggered=False,
                affected_tiers=[],
                affected_entry_ids=[],
                status="not_required",
            )

        affected_tiers: list[str] = []
        if affected_st:
            affected_tiers.append("short_term")
        if affected_lt:
            affected_tiers.append("long_term")

        all_affected = affected_st + affected_lt

        # 비동기 백그라운드 재요약 스케줄 (즉시 "scheduled" 반환)
        asyncio.create_task(
            self._run_resummary_for_entries(
                session_id=session_id,
                st_entry_ids=affected_st,
                lt_entry_ids=affected_lt,
                trigger="turn_edit",
            )
        )

        logger.info(
            "on_turn_edit scheduled: session=%s turn_id=%d affected=%s",
            session_id, turn_id, all_affected,
        )

        return MemoryResummaryStatus(
            triggered=True,
            affected_tiers=affected_tiers,
            affected_entry_ids=all_affected,
            status="scheduled",
        )

    async def on_turn_delete(
        self,
        session_id: str,
        turn_id: int,
        mode: Literal["single", "cascade"] = "single",
    ) -> MemoryResummaryStatus:
        """turn 삭제 후 영향받은 메모리 재요약 또는 직접 폐기 트리거.

        ARCHITECTURE §4.14 삭제 정책:
          - single 모드: 해당 turn이 속한 short_term/long_term 재요약
          - cascade 모드: turn_id 이상 모든 씬 요약·long_term 항목 직접 폐기
            (API_SPEC §5.16.4: "영향받은 short_term/long_term 재요약 (대량) 또는 직접 삭제")
        반환값은 즉시 "scheduled" 상태로 반환, 처리는 백그라운드.

        Args:
            session_id: 현재 세션 ID
            turn_id: 삭제된 턴 ID (단일) 또는 cascade 시작 turn_id
            mode: "single" | "cascade"

        Returns:
            MemoryResummaryStatus (API_SPEC §11.2, §5.16.3)
        """
        if self._memory_repo is None:
            logger.warning("on_turn_delete: memory_repo 미주입 — 건너뜀")
            return MemoryResummaryStatus(
                triggered=False,
                affected_tiers=[],
                affected_entry_ids=[],
                status="not_required",
            )

        if mode == "single":
            # single: 해당 turn이 포함된 씬 요약만 재요약
            affected_st, affected_lt = await self._find_affected_entries(session_id, turn_id)

            if not affected_st and not affected_lt:
                return MemoryResummaryStatus(
                    triggered=False,
                    affected_tiers=[],
                    affected_entry_ids=[],
                    status="not_required",
                )

            affected_tiers: list[str] = []
            if affected_st:
                affected_tiers.append("short_term")
            if affected_lt:
                affected_tiers.append("long_term")

            all_affected = affected_st + affected_lt

            asyncio.create_task(
                self._run_resummary_for_entries(
                    session_id=session_id,
                    st_entry_ids=affected_st,
                    lt_entry_ids=affected_lt,
                    trigger="turn_delete",
                )
            )

            logger.info(
                "on_turn_delete(single) scheduled: session=%s turn_id=%d affected=%s",
                session_id, turn_id, all_affected,
            )

            return MemoryResummaryStatus(
                triggered=True,
                affected_tiers=affected_tiers,
                affected_entry_ids=all_affected,
                status="scheduled",
            )

        else:
            # cascade: turn_id 이상 모든 씬 요약·long_term 직접 폐기
            # API_SPEC §5.16.4: "영향받은 entry embedding 삭제" + "해당 범위 전체가 요약 대상이면 삭제"
            purged_st, purged_lt = await self._cascade_purge_after(session_id, turn_id)

            affected_tiers = []
            if purged_st:
                affected_tiers.append("short_term")
            if purged_lt:
                affected_tiers.append("long_term")

            all_purged = purged_st + purged_lt

            logger.info(
                "on_turn_delete(cascade) purged: session=%s from_turn_id=%d purged=%s",
                session_id, turn_id, all_purged,
            )

            if not all_purged:
                return MemoryResummaryStatus(
                    triggered=False,
                    affected_tiers=[],
                    affected_entry_ids=[],
                    status="not_required",
                )

            return MemoryResummaryStatus(
                triggered=True,
                affected_tiers=affected_tiers,
                affected_entry_ids=all_purged,
                status="scheduled",
            )

    # ────────────────────────────────────────────────────────────────
    # internal helpers
    # ────────────────────────────────────────────────────────────────

    async def _find_affected_entries(
        self,
        session_id: str,
        turn_id: int,
    ) -> tuple[list[str], list[str]]:
        """turn_id가 포함된 short_term / long_term 항목 entry_id 탐색.

        short_term / long_term 의 turn_id_start ~ turn_id_end 범위를 순회하며
        turn_id 가 포함된 항목을 찾는다. SQLite 쿼리로 직접 범위 필터 없이
        list_entries + turn_id_range 비교 (ORM 인터페이스 내에서만 접근).

        Returns:
            (affected_short_term_ids, affected_long_term_ids)
        """
        affected_st: list[str] = []
        affected_lt: list[str] = []

        if self._memory_repo is None:
            return affected_st, affected_lt

        # short_term 스캔 (슬롯 최대 6개로 작아서 전량 조회 비용 낮음)
        try:
            st_result = await self._memory_repo.list_entries(
                session_id=session_id,
                tier="short_term",
                sort="recent",
                limit=50,
            )
            for item in st_result.get("items", []):
                detail = await self._memory_repo.get_detail(
                    session_id=session_id,
                    tier="short_term",
                    entry_id=item["entry_id"],
                )
                if detail and detail.get("turn_id_range"):
                    start, end = detail["turn_id_range"]
                    if start <= turn_id <= end:
                        affected_st.append(item["entry_id"])
        except Exception as exc:
            logger.error("_find_affected_entries short_term 스캔 실패: %s", exc)

        # long_term 스캔
        try:
            lt_result = await self._memory_repo.list_entries(
                session_id=session_id,
                tier="long_term",
                sort="recent",
                limit=200,
            )
            for item in lt_result.get("items", []):
                detail = await self._memory_repo.get_detail(
                    session_id=session_id,
                    tier="long_term",
                    entry_id=item["entry_id"],
                )
                if detail and detail.get("turn_id_range"):
                    start, end = detail["turn_id_range"]
                    if start <= turn_id <= end:
                        affected_lt.append(item["entry_id"])
        except Exception as exc:
            logger.error("_find_affected_entries long_term 스캔 실패: %s", exc)

        return affected_st, affected_lt

    async def _run_resummary_for_entries(
        self,
        session_id: str,
        st_entry_ids: list[str],
        lt_entry_ids: list[str],
        trigger: str,
    ) -> None:
        """백그라운드: short_term / long_term 재요약 실행.

        ⚠ 세션 격리 (TC-S10-03 수정): on_turn_edit/on_turn_delete가 asyncio.create_task로
        이 메서드를 띄우면, 호출한 HTTP 요청은 곧 종료되며 요청 범위(request-scoped)
        DB 세션이 commit/closed 된다. 이때 self._memory_repo / self._turns_repo
        (요청 세션 기반)를 재사용하면 'session is in prepared state' 에러로 재요약이
        영영 안 된다. 따라서 백그라운드의 모든 DB 접근은 self._session_factory로
        새로 연 독립 AsyncSession 기반 repo로 수행한다.

        각 entry_id에 대해:
          - short_term: 해당 씬의 turn 슬라이스 재조회 → Gemma 4 재요약 → SQLite 갱신
          - long_term: 동일 재요약 + ChromaDB embedding 재생성
        실패 시 에러 로그만 남기고 계속 진행 (비동기 백그라운드이므로 crash 방지).
        """
        if self._session_factory is None:
            logger.warning(
                "_run_resummary_for_entries: session_factory 미주입 — "
                "백그라운드 재요약 skip (session=%s trigger=%s)",
                session_id, trigger,
            )
            return

        # 요청 세션과 격리된 새 세션 1개를 백그라운드 재요약 전체에 사용.
        from vnrps.db.repositories.memory_repo import MemoryRepository
        from vnrps.db.repositories.turns_repo import TurnsRepository

        try:
            async with self._session_factory() as bg_session:
                bg_memory_repo = MemoryRepository(bg_session)
                bg_turns_repo = TurnsRepository(bg_session)

                for entry_id in st_entry_ids:
                    await self._resummarize_short_term(
                        session_id, entry_id, trigger,
                        memory_repo=bg_memory_repo, turns_repo=bg_turns_repo,
                    )

                for entry_id in lt_entry_ids:
                    await self._resummarize_long_term(
                        session_id, entry_id, trigger,
                        memory_repo=bg_memory_repo, turns_repo=bg_turns_repo,
                    )

                await bg_session.commit()
        except Exception as exc:
            # repr(exc): ReadTimeout처럼 str(exc)가 공란인 예외도 정체를 남긴다(#25).
            logger.error(
                "_run_resummary_for_entries 백그라운드 세션 실패 (session=%s): %s",
                session_id, repr(exc),
            )

    async def _coalesce_resummary(
        self,
        session_id: str,
        tier: str,
        entry_id: str,
        trigger: str,
        *,
        memory_repo=None,
        turns_repo=None,
    ) -> bool:
        """동일 entry 재요약 trailing-edge 코얼레싱 (#25 변경 3).

        같은 (session_id, tier, entry_id) 재요약이 이미 진행 중이면 실제 작업을
        실행하지 않고 pending 플래그만 세운 뒤 즉시 반환한다(coalesced=True 경로).
        진행 중이던 워커는 작업 완료 후 pending이 세워져 있으면 마지막 1회만
        재실행한다. 결과적으로 18s 간격 4연타 같은 시나리오에서 중간 N회 호출은
        합쳐지고 Gemma(CPU) 큐에는 최초 1회 + 트레일링 1회만 쌓인다.

        ⚠ asyncio 단일 이벤트 루프 전제(FastAPI/uvicorn). set 갱신은 await 사이에
        선점되지 않는 동기 구간에서만 수행하므로 별도 Lock 불필요.

        Returns:
            마지막으로 실행된 워커의 성공 여부(bool). 코얼레싱되어 즉시 반환된
            경우는 True(에러 아님 — 진행 중 워커가 최신 상태로 갱신할 것).
        """
        key = (session_id, tier, entry_id)

        if key in self._resummary_inflight:
            # 진행 중 → 실제 작업 생략, trailing 재실행만 예약.
            self._resummary_pending.add(key)
            logger.debug(
                "_coalesce_resummary: 진행 중이라 코얼레싱 (%s/%s)", tier, entry_id
            )
            return True

        worker = (
            self._do_resummarize_short_term
            if tier == "short_term"
            else self._do_resummarize_long_term
        )

        self._resummary_inflight.add(key)
        result = False
        try:
            result = await worker(
                session_id, entry_id, trigger,
                memory_repo=memory_repo, turns_repo=turns_repo,
            )
            # 진행 사이 동일 키 요청이 들어왔으면 마지막 1회만 재실행.
            while key in self._resummary_pending:
                self._resummary_pending.discard(key)
                logger.debug(
                    "_coalesce_resummary: trailing 재실행 (%s/%s)", tier, entry_id
                )
                result = await worker(
                    session_id, entry_id, trigger,
                    memory_repo=memory_repo, turns_repo=turns_repo,
                )
        finally:
            self._resummary_inflight.discard(key)
            self._resummary_pending.discard(key)
        return result

    async def _resummarize_short_term(
        self,
        session_id: str,
        entry_id: str,
        trigger: str = "turn_edit",
        *,
        memory_repo=None,
        turns_repo=None,
    ) -> bool:
        """short_term 재요약 (디바운스 진입점, #25 변경 3).

        동일 (session_id, short_term, entry_id) 재요약이 진행/대기 중이면 실제 호출을
        합쳐서 마지막 1회만 실행한다. 실제 작업은 _do_resummarize_short_term.
        """
        return await self._coalesce_resummary(
            session_id, "short_term", entry_id, trigger,
            memory_repo=memory_repo, turns_repo=turns_repo,
        )

    async def _do_resummarize_short_term(
        self,
        session_id: str,
        entry_id: str,
        trigger: str = "turn_edit",
        *,
        memory_repo=None,
        turns_repo=None,
    ) -> bool:
        """short_term 항목 재요약.

        1. entry_id의 turn_id_range 조회
        2. turns_repo에서 해당 범위 턴 재조회
        3. SummaryService.summarize_scene() 재호출
        4. memory_repo.edit()으로 short_term 갱신 (edited_by_user=False 유지)

        Args:
            memory_repo / turns_repo: 백그라운드 세션 기반 repo(세션 격리, TC-S10-03).
                None이면 요청 범위 self._* 폴백(동기 경로 호환용).

        Returns:
            True: 성공, False: 실패
        """
        memory_repo = memory_repo if memory_repo is not None else self._memory_repo
        turns_repo = turns_repo if turns_repo is not None else self._turns_repo

        if memory_repo is None or turns_repo is None:
            logger.warning("_resummarize_short_term: repo 미주입 (%s)", entry_id)
            return False

        try:
            detail = await memory_repo.get_detail(
                session_id=session_id,
                tier="short_term",
                entry_id=entry_id,
            )
            if detail is None:
                logger.warning("_resummarize_short_term: 항목 없음 (%s)", entry_id)
                return False

            turn_range = detail.get("turn_id_range")
            if not turn_range or len(turn_range) < 2:
                logger.warning("_resummarize_short_term: turn_id_range 없음 (%s)", entry_id)
                return False

            start_turn, end_turn = turn_range

            # 범위 내 턴 재조회 (turns_repo.get_working_context는 최근 N개이므로
            # 범위 내 개수만큼 요청 후 필터링)
            range_size = end_turn - start_turn + 1
            all_recent = await turns_repo.get_working_context(session_id, end_turn)
            scene_turns = [
                {"role": "user" if i % 2 == 0 else "assistant",
                 "content": t["user_input"] if i % 2 == 0 else t["assistant_response"],
                 **t}
                for i, t in enumerate(
                    [t for t in all_recent if start_turn <= t["turn_id"] <= end_turn]
                )
            ]

            if not scene_turns:
                logger.warning("_resummarize_short_term: 범위 내 턴 없음 (%s)", entry_id)
                return False

            # Gemma 4 재요약
            summary_result = await self._summary.summarize_scene(scene_turns)

            new_title = summary_result.get("title", detail.get("title", ""))
            new_summary = summary_result.get("summary", "")
            new_characters = summary_result.get("characters", detail.get("characters", []))
            # Gemma가 time_of_day를 명시적 null로 반환하는 회차 대비 None-가드.
            # .get(k, default)는 키가 존재하면(값이 None이어도) default를 안 쓰므로
            # NOT NULL 컬럼(short_term_memory.time_of_day) 위반→롤백 발생(TC-S10-03).
            new_time_of_day = (
                summary_result.get("time_of_day")
                or detail.get("time_of_day")
                or "오후"
            )

            # summary 컬럼은 INSERT 경로와 동일한 JSON 엔벨로프(slot_type/day/
            # turn_id_range 박힘)다. 평문으로 덮으면 슬롯 분류가 깨지므로 엔벨로프를
            # 보존하며 summary/title/characters만 교체한다(TC-S10-03 회귀 수정).
            new_envelope = _rebuild_summary_envelope(
                detail.get("summary"),
                new_summary=new_summary,
                new_title=new_title,
                new_characters=new_characters,
                fallback_day=detail.get("day"),
                fallback_turn_range=turn_range,
            )

            # short_term 갱신 (memory_repo.edit 인터페이스 사용)
            patch = {
                "title": new_title,
                "summary": new_envelope,
                "characters": new_characters,
                "time_of_day": new_time_of_day,
            }
            await memory_repo.edit(
                session_id=session_id,
                tier="short_term",
                entry_id=entry_id,
                patch=patch,
                mark_user_edited=False,
            )
            logger.info(
                "_resummarize_short_term 완료: %s trigger=%s", entry_id, trigger
            )
            return True

        except NotImplementedError:
            logger.debug("_resummarize_short_term: SummaryService 스텁 — 건너뜀 (%s)", entry_id)
            return False
        except Exception as exc:
            # repr(exc): httpx.ReadTimeout 등 str(exc)가 공란인 예외도 정체가
            # 로그에 남게 한다(GitHub issue #25 — 빈 에러 메시지 진단 불가 정정).
            logger.error("_resummarize_short_term 실패 (%s): %s", entry_id, repr(exc))
            return False

    async def _resummarize_long_term(
        self,
        session_id: str,
        entry_id: str,
        trigger: str = "turn_edit",
        *,
        memory_repo=None,
        turns_repo=None,
    ) -> bool:
        """long_term 재요약 (디바운스 진입점, #25 변경 3).

        동일 (session_id, long_term, entry_id) 재요약이 진행/대기 중이면 실제 호출을
        합쳐서 마지막 1회만 실행한다. 실제 작업은 _do_resummarize_long_term.
        """
        return await self._coalesce_resummary(
            session_id, "long_term", entry_id, trigger,
            memory_repo=memory_repo, turns_repo=turns_repo,
        )

    async def _do_resummarize_long_term(
        self,
        session_id: str,
        entry_id: str,
        trigger: str = "turn_edit",
        *,
        memory_repo=None,
        turns_repo=None,
    ) -> bool:
        """long_term 항목 재요약 + ChromaDB embedding 재생성.

        ARCHITECTURE §4.14: "동일하게 재요약 + ChromaDB embedding 재생성"
        1. short_term 재요약과 동일한 흐름으로 long_term SQLite 갱신
        2. 추가로 ChromaDB update_entry 호출

        Args:
            memory_repo / turns_repo: 백그라운드 세션 기반 repo(세션 격리, TC-S10-03).
                None이면 요청 범위 self._* 폴백(동기 경로 호환용).

        Returns:
            True: 성공, False: 실패
        """
        memory_repo = memory_repo if memory_repo is not None else self._memory_repo
        turns_repo = turns_repo if turns_repo is not None else self._turns_repo

        if memory_repo is None or turns_repo is None:
            logger.warning("_resummarize_long_term: repo 미주입 (%s)", entry_id)
            return False

        try:
            detail = await memory_repo.get_detail(
                session_id=session_id,
                tier="long_term",
                entry_id=entry_id,
            )
            if detail is None:
                logger.warning("_resummarize_long_term: 항목 없음 (%s)", entry_id)
                return False

            turn_range = detail.get("turn_id_range")
            if not turn_range or len(turn_range) < 2:
                logger.warning("_resummarize_long_term: turn_id_range 없음 (%s)", entry_id)
                return False

            start_turn, end_turn = turn_range

            all_recent = await turns_repo.get_working_context(session_id, end_turn)
            scene_turns = [
                {"role": "user" if i % 2 == 0 else "assistant",
                 "content": t["user_input"] if i % 2 == 0 else t["assistant_response"],
                 **t}
                for i, t in enumerate(
                    [t for t in all_recent if start_turn <= t["turn_id"] <= end_turn]
                )
            ]

            if not scene_turns:
                logger.warning("_resummarize_long_term: 범위 내 턴 없음 (%s)", entry_id)
                return False

            # Gemma 4 재요약
            summary_result = await self._summary.summarize_scene(scene_turns)

            new_title = summary_result.get("title", detail.get("title", ""))
            new_summary = summary_result.get("summary", "")
            new_characters = summary_result.get("characters", detail.get("characters", []))
            # Gemma null 반환 대비 None-가드 (NOT NULL 컬럼 위반 방지, TC-S10-03).
            new_time_of_day = (
                summary_result.get("time_of_day")
                or detail.get("time_of_day")
                or "오후"
            )

            # long_term summary 컬럼도 JSON 엔벨로프다:
            #  - _create_daily_summary: slot_type="daily_summary" 엔벨로프 직행 INSERT
            #  - _promote_oldest_if_needed: short_term 엔벨로프(slot_type="turn_window")
            #    를 통째로 복사
            # → short_term과 동일하게 엔벨로프 보존(평문 덮어쓰기 금지).
            new_envelope = _rebuild_summary_envelope(
                detail.get("summary"),
                new_summary=new_summary,
                new_title=new_title,
                new_characters=new_characters,
                fallback_day=detail.get("day"),
                fallback_turn_range=turn_range,
            )

            # long_term SQLite 갱신
            patch = {
                "title": new_title,
                "summary": new_envelope,
                "characters": new_characters,
                "time_of_day": new_time_of_day,
            }
            await memory_repo.edit(
                session_id=session_id,
                tier="long_term",
                entry_id=entry_id,
                patch=patch,
                mark_user_edited=False,
            )

            # ChromaDB embedding 재생성 (Forbidden 6 규칙 유지: entry_id 변경 없음)
            # summary 인자는 사람이 읽는 본문(평문)이 적절 — 엔벨로프 통째 금지.
            if self._embedding is not None:
                metadata = {
                    "day": detail.get("day"),
                    "time_of_day": new_time_of_day,
                    "session_id": session_id,
                }
                self._embedding.update_entry(
                    entry_id=entry_id,
                    title=new_title,
                    summary=new_summary,
                    metadata=metadata,
                )
                logger.debug("ChromaDB embedding 재생성 완료: %s", entry_id)

            logger.info(
                "_resummarize_long_term 완료: %s trigger=%s", entry_id, trigger
            )
            return True

        except NotImplementedError:
            logger.debug("_resummarize_long_term: SummaryService 스텁 — 건너뜀 (%s)", entry_id)
            return False
        except Exception as exc:
            # repr(exc): httpx.ReadTimeout 등 str(exc)가 공란인 예외도 정체가
            # 로그에 남게 한다(GitHub issue #25 — 빈 에러 메시지 진단 불가 정정).
            logger.error("_resummarize_long_term 실패 (%s): %s", entry_id, repr(exc))
            return False

    async def _cascade_purge_after(
        self,
        session_id: str,
        from_turn_id: int,
    ) -> tuple[list[str], list[str]]:
        """cascade 삭제 시 from_turn_id 이상 범위에 속한 메모리 항목 직접 폐기.

        API_SPEC §5.16.4 cascade 모드:
          - short_term: 해당 범위가 포함된 항목 삭제
          - long_term: 동일 + ChromaDB embedding 삭제

        단, 범위가 부분 겹침(start < from_turn_id <= end)인 항목은
        "잘린" 요약이 되므로 삭제 처리 (재요약보다 삭제가 안전).

        Returns:
            (purged_short_term_ids, purged_long_term_ids)
        """
        purged_st: list[str] = []
        purged_lt: list[str] = []

        if self._memory_repo is None:
            return purged_st, purged_lt

        # short_term: from_turn_id와 범위 겹치는 모든 항목 삭제
        try:
            st_result = await self._memory_repo.list_entries(
                session_id=session_id,
                tier="short_term",
                sort="recent",
                limit=50,
            )
            to_delete_st: list[str] = []
            for item in st_result.get("items", []):
                detail = await self._memory_repo.get_detail(
                    session_id=session_id,
                    tier="short_term",
                    entry_id=item["entry_id"],
                )
                if detail and detail.get("turn_id_range"):
                    start, end = detail["turn_id_range"]
                    # 범위가 from_turn_id 이상을 포함하면 삭제
                    if end >= from_turn_id:
                        to_delete_st.append(item["entry_id"])

            if to_delete_st:
                await self._memory_repo.delete_entries(
                    session_id=session_id,
                    tier="short_term",
                    entry_ids=to_delete_st,
                )
                purged_st.extend(to_delete_st)
                logger.info("cascade purge short_term: %s", to_delete_st)
        except Exception as exc:
            logger.error("_cascade_purge_after short_term 실패: %s", exc)

        # long_term: 동일 범위 필터 + ChromaDB embedding 삭제
        try:
            lt_result = await self._memory_repo.list_entries(
                session_id=session_id,
                tier="long_term",
                sort="recent",
                limit=200,
            )
            to_delete_lt: list[str] = []
            for item in lt_result.get("items", []):
                detail = await self._memory_repo.get_detail(
                    session_id=session_id,
                    tier="long_term",
                    entry_id=item["entry_id"],
                )
                if detail and detail.get("turn_id_range"):
                    start, end = detail["turn_id_range"]
                    if end >= from_turn_id:
                        to_delete_lt.append(item["entry_id"])

            if to_delete_lt:
                # ChromaDB 먼저 삭제 (Forbidden 6 규칙 유지: entry_id 매칭 변경 없음)
                if self._embedding is not None:
                    try:
                        self._embedding.delete_entries(to_delete_lt)
                        logger.debug("cascade ChromaDB 삭제: %s", to_delete_lt)
                    except Exception as exc:
                        logger.error("cascade ChromaDB 삭제 실패: %s", exc)

                await self._memory_repo.delete_entries(
                    session_id=session_id,
                    tier="long_term",
                    entry_ids=to_delete_lt,
                )
                purged_lt.extend(to_delete_lt)
                logger.info("cascade purge long_term: %s", to_delete_lt)
        except Exception as exc:
            logger.error("_cascade_purge_after long_term 실패: %s", exc)

        return purged_st, purged_lt

    async def _create_turn_window(
        self,
        session_id: str,
        start_turn: int,
        end_turn: int,
        day: int,
        emitter: Optional["SSEEmitter"] = None,
    ) -> bool:
        """5턴 임계 도달 시 short_term INSERT (trigger 1, v0.2.10).

        ARCHITECTURE §3.4.1 트리거 1:
          - 입력: 해당 5턴 원문
          - 출력: short_term 슬롯 1개 (slot_type="turn_window")
          - 슬롯 최상단 검색 키워드: "Day N. a-b턴"

        Args:
            session_id: 세션 ID
            start_turn: 윈도우 시작 turn_id
            end_turn: 윈도우 종료 turn_id (inclusive)
            day: 현재 일자
            emitter: SSEEmitter (memory_updated 발화용, None이면 미발화)

        Returns:
            True 성공, False 실패 (Gemma 미가용·repo 누락 등)
        """
        if self._turns_repo is None or self._memory_repo is None:
            logger.warning("_create_turn_window: repo 미주입")
            return False

        try:
            # 1. 범위 내 턴 조회 (turns_repo.get_working_context는 직전 N개만 조회 →
            #    end_turn까지 N개 조회 후 start_turn 이상 필터)
            range_size = end_turn - start_turn + 1
            recent = await self._turns_repo.get_working_context(session_id, end_turn + 1)
            scene_turns_raw = [
                t for t in recent if start_turn <= t["turn_id"] <= end_turn
            ]

            if not scene_turns_raw:
                logger.warning(
                    "_create_turn_window: 범위 내 턴 없음 (session=%s, %d-%d)",
                    session_id, start_turn, end_turn,
                )
                return False

            # Gemma 입력 포맷 (role/content 쌍)
            scene_turns: list[dict] = []
            for t in scene_turns_raw:
                scene_turns.append({"role": "user", "content": t["user_input"], **t})
                scene_turns.append(
                    {"role": "assistant", "content": t["assistant_response"], **t}
                )

            # 2. Gemma 요약 호출
            try:
                summary_result = await self._summary.summarize_scene(scene_turns)
            except NotImplementedError:
                logger.debug("_create_turn_window: SummaryService 스텁 — 건너뜀")
                return False
            except Exception as exc:
                logger.error("_create_turn_window Gemma 호출 실패: %s", exc)
                return False

            # 3. summary 필드 — slot_type 박은 JSON 직렬화 (Forbidden 5 회피)
            title = f"Day {day}. {start_turn}-{end_turn}턴"
            summary_json = {
                "title": title,
                "summary": summary_result.get("summary", ""),
                "characters": summary_result.get("characters", []),
                "slot_type": SLOT_TYPE_TURN_WINDOW,
                "day": day,
                "turn_id_range": [start_turn, end_turn],
            }

            entry_data = {
                "title": title,
                "summary": json.dumps(summary_json, ensure_ascii=False),
                "day": day,
                # Gemma null 반환 대비 None-가드 (NOT NULL 컬럼 위반 방지, TC-S10-03).
                "time_of_day": summary_result.get("time_of_day") or "오후",
                "characters": summary_result.get("characters", []),
                "turn_id_start": start_turn,
                "turn_id_end": end_turn,
            }
            add_result = await self._memory_repo.add(
                session_id=session_id,
                tier="short_term",
                entry=entry_data,
            )
            new_entry_id = add_result["entry_id"]

            logger.info(
                "turn_window INSERT: %s (session=%s, %d-%d턴)",
                new_entry_id, session_id, start_turn, end_turn,
            )

            # 4. memory_updated SSE 송출 (API_SPEC §6.3.7)
            if emitter is not None:
                try:
                    await emitter.emit_memory_updated(
                        MemoryUpdatedPayload(
                            tier="short_term",
                            entry_id=new_entry_id,
                            action="added",
                            title=title,
                            trigger="turn_window_threshold",
                        )
                    )
                except Exception as exc:
                    # SSE 발화 실패는 메모리 처리에 영향 X (로그만)
                    logger.error("turn_window memory_updated SSE 실패: %s", exc)

            return True

        except Exception as exc:
            logger.error("_create_turn_window 실패: %s", exc)
            return False

    async def _create_daily_summary(
        self,
        session_id: str,
        day: int,
        emitter: Optional["SSEEmitter"] = None,
    ) -> bool:
        """[TIME_ADVANCE: day] 감지 시 long_term 직행 INSERT (trigger 2, v0.2.10).

        ARCHITECTURE §3.4.1 트리거 2:
          - 입력 1: 직전 turn_window 이후 미요약 턴 원문
          - 입력 2: 해당 일자(Day N)에 생성된 모든 turn_window 슬롯
          - 출력: long_term 직행 INSERT (slot_type="daily_summary")
          - 사유: daily_summary는 세션 전체 흐름 장치 → short_term 미경유
          - 슬롯 최상단 검색 키워드: "Day N. 종합 요약"

        Args:
            session_id: 세션 ID
            day: 종료되는 일자
            emitter: SSEEmitter (memory_updated 발화용)

        Returns:
            True 성공, False 실패
        """
        if self._memory_repo is None or self._turns_repo is None:
            logger.warning("_create_daily_summary: repo 미주입")
            return False

        try:
            # 1. 직전 turn_window 이후 미요약 턴 조회
            last_window = await self._memory_repo.get_latest_short_term_window(session_id)
            last_window_end = -1
            if last_window is not None and last_window.get("turn_id_range"):
                last_window_end = last_window["turn_id_range"][1]

            current_turn = await self._turns_repo.get_current_turn_id(session_id)

            unsummarized_turns: list[dict] = []
            if current_turn > last_window_end:
                gap = current_turn - last_window_end
                recent = await self._turns_repo.get_working_context(
                    session_id, gap
                )
                unsummarized_turns = [
                    t for t in recent if t["turn_id"] > last_window_end
                ]

            # 2. 해당 일자 모든 turn_window 슬롯 조회
            day_windows = await self._memory_repo.get_short_term_by_day(
                session_id=session_id,
                day=day,
                slot_type=SLOT_TYPE_TURN_WINDOW,
            )

            # 3. Gemma 호출 입력 조립
            input_text = "[미요약 턴]\n"
            if unsummarized_turns:
                for t in unsummarized_turns:
                    input_text += (
                        f"턴 {t['turn_id']}: "
                        f"{t['user_input']} / {t['assistant_response']}\n"
                    )
            else:
                input_text += "(없음)\n"

            input_text += "\n[일일 turn_window 슬롯들]\n"
            if day_windows:
                for w in day_windows:
                    # summary는 JSON 문자열 (get_short_term_by_day 반환 dict 기준)
                    raw_summary = w.get("summary")
                    if isinstance(raw_summary, str):
                        try:
                            w_summary = json.loads(raw_summary)
                        except json.JSONDecodeError:
                            w_summary = {"title": w.get("title", ""), "summary": raw_summary}
                    else:
                        w_summary = raw_summary or {}
                    input_text += (
                        f"{w_summary.get('title', '')}: "
                        f"{w_summary.get('summary', '')}\n"
                    )
            else:
                input_text += "(없음)\n"

            # 4. Gemma daily 요약 호출
            try:
                summary_result = await self._summary.summarize_daily(input_text, day)
            except NotImplementedError:
                logger.debug("_create_daily_summary: SummaryService 스텁 — 건너뜀")
                return False
            except Exception as exc:
                logger.error("_create_daily_summary Gemma 호출 실패: %s", exc)
                return False

            # 5. summary JSON에 slot_type 박음 (Forbidden 5 회피)
            title = f"Day {day}. 종합 요약"
            summary_json = {
                "title": title,
                "summary": summary_result.get("summary", ""),
                "characters": summary_result.get("characters", []),
                "slot_type": SLOT_TYPE_DAILY_SUMMARY,
                "day": day,
            }

            # 6. long_term 직행 INSERT
            #    turn_id_start/end는 daily_summary 범위 (last_window_end+1 ~ current_turn)
            #    last_window가 없으면 0부터 시작.
            start_turn_marker = max(0, last_window_end + 1) if last_window_end >= 0 else 0
            end_turn_marker = current_turn if current_turn >= 0 else 0
            entry_data = {
                "title": title,
                "summary": json.dumps(summary_json, ensure_ascii=False),
                "day": day,
                "time_of_day": "밤",  # 일일 종료 시점 통상 표기
                "characters": summary_result.get("characters", []),
                "turn_id_start": start_turn_marker,
                "turn_id_end": end_turn_marker,
                "promoted_from": None,  # 직행이므로 promotion 아님
            }
            add_result = await self._memory_repo.add(
                session_id=session_id,
                tier="long_term",
                entry=entry_data,
            )
            new_entry_id = add_result["entry_id"]

            logger.info(
                "daily_summary INSERT (long_term 직행): %s (session=%s, day=%d)",
                new_entry_id, session_id, day,
            )

            # 7. ChromaDB embedding 추가 (entry_id 매칭 규칙 유지, Forbidden 6)
            if self._embedding is not None:
                try:
                    metadata = {
                        "day": day,
                        "session_id": session_id,
                        "slot_type": SLOT_TYPE_DAILY_SUMMARY,
                    }
                    self._embedding.add_entry(
                        entry_id=new_entry_id,
                        title=title,
                        summary=summary_result.get("summary", ""),
                        metadata=metadata,
                    )
                    logger.debug("ChromaDB daily_summary 추가: %s", new_entry_id)
                except Exception as exc:
                    logger.error("ChromaDB daily_summary 추가 실패: %s", exc)

            # 8. memory_updated SSE 송출
            if emitter is not None:
                try:
                    await emitter.emit_memory_updated(
                        MemoryUpdatedPayload(
                            tier="long_term",
                            entry_id=new_entry_id,
                            action="added",
                            title=title,
                            trigger="time_advance_day",
                        )
                    )
                except Exception as exc:
                    logger.error("daily_summary memory_updated SSE 실패: %s", exc)

            return True

        except Exception as exc:
            logger.error("_create_daily_summary 실패: %s", exc)
            return False

    async def _promote_oldest_if_needed(
        self,
        session_id: str,
        emitter: Optional["SSEEmitter"] = None,
    ) -> None:
        """Short-term 슬롯이 임계를 초과하면 가장 오래된 항목을 Long-term으로 승격.

        ARCHITECTURE §4.7 갱신 트리거:
        - Short-term 슬롯이 short_term_max_slots를 초과할 때 발동
        - oldest 정렬로 가장 오래된 항목 조회 → long_term으로 이동
        - ChromaDB에도 embedding 추가 (entry_id = lt_NNN, Forbidden 6 규칙 유지)
        - memory_updated SSE 발화 (trigger="slot_overflow", action="promoted")
        """
        try:
            st_result = await self._memory_repo.list_entries(
                session_id=session_id,
                tier="short_term",
                sort="oldest",
                limit=self._settings.short_term_max_slots + 1,
            )
            st_items = st_result.get("items", [])
            total = st_result.get("total", 0)

            if total <= self._settings.short_term_max_slots:
                return  # 슬롯 여유 있음

            # 가장 오래된 항목 승격 대상
            oldest = st_items[0]
            oldest_entry_id = oldest["entry_id"]

            # short_term 상세 조회 (summary 포함)
            detail = await self._memory_repo.get_detail(
                session_id=session_id,
                tier="short_term",
                entry_id=oldest_entry_id,
            )
            if detail is None:
                logger.warning("승격 대상 short_term 항목 없음: %s", oldest_entry_id)
                return

            # long_term에 추가 (promoted_from = short_term entry_id)
            lt_entry = {
                "title": detail.get("title", ""),
                "summary": detail.get("summary", ""),
                "day": detail.get("day", 1),
                "time_of_day": detail.get("time_of_day", "오후"),
                "characters": detail.get("characters", []),
                "turn_id_start": detail.get("turn_id_range", [0, 0])[0],
                "turn_id_end": detail.get("turn_id_range", [0, 0])[1],
                "promoted_from": oldest_entry_id,
            }
            add_result = await self._memory_repo.add(
                session_id=session_id,
                tier="long_term",
                entry=lt_entry,
            )
            new_lt_id = add_result["entry_id"]

            logger.info(
                "short_term → long_term 승격: %s → %s (session=%s)",
                oldest_entry_id, new_lt_id, session_id,
            )

            # ChromaDB embedding 저장 (entry_id 매칭 규칙 유지, Forbidden 6)
            if self._embedding is not None:
                metadata = {
                    "day": detail.get("day"),
                    "time_of_day": detail.get("time_of_day"),
                    "session_id": session_id,
                    "promoted_from": oldest_entry_id,
                }
                try:
                    # summary는 JSON 문자열 (slot_type 포함) → 텍스트만 추출해서 임베딩
                    raw_summary = detail.get("summary", "")
                    if isinstance(raw_summary, str):
                        try:
                            parsed = json.loads(raw_summary)
                            text_for_embed = parsed.get("summary", raw_summary)
                        except json.JSONDecodeError:
                            text_for_embed = raw_summary
                    else:
                        text_for_embed = str(raw_summary)

                    self._embedding.add_entry(
                        entry_id=new_lt_id,
                        title=detail.get("title", ""),
                        summary=text_for_embed,
                        metadata=metadata,
                    )
                    logger.debug("ChromaDB 승격 항목 추가: %s", new_lt_id)
                except Exception as exc:
                    logger.error("ChromaDB 승격 embedding 추가 실패: %s", exc)

            # 승격 후 short_term 원본 삭제
            await self._memory_repo.delete_entries(
                session_id=session_id,
                tier="short_term",
                entry_ids=[oldest_entry_id],
            )
            logger.info("short_term 원본 삭제(승격 후): %s", oldest_entry_id)

            # memory_updated SSE 송출 (trigger="slot_overflow", action="promoted")
            if emitter is not None:
                try:
                    await emitter.emit_memory_updated(
                        MemoryUpdatedPayload(
                            tier="long_term",
                            entry_id=new_lt_id,
                            action="promoted",
                            title=detail.get("title", ""),
                            trigger="slot_overflow",
                        )
                    )
                except Exception as exc:
                    logger.error("slot_overflow memory_updated SSE 실패: %s", exc)

        except Exception as exc:
            logger.error("_promote_oldest_if_needed 실패: %s", exc)
