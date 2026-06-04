"""LLM API — POST /llm/switch.

API_SPEC §5.8 (v0.2.4 정합 — scope enum: "permanent" | "scene").

Dual-Auth + Sonnet plan (2026-06-04 결정):
- 답변 LLM Claude 모델 변경 지원 (`target_model` 옵션 신규).
- `target_model` 또는 (미래) `target_auth_mode` 지정 시 scope는 항상 permanent로 강제.
  (모델/인증 모드 변경은 씬 단위 임시 전환 대상이 아님 — 영구 설정 영역)
- dual-auth(OAuth) 경로는 6.15 dual-bucket billing 도입 후 별도 작업.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from vnrps.api.deps import RequestContext, get_services, parse_headers
from vnrps.db.repositories.turns_repo import TurnsRepository
from vnrps.schemas.settings import ClaudeModelId

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/llm", tags=["llm"])


# ────────────────────────────────────────────────────────────────
# 요청 / 응답 모델 — §5.8.2 / §5.8.3
# ────────────────────────────────────────────────────────────────


class LLMSwitchRequest(BaseModel):
    target_provider: Literal["claude", "gemini"]
    scope: Literal["permanent", "scene"] = "permanent"
    # 주석: scope="scene"은 5턴 임계 또는 [TIME_ADVANCE: day] 발생 시 자동 복귀.

    # Dual-Auth + Sonnet plan (2026-06-04):
    # - 미지정(None) 시 현재 settings.llm.claude.model 유지.
    # - 지정 시 settings.llm.claude.model 영구 갱신 + ClaudeAdapter._model 즉시 갱신.
    # - target_provider != "claude" 인데 target_model 지정 시 400 검증.
    target_model: Optional[ClaudeModelId] = None


class LLMSwitchResponse(BaseModel):
    active_provider: Literal["claude", "gemini"]
    scope: Literal["permanent", "scene"]
    switched_at: datetime
    # Dual-Auth + Sonnet plan (2026-06-04):
    # 응답 시점의 활성 Claude 모델. provider=gemini라도 settings 상의 claude.model를 반환.
    active_model: ClaudeModelId


# ────────────────────────────────────────────────────────────────
# POST /llm/switch — §5.8
# ────────────────────────────────────────────────────────────────


@router.post("/switch")
async def post_llm_switch(
    body: LLMSwitchRequest,
    ctx: RequestContext = Depends(parse_headers),
) -> LLMSwitchResponse:
    """메인 LLM 수동 전환 — API_SPEC §5.8.

    scope 동작 (v0.2.4):
    - "permanent": llm_adapter scope_state 갱신 + config.yaml의 llm.active_provider 영구 갱신.
    - "scene": llm_adapter scope_state만 갱신. config.yaml 미수정.
                ARCHITECTURE §3.4.1 트리거(5턴 임계 또는 [TIME_ADVANCE: day]) 시 자동 복귀.
                자동 복귀는 orchestrator.process_turn → llm_adapter.maybe_auto_revert에서 수행.

    Dual-Auth + Sonnet plan (2026-06-04):
    - target_model 지정 시 scope를 항상 permanent로 강제 (모델 변경은 영구 설정 영역).
    - target_model은 target_provider="claude"일 때만 의미. 다른 provider와 함께 지정 시 400.
    """
    svc = get_services()

    # target_provider != "claude" + target_model 동시 지정 시 검증 실패
    if body.target_model is not None and body.target_provider != "claude":
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "VALIDATION_FAILED",
                    "stage": "validation",
                    "message": "target_model은 target_provider='claude'일 때만 지정 가능합니다.",
                }
            },
        )

    # target_model 지정 시 scope 강제 permanent (plan Phase C).
    # 모델 변경은 씬 단위 임시 전환 대상이 아님 — config.yaml 영속화 필수.
    effective_scope: Literal["permanent", "scene"] = body.scope
    if body.target_model is not None and effective_scope != "permanent":
        logger.info(
            "POST /llm/switch: target_model 지정 시 scope=permanent 강제 "
            "(요청 scope=%s 무시)",
            body.scope,
        )
        effective_scope = "permanent"

    # scope="scene" 진입 시 현재 day 기록 (관찰성 용도, llm_adapter._scope_state["scope_origin_day"])
    current_day: Optional[int] = None
    if effective_scope == "scene":
        current_day = await _resolve_current_day(svc, ctx)

    result = svc.llm_adapter.switch_provider(
        target_provider=body.target_provider,
        scope=effective_scope,
        current_day=current_day,
    )

    # ClaudeAdapter 모델 즉시 갱신 (영속화 전에 먼저 메모리 상태 반영)
    if body.target_model is not None:
        try:
            svc.llm_adapter._claude.set_model(body.target_model)
        except Exception as e:  # noqa: BLE001 — set_model 자체는 예외를 던지지 않음, 방어 코드
            logger.error("ClaudeAdapter.set_model 실패: %s", e)
            raise HTTPException(
                status_code=500,
                detail={
                    "error": {
                        "code": "LLM_ADAPTER_UPDATE_FAILED",
                        "stage": "internal",
                        "message": "LLM 어댑터 모델 갱신에 실패했습니다.",
                    }
                },
            )

    # §5.8.3 + Dual-Auth plan:
    # - scope=permanent → config.yaml의 llm.active_provider 갱신
    # - target_model 지정 → config.yaml의 llm.claude.model 갱신
    if effective_scope == "permanent" or body.target_model is not None:
        patch_payload: dict = {"llm": {}}
        if effective_scope == "permanent":
            patch_payload["llm"]["active_provider"] = body.target_provider
        if body.target_model is not None:
            patch_payload["llm"]["claude"] = {"model": body.target_model}
        try:
            svc.settings_manager.patch(patch_payload)
        except Exception as e:
            # provider 전환 자체는 성공했으나 영속화 실패 시 500.
            logger.error("config.yaml 갱신 실패: %s", e)
            raise HTTPException(
                status_code=500,
                detail={
                    "error": {
                        "code": "SETTINGS_PERSIST_FAILED",
                        "stage": "internal",
                        "message": "설정 영속화에 실패했습니다.",
                    }
                },
            )

    switched_at = datetime.now(timezone.utc)
    # 응답 시점의 활성 모델 — settings 기준 (set_model + patch 모두 반영됨)
    active_model = svc.settings_manager.settings.llm.claude.model
    logger.info(
        "POST /llm/switch: target=%s scope=%s model=%s (session=%s)",
        body.target_provider, effective_scope, active_model, ctx.session_id,
    )
    return LLMSwitchResponse(
        active_provider=result["active_provider"],
        scope=result["scope"],
        switched_at=switched_at,
        active_model=active_model,
    )


# ────────────────────────────────────────────────────────────────
# 내부 헬퍼
# ────────────────────────────────────────────────────────────────


async def _resolve_current_day(svc, ctx: RequestContext) -> Optional[int]:
    """현재 활성 세션의 최신 턴 `day`를 조회. 없으면 None."""
    try:
        factory = await svc.get_db_session_factory(ctx.story_id, ctx.user_id, ctx.session_id)
        async with factory() as db:
            turns_repo = TurnsRepository(db)
            current_turn_id = await turns_repo.get_current_turn_id(ctx.session_id)
            if current_turn_id < 0:
                return None
            last_turn = await turns_repo.get(ctx.session_id, current_turn_id)
            if last_turn:
                return last_turn.get("day")
    except Exception as e:
        # day 조회 실패는 fatal 아님. scope_origin_day는 관찰성 용도.
        logger.warning("current_day 조회 실패 (무시): %s", e)
    return None
