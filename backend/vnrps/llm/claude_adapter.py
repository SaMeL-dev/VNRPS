"""Claude LLM Adapter — API_SPEC §7.1.

anthropic SDK AsyncAnthropic를 사용한 Claude Opus 스트리밍 호출.
스트리밍 완료 후 last_usage에 실제 토큰 수를 기록.
"""

from __future__ import annotations

import os
from typing import AsyncIterator

import httpx
from anthropic import AsyncAnthropic


class ClaudeAdapter:
    def __init__(
        self,
        api_key: str | None = None,
        model: str = "claude-opus-4-7",
    ) -> None:
        self._api_key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        self._model = model
        self._client: AsyncAnthropic | None = None
        self.last_usage: dict | None = None

    def _get_client(self) -> AsyncAnthropic:
        if self._client is None:
            self._client = AsyncAnthropic(api_key=self._api_key)
        return self._client

    async def stream_response(
        self,
        system_prompt: str,
        messages: list[dict],
        temperature: float = 1.0,
        max_tokens: int = 4096,
    ) -> AsyncIterator[str]:
        """Claude Messages API 스트리밍 호출. 텍스트 청크를 yield.

        스트리밍 정상 완료 시 self.last_usage에
        {"input_tokens": int, "output_tokens": int} 기록.
        소비자가 break로 중단한 경우(거부 감지 등) last_usage는 갱신되지 않음.
        """
        self.last_usage = None
        client = self._get_client()
        async with client.messages.stream(
            model=self._model,
            max_tokens=max_tokens,
            temperature=temperature,
            system=system_prompt,
            messages=messages,
        ) as stream:
            async for text in stream.text_stream:
                yield text
            final = stream.get_final_message()
            self.last_usage = {
                "input_tokens": final.usage.input_tokens,
                "output_tokens": final.usage.output_tokens,
            }

    async def health_check(self) -> dict:
        """GET /v1/models — API 키 유효성 확인."""
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    "https://api.anthropic.com/v1/models",
                    headers={
                        "x-api-key": self._api_key,
                        "anthropic-version": "2023-06-01",
                    },
                )
                return {
                    "status": "ok" if resp.status_code == 200 else "error",
                    "status_code": resp.status_code,
                }
        except Exception as exc:
            return {"status": "error", "message": str(exc)}
