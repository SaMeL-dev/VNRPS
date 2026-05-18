"""SummaryService — Gemma 4 E4B (Ollama) 씬 요약 호출 스텁.

API_SPEC §7.5 참조. 실제 Ollama 연동은 7단계에서 구현 예정.
이 파일은 인터페이스 계약만 정의한다.
"""

from __future__ import annotations

from typing import Any


class SummaryService:
    """씬 요약 서비스.

    summarize_scene()은 현재 스텁(NotImplementedError). 7단계에서 Ollama/Gemma 4 E4B 연동 예정.
    """

    async def summarize_scene(self, scene_turns: list[dict]) -> dict[str, Any]:
        """씬을 구성하는 턴 목록을 받아 요약 결과를 반환.

        Args:
            scene_turns: 씬에 포함된 턴 dict 목록.
                각 dict는 {turn_id, user_input, assistant_response, day, time_of_day} 포함.

        Returns:
            {
                "title": str,           # 씬 제목 (15자 이내 권장)
                "summary": str,         # 요약 본문
                "characters": list[str],# 등장 인물 목록
                "day": int,             # 씬 기준 DAY
                "time_of_day": str,     # 아침 / 오후 / 저녁 / 밤
                "turn_id_start": int,   # 씬 첫 턴 ID
                "turn_id_end": int,     # 씬 마지막 턴 ID
            }

        Raises:
            NotImplementedError: 7단계 Ollama 연동 전까지.
        """
        raise NotImplementedError(
            "SummaryService.summarize_scene()은 아직 구현되지 않았습니다. "
            "7단계에서 Ollama/Gemma 4 E4B 연동 예정."
        )
