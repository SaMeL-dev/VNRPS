"""Ollama 요약 엔진 — API_SPEC §7.5.

Gemma 4 E4B via Ollama POST /api/chat. 씬 종료 시 비동기 호출.
thinking mode 비활성화 (요약 작업엔 불필요, latency 증가 원인).
"""

from __future__ import annotations

import json
import os

import httpx


class SummaryEngine:
    def __init__(
        self,
        host: str | None = None,
        model: str = "gemma4:e4b",
        timeout: float = 60.0,
    ) -> None:
        self._host = host or os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
        self._model = model
        self._timeout = timeout

    async def summarize_scene(self, scene_turns: list[dict]) -> dict:
        """씬 턴 목록 → 6하원칙 기반 JSON 요약."""
        system = (
            "객관적 관찰자 시점에서 사건만 요약.\n"
            "페르소나 미적용. 6하원칙 기반.\n"
            '출력은 JSON: {"title": "...", "summary": "...", '
            '"characters": [...], "time_of_day": "..."}'
        )
        user = "\n".join(
            f"[{t['role']}]: {t['content']}" for t in scene_turns
        )

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                f"{self._host}/api/chat",
                json={
                    "model": self._model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    "format": "json",
                    "stream": False,
                    "think": False,
                },
            )
            resp.raise_for_status()
            result = resp.json()
            return json.loads(result["message"]["content"])

    async def health_check(self) -> dict:
        """GET /api/tags + gemma4:e4b 모델 존재 확인."""
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(f"{self._host}/api/tags")
                resp.raise_for_status()
                data = resp.json()
                models = [m["name"] for m in data.get("models", [])]
                has_model = any(self._model in m for m in models)
                return {
                    "status": "ok" if has_model else "warning",
                    "model_available": has_model,
                    "models": models,
                }
        except httpx.ConnectError:
            return {"status": "error", "message": "Ollama not running"}
        except Exception as exc:
            return {"status": "error", "message": str(exc)}
