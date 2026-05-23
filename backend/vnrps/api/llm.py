"""LLM API — POST /llm/switch.

API_SPEC §5.8 (v0.2.4 정합 — scope enum: "permanent" | "scene").
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from vnrps.api.deps import RequestContext, get_services, parse_headers
from vnrps.db.repositories.turns_repo import TurnsRepository

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/llm", tags=["llm"])


# ────────────────────────────────────────────────────────────────
# 요청 / 응답 모델 — §5.8.2 / §5.8.3
# ────────────────────────────────────────────────────────────────


class LLMSwitchRequest(BaseModel):
    target_provider: Literal["claude", "gemini"]
    scope: Literal["permanent", "scene"] = "permanent"
    # 주석: scope="scene"은 5턴 임계 또는 [TIME_ADVANCE: day] 발생 시 자동 복귀.


class LLMSwitchResponse(BaseModel):
    active_provider: Literal["claude", "gemini"]
    scope: Literal["permanent", "scene"]
    switched_at: datetime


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
    """
    svc = get_services()

    # scope="scene" 진입 시 현재 day 기록 (관찰성 용도, llm_adapter._scope_state["scope_origin_day"])
    current_day: Optional[int] = None
    if body.scope == "scene":
        current_day = await _resolve_current_day(svc, ctx)

    result = svc.llm_adapter.switch_provider(
        target_provider=body.target_provider,
        scope=body.scope,
        current_day=current_day,
    )

    # §5.8.3: scope=permanent는 config.yaml의 llm.active_provider도 갱신
    if body.scope == "permanent":
        try:
            svc.settings_manager.patch({"llm": {"active_provider": body.target_provider}})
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
    logger.info(
        "POST /llm/switch: target=%s scope=%s (session=%s)",
        body.target_provider, body.scope, ctx.session_id,
    )
    return LLMSwitchResponse(
        active_provider=result["active_provider"],
        scope=result["scope"],
        switched_at=switched_at,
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
