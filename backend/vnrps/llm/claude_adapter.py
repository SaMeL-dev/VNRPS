"""Claude LLM Adapter — API_SPEC §7.1.

anthropic SDK AsyncAnthropic를 사용한 Claude (Opus/Sonnet) 스트리밍 호출.
스트리밍 완료 후 last_usage에 실제 토큰 수 + 캐시 적중 통계를 기록.

11단계-B (v0.2.12) — 프롬프트 캐싱 (Anthropic ephemeral 1h):
- system 파라미터를 content block 배열로 전달 가능.
- 정적 prefix 마지막 블록에 `cache_control: {"type": "ephemeral", "ttl": "1h"}` 부착.
- 비용 multiplier: cache write 2.00× (첫 턴 1회), cache read 0.10× (이후).
- 모델별 최소 캐시 블록 크기:
  - Opus 4.7: 4096 tokens
  - Sonnet 4.5/4.6: 1024 tokens
  미만이면 cache_control 마커 부착해도 silently ignored됨 (코드는 그대로 부착 OK).

v0.2.13 — Output Order를 정적 prefix → 동적 suffix로 이동:
- image/suggestions 토글 변화 시 캐시 무효화 회피.
- 응답 직전 노출하여 LLM "방금 본 지시" 효과 + UX 자유 보장.
- 정적 prefix는 [1] Persona 통합 블록만 (PERSONA.md 전문 + 메타 태그 가이드).

캐시 무효화 케이스 (v0.2.13 갱신):
1. PERSONA.md 본문 수정 (특히 v0.2.10 메타 태그 출력 규칙 절)
2. 시스템 프롬프트 정적 prefix 구성 변경 ([1] Persona 블록 본문 변경)
3. 1시간 이상 자리 비움 (TTL "1h" 만료)
   ※ image/suggestions 토글 변화는 v0.2.13에서 Output Order 동적 이동으로 해소 (캐시 무효화 X)

Dual-Auth + Sonnet plan (2026-06-04 결정 / 2026-06-15 시행):
- 답변 LLM 옵션에 Sonnet 4.5/4.6 추가 (비용 완화 목적, QA 단계).
- dual-auth(OAuth) 경로: anthropic SDK 0.103.0 `AsyncAnthropic(auth_token=...)` 직접 지원
  으로 별도 `ClaudeOAuthAdapter` 분리 없이 본 어댑터의 `auth_mode` 분기만으로 처리.
  6.15 이후 dual-bucket billing 도입으로 부분 합법화 (사용자 책임).
- 모델별 최소 캐시 토큰을 MIN_CACHE_TOKENS 맵으로 분리.
"""

from __future__ import annotations

import logging
import os
from copy import deepcopy
from typing import Any, AsyncIterator

import httpx
from anthropic import AsyncAnthropic

from vnrps.schemas.settings import ClaudeAuthMode, ClaudeModelId

logger = logging.getLogger(__name__)

# 모델별 최소 캐시 블록 크기 (Anthropic 공식 문서).
# 미만이면 cache_control 마커가 silently ignored됨.
MIN_CACHE_TOKENS: dict[str, int] = {
    "claude-opus-4-7": 4096,
    "claude-sonnet-4-5": 1024,
    "claude-sonnet-4-6": 1024,
}

# 모델 미식별 시 fallback (Opus 기준의 보수적 임계).
_DEFAULT_MIN_CACHE_TOKENS = 4096

# Opus 4.7 최소 캐시 블록 크기 — 호환성 유지용 상수.
# 신규 코드는 MIN_CACHE_TOKENS[model] 사용 권장.
OPUS_MIN_CACHE_TOKENS = MIN_CACHE_TOKENS["claude-opus-4-7"]

# 정적 prefix 마지막 블록에 부착할 cache_control 마커.
EPHEMERAL_1H = {"type": "ephemeral", "ttl": "1h"}

# 프롬프트 캐싱 토글 (Phase 1~2 한정, plan 3-4 결정).
# False면 cache_control 마커 미부착 + 4096 underflow 경고 미출력.
# True 복귀만으로 기존 캐싱 로직 그대로 재활성화 가능.
ENABLE_PROMPT_CACHING = False


def attach_cache_control_to_last(
    static_blocks: list[dict],
    cache_control: dict | None = None,
) -> list[dict]:
    """정적 prefix 블록 리스트의 **마지막** 블록에 cache_control 마커를 부착.

    Args:
        static_blocks: 정적 prefix content block 배열 (각 원소는 `{"type":"text","text":...}`).
        cache_control: 마커. 기본 ephemeral 1h.

    Returns:
        deepcopy된 새 리스트. 원본 변경 없음.
        ENABLE_PROMPT_CACHING=False면 cache_control 미부착 사본만 반환.
    """
    if not ENABLE_PROMPT_CACHING:
        return list(static_blocks)
    if not static_blocks:
        return []
    out = deepcopy(static_blocks)
    out[-1]["cache_control"] = cache_control or EPHEMERAL_1H
    return out


def estimate_block_tokens(text: str) -> int:
    """휴리스틱 토큰 추정. 한국어/영어 혼합 기준 1 토큰 ≈ 2.5자.

    anthropic SDK의 `count_tokens()`은 별도 API 호출이 필요하므로 사전 측정용
    경고 로깅에는 본 휴리스틱만 사용 (정확도 ±20% 수준이면 4096 임계 판정에 충분).
    """
    if not text:
        return 0
    return max(1, int(len(text) / 2.5))


class ClaudeAdapter:
    def __init__(
        self,
        api_key: str | None = None,
        model: ClaudeModelId = "claude-opus-4-7",
        auth_mode: ClaudeAuthMode = "api_key",
        oauth_token: str | None = None,
        account_label: str | None = None,
    ) -> None:
        """Claude 어댑터.

        Args:
            api_key: Anthropic API 키. None이면 환경변수 `ANTHROPIC_API_KEY`로 fallback.
            model: 활성 모델 ID.
            auth_mode: "api_key"(기본) | "oauth". v0.2.17 dual-auth.
            oauth_token: auth_mode="oauth"일 때 사용할 Pro 구독 access_token.
            account_label: 활성 OAuth 계정 라벨 (로깅·응답 echo 용).
        """
        self._api_key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        self._model: ClaudeModelId = model
        self._auth_mode: ClaudeAuthMode = auth_mode
        self._oauth_token: str | None = oauth_token
        self._account_label: str | None = account_label
        self._client: AsyncAnthropic | None = None
        # last_usage 키: input_tokens / output_tokens / cache_read_tokens / cache_creation_tokens
        self.last_usage: dict | None = None

        # OAuth 모드 진입 시 silent billing 경고 (생성자에서도 1회 점검).
        if self._auth_mode == "oauth":
            self._warn_if_silent_billing_risk()

    def _get_client(self) -> AsyncAnthropic:
        if self._client is None:
            # anthropic SDK 0.103.0: api_key/auth_token 둘 다 명시 인자 우선.
            # 동일 키를 두 번 안 넣고 모드별 분기.
            if self._auth_mode == "oauth":
                if not self._oauth_token:
                    raise RuntimeError(
                        "auth_mode='oauth'인데 oauth_token이 비어 있습니다. "
                        "set_auth로 활성 토큰을 설정해 주세요."
                    )
                self._client = AsyncAnthropic(auth_token=self._oauth_token)
            else:
                self._client = AsyncAnthropic(api_key=self._api_key)
        return self._client

    def _invalidate_client(self) -> None:
        """auth/model 변경 시 호출. 다음 _get_client() 호출에서 재생성."""
        self._client = None

    def _warn_if_silent_billing_risk(self) -> None:
        """OAuth 모드인데 `ANTHROPIC_API_KEY` 환경변수가 설정돼 있으면 경고.

        anthropic SDK 0.103.0은 명시 인자(auth_token)가 우선이라 실제 충돌은 발생 안 함.
        그러나 향후 SDK 동작 변경 또는 다른 SDK 경로 사용 시 silent billing 위험 존재.
        키워드 `silent_billing_risk`로 grep 가능하게 로깅.
        """
        env_key = os.environ.get("ANTHROPIC_API_KEY")
        if env_key:
            logger.warning(
                "silent_billing_risk: auth_mode='oauth' 활성 중이나 환경변수 "
                "ANTHROPIC_API_KEY가 설정돼 있습니다. anthropic SDK 0.103.0은 명시 "
                "auth_token이 우선이라 즉시 충돌은 없으나, 검증이 필요합니다."
            )

    @property
    def model(self) -> ClaudeModelId:
        """현재 활성 모델 ID. POST /llm/switch + llm_switched payload용."""
        return self._model

    @property
    def auth_mode(self) -> ClaudeAuthMode:
        """현재 활성 인증 모드. POST /llm/switch 응답 echo용."""
        return self._auth_mode

    @property
    def account_label(self) -> str | None:
        """현재 활성 OAuth 계정 라벨. api_key 모드 또는 미설정 시 None."""
        return self._account_label

    def set_model(self, model: ClaudeModelId) -> None:
        """런타임 모델 교체.

        호출자(POST /llm/switch 핸들러)는 본 메서드 호출 후 settings.llm.claude.model도
        영구 갱신해야 함 (SettingsManager.patch 경유).
        AsyncAnthropic client는 모델 비의존이지만 일관성 위해 무효화.
        """
        if model not in MIN_CACHE_TOKENS:
            # 신규 모델 ID 추가 시 MIN_CACHE_TOKENS 맵 동시 갱신 필요.
            logger.warning(
                "set_model: %s가 MIN_CACHE_TOKENS 맵에 없음. fallback=%d 사용.",
                model, _DEFAULT_MIN_CACHE_TOKENS,
            )
        self._model = model
        self._invalidate_client()

    def set_auth(
        self,
        auth_mode: ClaudeAuthMode,
        oauth_token: str | None = None,
        account_label: str | None = None,
    ) -> None:
        """런타임 인증 모드 교체 (v0.2.17 dual-auth).

        - auth_mode="api_key": 기존 api_key로 복귀. oauth_token/label은 무시.
        - auth_mode="oauth": oauth_token 필수. account_label은 응답 echo용.

        호출 직후 `_client` 캐시를 무효화하여 다음 stream_response가 새 인증으로 진입.
        """
        if auth_mode not in ("api_key", "oauth"):
            raise ValueError(f"invalid auth_mode: {auth_mode}")
        if auth_mode == "oauth" and not oauth_token:
            raise ValueError("auth_mode='oauth'는 oauth_token 필수입니다.")

        self._auth_mode = auth_mode
        if auth_mode == "oauth":
            self._oauth_token = oauth_token
            self._account_label = account_label
            self._warn_if_silent_billing_risk()
        else:
            self._oauth_token = None
            self._account_label = None

        self._invalidate_client()
        logger.info(
            "set_auth: auth_mode=%s label=%s",
            auth_mode, account_label,
        )

    def _min_cache_tokens(self) -> int:
        """현재 모델의 최소 캐시 블록 크기."""
        return MIN_CACHE_TOKENS.get(self._model, _DEFAULT_MIN_CACHE_TOKENS)

    async def stream_response(
        self,
        system_prompt: str | list[dict],
        messages: list[dict],
        temperature: float = 1.0,
        max_tokens: int = 4096,
    ) -> AsyncIterator[str]:
        """Claude Messages API 스트리밍 호출. 텍스트 청크를 yield.

        Args:
            system_prompt:
                - `str`: 기존 인터페이스 (단일 문자열, 캐싱 미적용)
                - `list[dict]`: content block 배열 (캐싱 적용 가능, §11단계-B)
                  각 원소 형태: `{"type": "text", "text": "...", "cache_control": {...}?}`
            messages: working_context + 신규 입력 (§8.2)
            temperature: §11.1 LLM config
            max_tokens: §11.1 LLM config

        last_usage 갱신 (스트리밍 정상 완료 시):
            {
              "input_tokens": int,
              "output_tokens": int,
              "cache_read_tokens": int,        # 캐시 적중분
              "cache_creation_tokens": int,    # 캐시 쓰기분
            }
        소비자가 break로 중단한 경우(거부 감지 등) last_usage는 갱신되지 않음.
        """
        self.last_usage = None
        client = self._get_client()

        # content block 배열 모드 사전 점검 (모델별 임계 미만 경고)
        # ENABLE_PROMPT_CACHING=False면 경고도 생략 (cache_control 미부착이므로 무의미).
        if isinstance(system_prompt, list) and ENABLE_PROMPT_CACHING:
            self._warn_if_cache_underflow(system_prompt)

        async with client.messages.stream(
            model=self._model,
            max_tokens=max_tokens,
            temperature=temperature,
            system=system_prompt,  # str 또는 list[dict] 모두 anthropic SDK가 수용
            messages=messages,
        ) as stream:
            async for text in stream.text_stream:
                yield text
            final = await stream.get_final_message()
            usage = final.usage
            self.last_usage = {
                "input_tokens": getattr(usage, "input_tokens", 0) or 0,
                "output_tokens": getattr(usage, "output_tokens", 0) or 0,
                "cache_read_tokens": getattr(usage, "cache_read_input_tokens", 0) or 0,
                "cache_creation_tokens": getattr(usage, "cache_creation_input_tokens", 0) or 0,
            }
            self._log_cache_stats(self.last_usage)

    def _warn_if_cache_underflow(self, system_blocks: list[dict]) -> None:
        """정적 prefix 합산 토큰이 현재 모델의 MIN_CACHE_TOKENS 미만이면 경고 출력.

        cache_control 마커 부착된 블록까지의 누적 토큰을 계산.
        마커가 부착된 블록이 없으면 캐싱 의도 없음 → 점검 skip.

        모델별 임계 (Anthropic 공식):
        - Opus 4.7: 4096 tokens
        - Sonnet 4.5/4.6: 1024 tokens
        """
        cached_until_idx: int | None = None
        for i, block in enumerate(system_blocks):
            if isinstance(block, dict) and block.get("cache_control"):
                cached_until_idx = i
        if cached_until_idx is None:
            return

        total_chars = 0
        for block in system_blocks[: cached_until_idx + 1]:
            if isinstance(block, dict) and block.get("type") == "text":
                total_chars += len(block.get("text", ""))
        est_tokens = estimate_block_tokens("x" * total_chars)
        min_tokens = self._min_cache_tokens()
        if est_tokens < min_tokens:
            logger.warning(
                "캐시 미적용 가능성 (정적 prefix 토큰 부족: ~%d tokens < %d, model=%s). "
                "cache_control 마커는 silently ignored됨.",
                est_tokens,
                min_tokens,
                self._model,
            )

    @staticmethod
    def _log_cache_stats(usage: dict[str, Any]) -> None:
        """캐시 적중 통계 로깅 (debug 가시성).

        예: "캐시 적중: 4523 tokens / 신규 처리: 1240 tokens / 절감률: 78.5%"
        """
        cache_read = usage.get("cache_read_tokens", 0)
        cache_creation = usage.get("cache_creation_tokens", 0)
        input_tokens = usage.get("input_tokens", 0)
        # 캐시 미적용 호출(첫 호출 또는 prefix < 4096)이면 cache_read=0
        if cache_read == 0 and cache_creation == 0:
            logger.debug(
                "캐시 없음 / 입력 %d tokens / 출력 %d tokens",
                input_tokens,
                usage.get("output_tokens", 0),
            )
            return
        # cache_read가 있으면 적중. cache_creation은 첫 쓰기 또는 TTL 만료 후 재쓰기 시점.
        total = cache_read + input_tokens + cache_creation
        ratio = (cache_read / total * 100.0) if total > 0 else 0.0
        logger.info(
            "캐시 적중: %d tokens / 신규 처리: %d tokens / 캐시 쓰기: %d / 절감률: %.1f%%",
            cache_read,
            input_tokens,
            cache_creation,
            ratio,
        )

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
