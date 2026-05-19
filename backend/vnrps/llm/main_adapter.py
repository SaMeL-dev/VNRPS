"""LLM Adapter — Claude/Gemini 통합 인터페이스.

provider 파라미터로 Claude 또는 Gemini에 위임.
거부 감지·retry·turn_paused 흐름은 Orchestrator가 담당 (§5.1.4, S-15).
스트리밍 완료 후 last_usage를 활성 어댑터에서 포워딩.
"""

from __future__ import annotations

from typing import AsyncIterator

from vnrps.llm.claude_adapter import ClaudeAdapter
from vnrps.llm.gemini_adapter import GeminiAdapter


class LLMAdapter:
    def __init__(
        self,
        claude: ClaudeAdapter | None = None,
        gemini: GeminiAdapter | None = None,
    ) -> None:
        self._claude = claude or ClaudeAdapter()
        self._gemini = gemini or GeminiAdapter()
        self.last_usage: dict | None = None

    async def stream_response(
        self,
        system_prompt: str,
        messages: list[dict],
        provider: str = "claude",
        temperature: float = 1.0,
        max_tokens: int = 4096,
    ) -> AsyncIterator[str]:
        """LLM 스트리밍 호출. provider에 따라 적절한 어댑터에 위임.

        스트리밍 정상 완료 후 self.last_usage에 활성 어댑터의 usage 포워딩.
        """
        self.last_usage = None
        if provider == "gemini":
            async for chunk in self._gemini.stream_response(
                system_prompt=system_prompt,
                messages=messages,
                temperature=temperature,
            ):
                yield chunk
            self.last_usage = self._gemini.last_usage
        else:
            async for chunk in self._claude.stream_response(
                system_prompt=system_prompt,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            ):
                yield chunk
            self.last_usage = self._claude.last_usage

    async def health_check(self, provider: str = "claude") -> dict:
        if provider == "gemini":
            return await self._gemini.health_check()
        return await self._claude.health_check()
