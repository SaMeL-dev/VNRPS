"""LLM API — POST /llm/switch + /llm/oauth/accounts (v0.2.17).

API_SPEC §5.8 (v0.2.4 정합 — scope enum: "permanent" | "scene").

Dual-Auth + Sonnet plan (2026-06-04 결정 / 2026-06-15 시행):
- 답변 LLM Claude 모델 변경 지원 (`target_model`).
- 인증 모드 변경 지원 (`target_auth_mode` + `target_oauth_account_id`) — v0.2.17.
- `target_model` / `target_auth_mode` / `target_oauth_account_id` 중 하나라도 지정 시
  scope는 항상 permanent로 강제 (모델·인증 변경은 영구 설정 영역).
- dual-auth(OAuth) 경로는 anthropic SDK 0.103.0 `auth_token=` 직접 지원으로 어댑터
  분리 없이 ClaudeAdapter.set_auth 분기만으로 처리.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from vnrps.api.deps import RequestContext, get_services, parse_headers
from vnrps.db.repositories.turns_repo import TurnsRepository
from vnrps.schemas.settings import ClaudeAuthMode, ClaudeModelId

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

    # Dual-Auth (v0.2.17):
    # - target_auth_mode: 인증 모드 변경. "api_key" | "oauth".
    # - target_oauth_account_id: target_auth_mode="oauth"일 때 필수.
    # - target_provider != "claude"와 동시 지정 시 400.
    target_auth_mode: Optional[ClaudeAuthMode] = None
    target_oauth_account_id: Optional[str] = None


class LLMSwitchResponse(BaseModel):
    active_provider: Literal["claude", "gemini"]
    scope: Literal["permanent", "scene"]
    switched_at: datetime
    # Dual-Auth + Sonnet plan (2026-06-04):
    # 응답 시점의 활성 Claude 모델. provider=gemini라도 settings 상의 claude.model를 반환.
    active_model: ClaudeModelId
    # Dual-Auth (v0.2.17):
    # 응답 시점의 활성 인증 모드 + 활성 OAuth 계정 라벨 (api_key 모드면 None).
    active_auth_mode: ClaudeAuthMode
    active_oauth_account_label: Optional[str] = None


# ────────────────────────────────────────────────────────────────
# OAuth 계정 관리 모델 (v0.2.17)
# ────────────────────────────────────────────────────────────────


class OAuthAccountCreateRequest(BaseModel):
    label: str
    access_token: str


class OAuthAccountMeta(BaseModel):
    """OAuth 계정 메타 (access_token 미포함). GET/POST 응답용."""

    account_id: str
    label: str
    issued_at: datetime
    expires_at: datetime
    active: bool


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

    Dual-Auth + Sonnet plan (2026-06-04 / 2026-06-15 시행):
    - target_model / target_auth_mode / target_oauth_account_id 중 하나라도 지정 시
      scope를 permanent로 강제 (모델·인증 변경은 영구 설정 영역).
    - target_model은 target_provider="claude"일 때만 의미. 다른 provider와 함께 지정 시 400.
    - target_auth_mode="oauth" → target_oauth_account_id 필수.
    - 지정된 OAuth 계정이 만료(expires_at < now) 시 400 OAUTH_ACCOUNT_EXPIRED.
    """
    svc = get_services()

    # 1. target_provider != "claude" + Claude 전용 필드 동시 지정 시 검증 실패
    claude_only_fields = (
        body.target_model is not None
        or body.target_auth_mode is not None
        or body.target_oauth_account_id is not None
    )
    if claude_only_fields and body.target_provider != "claude":
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "VALIDATION_FAILED",
                    "stage": "validation",
                    "message": (
                        "target_model / target_auth_mode / target_oauth_account_id는 "
                        "target_provider='claude'일 때만 지정 가능합니다."
                    ),
                }
            },
        )

    # 2. target_auth_mode="oauth" → target_oauth_account_id 필수 + 계정 존재 + 만료 검증
    if body.target_auth_mode == "oauth":
        if not body.target_oauth_account_id:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": {
                        "code": "VALIDATION_FAILED",
                        "stage": "validation",
                        "message": (
                            "target_auth_mode='oauth'는 target_oauth_account_id가 필요합니다."
                        ),
                    }
                },
            )
        account = svc.settings_manager.get_oauth_account(body.target_oauth_account_id)
        if account is None:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": {
                        "code": "OAUTH_ACCOUNT_NOT_FOUND",
                        "stage": "validation",
                        "message": (
                            f"등록되지 않은 OAuth 계정입니다: {body.target_oauth_account_id}"
                        ),
                    }
                },
            )
        if account.expires_at < datetime.now(timezone.utc):
            raise HTTPException(
                status_code=400,
                detail={
                    "error": {
                        "code": "OAUTH_ACCOUNT_EXPIRED",
                        "stage": "validation",
                        "message": (
                            f"OAuth 계정 토큰이 만료되었습니다 (expires_at={account.expires_at.isoformat()})."
                        ),
                    }
                },
            )

    # 3. scope 강제 permanent — model/auth/account 중 하나라도 지정 시.
    effective_scope: Literal["permanent", "scene"] = body.scope
    if claude_only_fields and effective_scope != "permanent":
        logger.info(
            "POST /llm/switch: model/auth 지정 시 scope=permanent 강제 (요청 scope=%s 무시)",
            body.scope,
        )
        effective_scope = "permanent"

    # 4. scope="scene" 진입 시 current_day 기록 (관찰성)
    current_day: Optional[int] = None
    if effective_scope == "scene":
        current_day = await _resolve_current_day(svc, ctx)

    result = svc.llm_adapter.switch_provider(
        target_provider=body.target_provider,
        scope=effective_scope,
        current_day=current_day,
    )

    # 5. ClaudeAdapter 모델 즉시 갱신
    if body.target_model is not None:
        try:
            svc.llm_adapter._claude.set_model(body.target_model)
        except Exception as e:  # noqa: BLE001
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

    # 6. ClaudeAdapter 인증 모드 즉시 갱신
    if body.target_auth_mode is not None:
        try:
            if body.target_auth_mode == "oauth":
                # 위 단계에서 account 존재·만료 검증 완료
                acc = svc.settings_manager.get_oauth_account(body.target_oauth_account_id)
                svc.llm_adapter._claude.set_auth(
                    auth_mode="oauth",
                    oauth_token=acc.access_token,
                    account_label=acc.label,
                )
            else:
                svc.llm_adapter._claude.set_auth(auth_mode="api_key")
        except Exception as e:  # noqa: BLE001
            logger.error("ClaudeAdapter.set_auth 실패: %s", e)
            raise HTTPException(
                status_code=500,
                detail={
                    "error": {
                        "code": "LLM_ADAPTER_UPDATE_FAILED",
                        "stage": "internal",
                        "message": "LLM 어댑터 인증 모드 갱신에 실패했습니다.",
                    }
                },
            )

    # 7. 영속화: scope=permanent or model/auth 변경 시 config.yaml 갱신
    if effective_scope == "permanent" or claude_only_fields:
        patch_payload: dict = {"llm": {}}
        if effective_scope == "permanent":
            patch_payload["llm"]["active_provider"] = body.target_provider
        if body.target_model is not None:
            patch_payload["llm"].setdefault("claude", {})["model"] = body.target_model
        try:
            if patch_payload["llm"]:
                svc.settings_manager.patch(patch_payload)
            # auth_mode / active_oauth_account_id는 PROTECTED_FIELDS 글로브와 무관하지만,
            # patch_payload 경로에 access_token이 섞이지 않도록 별도 헬퍼로 영속화.
            if body.target_auth_mode is not None:
                svc.settings_manager.set_auth_mode(body.target_auth_mode)
                if body.target_auth_mode == "oauth":
                    svc.settings_manager.set_active_oauth_account(body.target_oauth_account_id)
                else:
                    svc.settings_manager.set_active_oauth_account(None)
        except Exception as e:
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
    settings = svc.settings_manager.settings
    active_model = settings.llm.claude.model
    active_auth_mode = settings.llm.claude.auth_mode
    active_label: Optional[str] = None
    if active_auth_mode == "oauth" and settings.llm.claude.active_oauth_account_id:
        acc = svc.settings_manager.get_oauth_account(
            settings.llm.claude.active_oauth_account_id
        )
        active_label = acc.label if acc else None

    logger.info(
        "POST /llm/switch: target=%s scope=%s model=%s auth=%s label=%s (session=%s)",
        body.target_provider, effective_scope, active_model,
        active_auth_mode, active_label, ctx.session_id,
    )
    return LLMSwitchResponse(
        active_provider=result["active_provider"],
        scope=result["scope"],
        switched_at=switched_at,
        active_model=active_model,
        active_auth_mode=active_auth_mode,
        active_oauth_account_label=active_label,
    )


# ────────────────────────────────────────────────────────────────
# OAuth 계정 관리 (v0.2.17)
# ────────────────────────────────────────────────────────────────


@router.get("/oauth/accounts")
async def list_oauth_accounts() -> dict[str, list[OAuthAccountMeta]]:
    """등록된 OAuth 계정 메타 조회. access_token은 응답에 미포함."""
    svc = get_services()
    settings = svc.settings_manager.settings
    active_id = settings.llm.claude.active_oauth_account_id
    items = [
        OAuthAccountMeta(
            account_id=a.account_id,
            label=a.label,
            issued_at=a.issued_at,
            expires_at=a.expires_at,
            active=(a.account_id == active_id),
        )
        for a in settings.llm.claude.oauth_accounts
    ]
    return {"accounts": items}


@router.post("/oauth/accounts", status_code=201)
async def create_oauth_account(body: OAuthAccountCreateRequest) -> OAuthAccountMeta:
    """OAuth 계정 신규 등록.

    - 서버에서 account_id (uuid v4) + issued_at + expires_at (+365d) 자동 부여.
    - access_token은 settings에 저장. 응답에는 미포함.
    """
    if not body.label.strip():
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "VALIDATION_FAILED",
                    "stage": "validation",
                    "message": "label은 빈 문자열일 수 없습니다.",
                }
            },
        )
    if not body.access_token.strip():
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "VALIDATION_FAILED",
                    "stage": "validation",
                    "message": "access_token은 빈 문자열일 수 없습니다.",
                }
            },
        )

    svc = get_services()
    account = svc.settings_manager.patch_oauth_account_add(
        label=body.label, access_token=body.access_token
    )
    active_id = svc.settings_manager.settings.llm.claude.active_oauth_account_id
    return OAuthAccountMeta(
        account_id=account.account_id,
        label=account.label,
        issued_at=account.issued_at,
        expires_at=account.expires_at,
        active=(account.account_id == active_id),
    )


@router.delete("/oauth/accounts/{account_id}", status_code=204)
async def delete_oauth_account(account_id: str) -> None:
    """OAuth 계정 삭제.

    - 활성 계정이면 active_oauth_account_id를 None으로 해제 후 삭제.
    - auth_mode 자체는 보존 (사용자가 별도로 api_key 모드 복귀 결정).
    - 활성 계정이 OAuth 모드에서 삭제되면 다음 호출 시 RuntimeError가 발생할 수 있으므로
      ClaudeAdapter도 자동으로 api_key 모드로 복귀시킨다.
    """
    svc = get_services()
    settings = svc.settings_manager.settings
    was_active = settings.llm.claude.active_oauth_account_id == account_id
    was_oauth_mode = settings.llm.claude.auth_mode == "oauth"

    deleted = svc.settings_manager.patch_oauth_account_delete(account_id)
    if not deleted:
        raise HTTPException(
            status_code=404,
            detail={
                "error": {
                    "code": "OAUTH_ACCOUNT_NOT_FOUND",
                    "stage": "validation",
                    "message": f"등록되지 않은 OAuth 계정입니다: {account_id}",
                }
            },
        )

    # 활성 + OAuth 모드 상태에서 활성 계정을 지웠으면 어댑터·설정 모두 api_key로 복귀.
    if was_active and was_oauth_mode:
        svc.settings_manager.set_auth_mode("api_key")
        try:
            svc.llm_adapter._claude.set_auth(auth_mode="api_key")
        except Exception as e:  # noqa: BLE001
            logger.warning("DELETE oauth_accounts: set_auth(api_key) 실패 (무시): %s", e)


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
