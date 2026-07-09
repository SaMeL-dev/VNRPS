"""SummaryService — Gemma 4 E4B (Ollama) 씬 요약 — API_SPEC §7.5.

Ollama POST /api/chat. 씬 종료 시 비동기 호출.
gemma는 reasoning 모델이 아니므로 think 필드 미사용.
"""

from __future__ import annotations

import json
import os
from typing import Any

import httpx

# Ollama 추론 CPU 강제 옵션 (CLAUDE.md §11.4 — GPU는 SDXL 전용, Gemma 요약은 CPU).
# num_gpu=0 → 해당 추론을 GPU에 올리지 않고 CPU로 실행. ComfyUI SDXL과 GPU 경합 방지.
# ⚠ 의도된 하드코딩(자원 분배 정책). config로 노출하지 않는다.
_CPU_OPTIONS = {"num_gpu": 0}

# 최후 폴백 상수 (오픈소스 셀프호스팅 배선 실패 시에만 사용).
# ⚠ 이 값들은 "설정의 단일 소스"가 아니다. 단일 소스는 config.yaml의 ollama 섹션이며,
#   SettingsManager → deps.get_memory_manager → SummaryService(host=, model=) 경로로
#   주입된다. 아무것도 주입되지 않았을 때를 대비한 안전망일 뿐이다.
# 우선순위: 생성자 인자(config 주입) > 환경변수(OLLAMA_HOST/OLLAMA_MODEL) > 아래 폴백 상수.
_FALLBACK_OLLAMA_HOST = "http://127.0.0.1:11434"
_FALLBACK_OLLAMA_MODEL = "gemma4:e4b"

# 기본 타임아웃 150s (GitHub issue #25): CPU(num_gpu=0) Gemma 추론은 솔로 ~41s지만
# 병렬 재요약 연타 시 Ollama NUM_PARALLEL=1 직렬 큐(깊이 ~3)에서 누적 latency가
# 60s 클라이언트 타임아웃을 초과 → httpx.ReadTimeout 발생(TC-S10-03 재현).
# 직렬 큐 깊이 ~3 × 솔로 41s + 마진을 수용하도록 60s → 150s 상향.
_DEFAULT_TIMEOUT = 150.0


class SummaryService:
    """씬 요약 서비스. Ollama/Gemma 4 E4B를 통해 6하원칙 기반 JSON 요약 생성.

    summarize_scene() 반환값:
        {
            "title": str,           # 씬 제목 (15자 이내 권장)
            "summary": str,         # 요약 본문
            "characters": list[str],# 등장 인물 목록
            "time_of_day": str,     # 아침 / 오후 / 저녁 / 밤
        }
    """

    def __init__(
        self,
        host: str | None = None,
        model: str | None = None,
        timeout: float = _DEFAULT_TIMEOUT,
    ) -> None:
        """Args:
            host: Ollama 엔드포인트. 설정의 단일 소스는 config.yaml의 ollama.host/port이며
                deps 계층이 조립해 주입한다. None이면 OLLAMA_HOST 환경변수 → 폴백 상수 순.
            model: Ollama 모델 태그. 설정의 단일 소스는 config.yaml의 ollama.model이며
                deps 계층이 주입한다. 오픈소스 셀프호스터는 config.yaml에서 다른 Gemma
                변형이나 아예 다른 Ollama 모델로 코드 수정 없이 교체 가능. None이면
                OLLAMA_MODEL 환경변수 → 폴백 상수 순으로 해석한다(하드코딩 상수 금지).
        """
        # 우선순위: 명시 인자(config 주입) > 환경변수 > 폴백 상수.
        self._host = host or os.environ.get("OLLAMA_HOST") or _FALLBACK_OLLAMA_HOST
        self._model = model or os.environ.get("OLLAMA_MODEL") or _FALLBACK_OLLAMA_MODEL
        self._timeout = timeout

    async def summarize_scene(self, scene_turns: list[dict]) -> dict[str, Any]:
        """씬 턴 목록 → 6하원칙 기반 JSON 요약.

        Args:
            scene_turns: 씬에 포함된 턴 dict 목록.
                각 dict는 {turn_id, user_input, assistant_response, day, time_of_day} 포함.

        Returns:
            {
                "title": str,
                "summary": str,
                "characters": list[str],
                "time_of_day": str,
            }
        """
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
                    "options": _CPU_OPTIONS,
                },
            )
            resp.raise_for_status()
            result = resp.json()
            return json.loads(result["message"]["content"])

    async def summarize_daily(self, input_text: str, day: int) -> dict[str, Any]:
        """일일 종합 요약 — long_term 직행 INSERT용 (v0.2.10 trigger 2).

        memory_manager가 사전 조립한 input_text를 받아 Gemma 4 E4B에 단발 호출.
        입력은 [미요약 턴 원문] + [해당 일자 turn_window 슬롯들] 두 섹션 합산본.
        short_term 경유 X. ARCHITECTURE §3.4.1 / CLAUDE.md §11.3.1.

        Args:
            input_text: memory_manager가 조립한 입력 텍스트.
            day: 종료되는 날짜 (Day N).

        Returns:
            {
                "title": str,           # "Day N. 종합 요약" 고정 형식 권장
                "summary": str,         # 일일 종합 본문
                "characters": list[str],# 등장 인물 목록
            }
        """
        system = (
            f"Day {day}의 종합 결과를 객관적 관찰자 시점에서 요약.\n"
            "전체 흐름 + 핵심 사건 + 등장인물 변화 중심.\n"
            "페르소나 미적용. 6하원칙 기반.\n"
            f'출력은 JSON: {{"title": "Day {day}. 종합 요약", '
            '"summary": "...", "characters": [...]}'
        )

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                f"{self._host}/api/chat",
                json={
                    "model": self._model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": input_text},
                    ],
                    "format": "json",
                    "stream": False,
                    "options": _CPU_OPTIONS,
                },
            )
            resp.raise_for_status()
            result = resp.json()
            return json.loads(result["message"]["content"])

    async def health_check(self) -> dict:
        """GET /api/tags + 설정된 요약 모델(self._model) 존재 확인."""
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
