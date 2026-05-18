"""LLM Adapter — Claude/Gemini 통합 인터페이스.

7단계에서 실제 Claude SDK / Gemini SDK 연결 예정. 현재는 stub.
"""

from __future__ import annotations

from typing import AsyncIterator


class LLMAdapter:
    """메인 LLM 호출 인터페이스.

    stream_response()는 텍스트 청크를 비동기로 yield한다.
    Orchestrator는 이 generator를 소비하면서 text_chunk SSE를 송출한다.
    """

    async def stream_response(
        self,
        system_prompt: str,
        messages: list[dict],
        provider: str = "claude",
        temperature: float = 1.0,
        max_tokens: int = 4096,
    ) -> AsyncIterator[str]:
        """LLM 스트리밍 호출. 텍스트 청크를 yield.

        Stub: 한국어 샘플 응답을 5개 청크로 분할 반환.
        """
        sample = (
            "[CREATE_IMG: 1girl, blue_eyes, long_hair, sitting, window, warm_lighting]\n"
            "[IMG]\n"
            "*라나는 창가에 앉아 따뜻한 커피를 감싸 쥐고 있었다.*\n\n"
            '"왔어?♡ "\n\n'
            "*그녀가 고개를 들며 미소를 지었다.*\n\n"
            '"오늘은 좀 일찍 왔네."\n'
            "[SUGGESTIONS: *어깨를 살짝 부딪치며* 너야말로 오늘 좀 들떠 보이는데?"
            "|||라나의 붉어진 귓가를 빤히 바라보다가 가볍게 손을 뻗어 그녀의 볼을 쓰다듬는다."
            "|||잠시 말을 멈추고 심호흡을 한 뒤, 아무 말 없이 라나의 손을 잡았다.]"
        )
        chunk_size = max(1, len(sample) // 5)
        for i in range(0, len(sample), chunk_size):
            yield sample[i : i + chunk_size]
