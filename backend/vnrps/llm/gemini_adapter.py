"""Gemini LLM Adapter — API_SPEC §7.2.

OLVT gemini_llm.py 이식. Safety BLOCK_NONE 4종, 토큰 단위 스트리밍.
스트리밍 완료 후 last_usage에 실제 토큰 수를 기록.
"""

from __future__ import annotations

import asyncio
import os
from typing import AsyncIterator

import google.generativeai as genai
from google.generativeai.types import HarmBlockThreshold, HarmCategory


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
        self._safety_settings = {
            HarmCategory.HARM_CATEGORY_HARASSMENT: HarmBlockThreshold.BLOCK_NONE,
            HarmCategory.HARM_CATEGORY_HATE_SPEECH: HarmBlockThreshold.BLOCK_NONE,
            HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT: HarmBlockThreshold.BLOCK_NONE,
            HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT: HarmBlockThreshold.BLOCK_NONE,
        }
        genai.configure(api_key=self._api_key)
        self.last_usage: dict | None = None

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
        model = genai.GenerativeModel(
            model_name=self._model_name,
            system_instruction=system_prompt,
        )

        gemini_history: list[dict] = []
        for msg in messages[:-1]:
            role = "user" if msg["role"] == "user" else "model"
            gemini_history.append({"role": role, "parts": [msg["content"]]})

        chat = model.start_chat(history=gemini_history)
        user_input = messages[-1]["content"] if messages else ""

        response_stream = chat.send_message(
            user_input,
            safety_settings=self._safety_settings,
            generation_config=genai.types.GenerationConfig(
                temperature=temperature or self._temperature,
            ),
            stream=True,
        )

        for chunk in response_stream:
            if chunk.text:
                yield chunk.text
                await asyncio.sleep(0)

        try:
            metadata = response_stream.usage_metadata
            if metadata:
                self.last_usage = {
                    "input_tokens": metadata.prompt_token_count or 0,
                    "output_tokens": metadata.candidates_token_count or 0,
                }
        except Exception:
            pass

    async def health_check(self) -> dict:
        """Gemini API 키 유효성 + 모델 존재 확인."""
        try:
            models = list(genai.list_models())
            model_names = [m.name for m in models]
            has_target = any(self._model_name in n for n in model_names)
            return {"status": "ok", "model_available": has_target}
        except Exception as exc:
            return {"status": "error", "message": str(exc)}
