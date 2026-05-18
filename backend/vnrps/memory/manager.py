"""MemoryManager — 4계층 메모리 조립 + 갱신 오케스트레이터.

ARCHITECTURE §3.4, §4.7, §4.14 / API_SPEC §5.3~5.7, §7.6

4계층 책임 (절대 통합 금지, Forbidden 3):
  - Working Context  : turns 테이블 슬라이스 뷰만 사용, 별도 영속 X
  - Short-term Memory: 씬 종료 메타 태그 트리거 시 요약 삽입 (4~6 슬롯)
  - Long-term Memory : Short-term 슬롯 임계 초과 → 가장 오래된 항목 승격 + ChromaDB
  - Relations / Goals: 매 턴 항상 주입
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from vnrps.memory.embedding import EmbeddingService
from vnrps.memory.summary import SummaryService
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
    # internal helpers
    # ────────────────────────────────────────────────────────────────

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
