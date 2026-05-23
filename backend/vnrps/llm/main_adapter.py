"""LLM Adapter — Claude/Gemini 통합 인터페이스.

provider 파라미터로 Claude 또는 Gemini에 위임.
거부 감지·retry·turn_paused 흐름은 Orchestrator가 담당 (§5.1.4, S-15).
스트리밍 완료 후 last_usage를 활성 어댑터에서 포워딩.

scope_state (v0.2.10, API_SPEC §5.8.2 / ARCHITECTURE §4.6.1):
- `permanent`: 영구 전환 (config.yaml의 active_provider 갱신은 호출자 책임)
- `scene`: 씬 단위 임시 전환. ARCHITECTURE §3.4.1 트리거 1(turn_window 생성)
  또는 2([TIME_ADVANCE: day]) 중 먼저 발생 시 default provider로 자동 복귀.
"""

from __future__ import annotations

import logging
from typing import AsyncIterator, Literal, Optional

from vnrps.llm.claude_adapter import ClaudeAdapter
from vnrps.llm.gemini_adapter import GeminiAdapter

logger = logging.getLogger(__name__)


ScopeLiteral = Literal["permanent", "scene"]
ProviderLiteral = Literal["claude", "gemini"]


class LLMAdapter:
    def __init__(
        self,
        claude: ClaudeAdapter | None = None,
        gemini: GeminiAdapter | None = None,
        default_provider: ProviderLiteral = "claude",
    ) -> None:
        self._claude = claude or ClaudeAdapter()
        self._gemini = gemini or GeminiAdapter()
        self.last_usage: dict | None = None

        # v0.2.10 scope_state. switch_provider / set_scope 로 갱신,
        # maybe_auto_revert에서 §3.4.1 트리거 발화 시 default_provider 복귀.
        self._default_provider: ProviderLiteral = default_provider
        self._scope_state: dict = {
            "scope": "permanent",
            "active_provider": default_provider,
            # scope=scene 활성화 시 시작 day 기록. 디버깅·관찰성 용도.
            "scope_origin_day": None,
            # scope=scene 진입 직전 provider — 자동 복귀 시 사용 가능.
            # 현재 명세는 default_provider로 복귀하므로 기본은 None.
            "previous_provider": None,
        }

    # ────────────────────────────────────────────────────────────────
    # provider 전환 / scope 관리 (v0.2.10, API_SPEC §5.8.2)
    # ────────────────────────────────────────────────────────────────

    def set_scope(
        self,
        scope: ScopeLiteral,
        current_day: Optional[int] = None,
    ) -> None:
        """provider 전환 없이 scope만 갱신.

        Args:
            scope: "permanent" | "scene"
            current_day: scope="scene" 진입 시 시작 day 기록 (선택)
        """
        self._scope_state["scope"] = scope
        if scope == "scene":
            self._scope_state["scope_origin_day"] = current_day
        else:
            self._scope_state["scope_origin_day"] = None
            self._scope_state["previous_provider"] = None

    def switch_provider(
        self,
        target_provider: ProviderLiteral,
        scope: ScopeLiteral = "permanent",
        current_day: Optional[int] = None,
    ) -> dict:
        """메인 LLM 수동 전환 (API_SPEC §5.8.2).

        Args:
            target_provider: 전환할 provider ("claude" | "gemini")
            scope: "permanent"(기본) | "scene"
            current_day: scope="scene" 진입 시 시작 day 기록 (선택)

        Returns:
            {"active_provider": ProviderLiteral, "scope": ScopeLiteral}
            호출자(POST /llm/switch 핸들러)가 응답 페이로드 구성에 사용.
        """
        previous = self._scope_state.get("active_provider", self._default_provider)
        self._scope_state["active_provider"] = target_provider
        self._scope_state["scope"] = scope
        if scope == "scene":
            self._scope_state["scope_origin_day"] = current_day
            self._scope_state["previous_provider"] = previous
        else:
            self._scope_state["scope_origin_day"] = None
            self._scope_state["previous_provider"] = None
            # permanent 전환은 default_provider도 갱신 (이후 scene 복귀 기준점)
            self._default_provider = target_provider
        logger.info(
            "switch_provider: target=%s scope=%s (prev=%s, day=%s)",
            target_provider, scope, previous, current_day,
        )
        return {"active_provider": target_provider, "scope": scope}

    async def maybe_auto_revert(
        self,
        time_advance: Optional[str],
        last_window_just_created: bool,
        current_day: Optional[int] = None,
    ) -> Optional[ProviderLiteral]:
        """씬 종료 트리거 발생 시 default provider로 자동 복귀.

        ARCHITECTURE §3.4.1 / §4.6.1 + API_SPEC §5.8.2:
        - 트리거 1: 5턴 임계 도달 (turn_window 생성)
        - 트리거 2: `[TIME_ADVANCE: day]` 감지 (daily_summary 생성)

        scope=permanent 상태에서는 no-op.

        Args:
            time_advance: 이번 턴의 [TIME_ADVANCE: <unit>] 파싱 결과 (None 가능)
            last_window_just_created: 이번 턴에서 turn_window 슬롯이 INSERT되었는지
            current_day: 현재 일자 (로깅 용도)

        Returns:
            복귀 발동 시 새 active_provider, 미발동 시 None.
        """
        if self._scope_state.get("scope") != "scene":
            return None

        if not (last_window_just_created or time_advance == "day"):
            return None

        # 자동 복귀: default_provider로 회귀 + scope=permanent
        previous = self._scope_state.get("active_provider")
        self._scope_state["active_provider"] = self._default_provider
        self._scope_state["scope"] = "permanent"
        self._scope_state["scope_origin_day"] = None
        self._scope_state["previous_provider"] = None
        logger.info(
            "scope=scene 자동 복귀: %s → %s (current_day=%s, trigger_window=%s, trigger_day=%s)",
            previous, self._default_provider, current_day,
            last_window_just_created, time_advance == "day",
        )
        return self._default_provider

    @property
    def active_provider(self) -> ProviderLiteral:
        """현재 활성 provider 반환 (scope_state 기준)."""
        return self._scope_state.get("active_provider", self._default_provider)

    @property
    def scope(self) -> ScopeLiteral:
        """현재 scope 반환."""
        return self._scope_state.get("scope", "permanent")

    # ────────────────────────────────────────────────────────────────
    # LLM 호출 (기존 인터페이스 유지)
    # ────────────────────────────────────────────────────────────────

    async def stream_response(
        self,
        system_prompt: str | list[dict],
        messages: list[dict],
        provider: str = "claude",
        temperature: float = 1.0,
        max_tokens: int = 4096,
    ) -> AsyncIterator[str]:
        """LLM 스트리밍 호출. provider에 따라 적절한 어댑터에 위임.

        Args:
            system_prompt:
                - `str`: 양 provider 호환 (기존 인터페이스).
                - `list[dict]`: Claude content block 배열 (11단계-B 캐싱용).
                  Gemini는 list 수용 시 각 블록의 text 필드만 추출해 단일 문자열로 합침
                  (Gemini는 명시적 캐시 API 미지원).
            provider: "claude" | "gemini"
            temperature/max_tokens: §11.1 LLM config

        스트리밍 정상 완료 후 self.last_usage에 활성 어댑터의 usage 포워딩.
        Claude의 경우 cache_read_tokens / cache_creation_tokens 키도 포함됨.

        v0.2.10 scope_state·maybe_auto_revert와 충돌 없음:
        last_usage는 dict 객체로, 키 추가는 기존 스코프 로직에 영향 0
        (스코프 로직은 _scope_state만 사용).
        """
        self.last_usage = None
        if provider == "gemini":
            # Gemini는 content block 배열 미지원. list로 받았으면 text만 합쳐 문자열로 변환.
            gemini_system = (
                self._blocks_to_string(system_prompt)
                if isinstance(system_prompt, list)
                else system_prompt
            )
            async for chunk in self._gemini.stream_response(
                system_prompt=gemini_system,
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

    @staticmethod
    def _blocks_to_string(blocks: list[dict]) -> str:
        """content block 배열 → 단일 문자열 (Gemini 호환용).

        cache_control 마커는 무시. 각 텍스트 블록만 \\n\\n으로 연결.
        """
        parts: list[str] = []
        for block in blocks:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
        return "\n\n".join(parts)

    async def health_check(self, provider: str = "claude") -> dict:
        if provider == "gemini":
            return await self._gemini.health_check()
        return await self._claude.health_check()
