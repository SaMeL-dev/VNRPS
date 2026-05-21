"""MemoryManager — 4계층 메모리 조립 + 갱신 오케스트레이터.

ARCHITECTURE §3.4, §4.7, §4.14 / API_SPEC §5.3~5.7, §5.15, §5.16, §7.6

4계층 책임 (절대 통합 금지, Forbidden 3):
  - Working Context  : turns 테이블 슬라이스 뷰만 사용, 별도 영속 X
  - Short-term Memory: 씬 종료 메타 태그 트리거 시 요약 삽입 (4~6 슬롯)
  - Long-term Memory : Short-term 슬롯 임계 초과 → 가장 오래된 항목 승격 + ChromaDB
  - Relations / Goals: 매 턴 항상 주입
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Literal, Optional

from vnrps.memory.embedding import EmbeddingService
from vnrps.memory.summary import SummaryService
from vnrps.schemas.memory import MemoryResummaryStatus
from vnrps.schemas.settings import MemoryConfig

logger = logging.getLogger(__name__)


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
    ) -> None:
        self._memory_repo = memory_repo
        self._turns_repo = turns_repo
        self._embedding = embedding_service
        self._summary = summary_service or SummaryService()
        self._settings = settings or MemoryConfig()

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
    # public: 씬 종료 트리거 (scene-end 메타 태그 감지 시 Orchestrator 호출)
    # ────────────────────────────────────────────────────────────────

    async def on_scene_end(
        self,
        session_id: str,
        scene_turns: list[dict],
    ) -> None:
        """씬 종료 시 Short-term 요약 삽입 + 필요 시 Long-term 승격.

        ARCHITECTURE §4.7 갱신 트리거:
          1. SummaryService.summarize_scene() 호출 (Gemma 4, 현재 스텁)
          2. 결과를 short_term_memory에 INSERT
          3. short_term 슬롯이 임계(short_term_max_slots)를 초과하면 가장 오래된 항목을 long_term으로 승격

        Args:
            session_id: 현재 세션 ID
            scene_turns: 씬을 구성하는 턴 dict 목록
        """
        if self._memory_repo is None:
            logger.warning("on_scene_end: memory_repo 미주입 — 건너뜀")
            return

        if not scene_turns:
            return

        # ── Step 1. 씬 요약 생성 ──
        try:
            summary_result = await self._summary.summarize_scene(scene_turns)
        except NotImplementedError:
            # 7단계 전 스텁 상태이므로 조용히 건너뜀
            logger.debug("on_scene_end: SummaryService 스텁 — 건너뜀")
            return
        except Exception as exc:
            logger.error("씬 요약 실패: %s", exc)
            return

        # ── Step 2. short_term_memory INSERT ──
        try:
            entry_data = {
                "title": summary_result.get("title", ""),
                "summary": summary_result.get("summary", ""),
                "day": summary_result.get("day", 1),
                "time_of_day": summary_result.get("time_of_day", "오후"),
                "characters": summary_result.get("characters", []),
                "turn_id_start": summary_result.get("turn_id_start", 0),
                "turn_id_end": summary_result.get("turn_id_end", 0),
            }
            await self._memory_repo.add(
                session_id=session_id,
                tier="short_term",
                entry=entry_data,
            )
            logger.info("short_term 항목 추가: session=%s", session_id)
        except Exception as exc:
            logger.error("short_term INSERT 실패: %s", exc)
            return

        # ── Step 3. 슬롯 임계 초과 시 가장 오래된 항목 long_term 승격 ──
        await self._promote_oldest_if_needed(session_id)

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

        각 entry_id에 대해:
          - short_term: 해당 씬의 turn 슬라이스 재조회 → Gemma 4 재요약 → SQLite 갱신
          - long_term: 동일 재요약 + ChromaDB embedding 재생성
        실패 시 에러 로그만 남기고 계속 진행 (비동기 백그라운드이므로 crash 방지).
        """
        for entry_id in st_entry_ids:
            await self._resummarize_short_term(session_id, entry_id, trigger)

        for entry_id in lt_entry_ids:
            await self._resummarize_long_term(session_id, entry_id, trigger)

    async def _resummarize_short_term(
        self,
        session_id: str,
        entry_id: str,
        trigger: str = "turn_edit",
    ) -> bool:
        """short_term 항목 재요약.

        1. entry_id의 turn_id_range 조회
        2. turns_repo에서 해당 범위 턴 재조회
        3. SummaryService.summarize_scene() 재호출
        4. memory_repo.edit()으로 short_term 갱신 (edited_by_user=False 유지)

        Returns:
            True: 성공, False: 실패
        """
        if self._memory_repo is None or self._turns_repo is None:
            logger.warning("_resummarize_short_term: repo 미주입 (%s)", entry_id)
            return False

        try:
            detail = await self._memory_repo.get_detail(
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
            all_recent = await self._turns_repo.get_working_context(session_id, end_turn)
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

            # short_term 갱신 (memory_repo.edit 인터페이스 사용)
            patch = {
                "title": summary_result.get("title", detail.get("title", "")),
                "summary": summary_result.get("summary", detail.get("summary", "")),
                "characters": summary_result.get("characters", detail.get("characters", [])),
                "time_of_day": summary_result.get("time_of_day", detail.get("time_of_day", "오후")),
            }
            await self._memory_repo.edit(
                session_id=session_id,
                tier="short_term",
                entry_id=entry_id,
                patch=patch,
            )
            logger.info(
                "_resummarize_short_term 완료: %s trigger=%s", entry_id, trigger
            )
            return True

        except NotImplementedError:
            logger.debug("_resummarize_short_term: SummaryService 스텁 — 건너뜀 (%s)", entry_id)
            return False
        except Exception as exc:
            logger.error("_resummarize_short_term 실패 (%s): %s", entry_id, exc)
            return False

    async def _resummarize_long_term(
        self,
        session_id: str,
        entry_id: str,
        trigger: str = "turn_edit",
    ) -> bool:
        """long_term 항목 재요약 + ChromaDB embedding 재생성.

        ARCHITECTURE §4.14: "동일하게 재요약 + ChromaDB embedding 재생성"
        1. short_term 재요약과 동일한 흐름으로 long_term SQLite 갱신
        2. 추가로 ChromaDB update_entry 호출

        Returns:
            True: 성공, False: 실패
        """
        if self._memory_repo is None or self._turns_repo is None:
            logger.warning("_resummarize_long_term: repo 미주입 (%s)", entry_id)
            return False

        try:
            detail = await self._memory_repo.get_detail(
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

            all_recent = await self._turns_repo.get_working_context(session_id, end_turn)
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
            new_summary = summary_result.get("summary", detail.get("summary", ""))
            new_characters = summary_result.get("characters", detail.get("characters", []))
            new_time_of_day = summary_result.get("time_of_day", detail.get("time_of_day", "오후"))

            # long_term SQLite 갱신
            patch = {
                "title": new_title,
                "summary": new_summary,
                "characters": new_characters,
                "time_of_day": new_time_of_day,
            }
            await self._memory_repo.edit(
                session_id=session_id,
                tier="long_term",
                entry_id=entry_id,
                patch=patch,
            )

            # ChromaDB embedding 재생성 (Forbidden 6 규칙 유지: entry_id 변경 없음)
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
            logger.error("_resummarize_long_term 실패 (%s): %s", entry_id, exc)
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

    async def _promote_oldest_if_needed(self, session_id: str) -> None:
        """Short-term 슬롯이 임계를 초과하면 가장 오래된 항목을 Long-term으로 승격.

        ARCHITECTURE §4.7 갱신 트리거:
        - Short-term 슬롯이 short_term_max_slots를 초과할 때 발동
        - oldest 정렬로 가장 오래된 항목 조회 → long_term으로 이동
        - ChromaDB에도 embedding 추가 (entry_id = lt_NNN, Forbidden 6 규칙 유지)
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
                    self._embedding.add_entry(
                        entry_id=new_lt_id,
                        title=detail.get("title", ""),
                        summary=detail.get("summary", ""),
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

        except Exception as exc:
            logger.error("_promote_oldest_if_needed 실패: %s", exc)
