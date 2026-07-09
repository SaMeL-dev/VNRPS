"""Gemini LLM Adapter — API_SPEC §7.2.

OLVT gemini_llm.py 이식. Safety BLOCK_NONE 4종, 토큰 단위 스트리밍.
스트리밍 완료 후 last_usage에 실제 토큰 수를 기록.

신규 통합 SDK(`google-genai`, `from google import genai`) 기반.
구 `google-generativeai` 패키지는 공식 지원 종료되어 마이그레이션됨 (이슈 #12).
"""

from __future__ import annotations

import asyncio
import os
from typing import AsyncIterator

from google import genai
from google.genai import types


class GeminiAdapter:
    def __init__(
        self,
        api_key: str | None = None,
        model: str = "gemini-3.1-pro-preview",
        temperature: float = 1.1,
    ) -> None:
        # ARCHITECTURE §811 "환경변수 GEMINI_API_KEY 우선": env var 우선, config 값 fallback.
        self._api_key = os.environ.get("GEMINI_API_KEY", "") or (api_key or "")
        self._model_name = model
        self._temperature = temperature
        # GeminiConfig.safety_block_none=True 매핑 (OLVT 안전설정 패턴, CLAUDE.md §11.1).
        # 신규 SDK는 dict가 아닌 SafetySetting 객체 리스트로 지정. HARM 4종 BLOCK_NONE 유지.
        self._safety_settings = [
            types.SafetySetting(
                category=types.HarmCategory.HARM_CATEGORY_HARASSMENT,
                threshold=types.HarmBlockThreshold.BLOCK_NONE,
            ),
            types.SafetySetting(
                category=types.HarmCategory.HARM_CATEGORY_HATE_SPEECH,
                threshold=types.HarmBlockThreshold.BLOCK_NONE,
            ),
            types.SafetySetting(
                category=types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
                threshold=types.HarmBlockThreshold.BLOCK_NONE,
            ),
            types.SafetySetting(
                category=types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
                threshold=types.HarmBlockThreshold.BLOCK_NONE,
            ),
        ]
        # 신규 SDK Client는 빈 api_key로 생성 시 ValueError를 던진다.
        # deps.py가 startup에서 Gemini 미설정 상태로도 어댑터를 생성하므로,
        # Client는 첫 호출 시점에 지연 생성한다 (구 configure(api_key='') 무해 동작과 정합).
        self._client: genai.Client | None = None
        self.last_usage: dict | None = None

    def _get_client(self) -> genai.Client:
        """Client 지연 생성 + 캐싱. api_key 미설정 시 명확한 에러."""
        if self._client is None:
            if not self._api_key:
                raise ValueError(
                    "Gemini API 키가 설정되지 않았습니다. "
                    "환경변수 GEMINI_API_KEY 또는 config.yaml llm.gemini.api_key를 확인하세요."
                )
            self._client = genai.Client(api_key=self._api_key)
        return self._client

    async def stream_response(
        self,
        system_prompt: str,
        messages: list[dict],
        temperature: float | None = None,
    ) -> AsyncIterator[str]:
        """Gemini 스트리밍 호출. system_instruction 분리, history 변환.

        스트리밍 정상 완료 시 self.last_usage에
        {"input_tokens": int, "output_tokens": int} 기록.
        """
        self.last_usage = None
        client = self._get_client()

        # 신규 SDK: 별도 chat 세션 대신 contents 배열로 전체 대화 히스토리를 전달.
        contents: list[types.Content] = []
        for msg in messages:
            role = "user" if msg["role"] == "user" else "model"
            contents.append(
                types.Content(
                    role=role,
                    parts=[types.Part.from_text(text=msg["content"])],
                )
            )

        config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=temperature if temperature is not None else self._temperature,
            safety_settings=self._safety_settings,
        )

        stream = await client.aio.models.generate_content_stream(
            model=self._model_name,
            contents=contents,
            config=config,
        )

        # 스트림 청크마다 usage_metadata가 누적 갱신되므로 마지막 유효값을 보관.
        last_metadata = None
        async for chunk in stream:
            if chunk.text:
                yield chunk.text
                await asyncio.sleep(0)
            if chunk.usage_metadata is not None:
                last_metadata = chunk.usage_metadata

        if last_metadata is not None:
            self.last_usage = {
                "input_tokens": last_metadata.prompt_token_count or 0,
                "output_tokens": last_metadata.candidates_token_count or 0,
            }

    async def health_check(self) -> dict:
        """Gemini API 키 유효성 + 모델 존재 확인."""
        try:
            client = self._get_client()
            pager = await client.aio.models.list()
            model_names: list[str] = []
            async for m in pager:
                if m.name:
                    model_names.append(m.name)
            has_target = any(self._model_name in n for n in model_names)
            return {"status": "ok", "model_available": has_target}
        except Exception as exc:
            return {"status": "error", "message": str(exc)}
