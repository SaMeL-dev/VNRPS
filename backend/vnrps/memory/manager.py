"""Memory Manager — 4계층 메모리 조립 인터페이스.

Working Context (turns 슬라이스) + Short-term + Long-term k-NN top-5 + Relations/Goals 조합.
7단계에서 실제 ChromaDB 검색 + Gemma 요약 연결 예정.
"""

from __future__ import annotations

from typing import Any


class MemoryManager:
    """메모리 4계층 조립기.

    Stub: 빈 컨텍스트를 반환. turns_repo는 Orchestrator가 직접 호출.
    """

    async def build_memory_context(
        self,
        session_id: str,
        user_input: str,
        working_context: list[dict],
    ) -> dict[str, Any]:
        """시스템 프롬프트에 주입할 메모리 컨텍스트를 조립.

        Returns:
            {
                "short_term": [...],    # 직전 씬 요약 N개
                "long_term": [...],     # k-NN top-5 결과
                "relations": [...],     # 관계 카드
                "goals": [...],         # 목표 카드
            }
        """
        return {
            "short_term": [],
            "long_term": [],
            "relations": [],
            "goals": [],
        }
