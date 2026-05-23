"""Settings API — GET /settings + PATCH /settings.

API_SPEC §5.10 / §5.10.1 / §5.10.2 / §5.10.3 / §5.10.4.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import ValidationError

from vnrps.api.deps import get_services
from vnrps.settings.manager import ProtectedFieldError

logger = logging.getLogger(__name__)

router = APIRouter(tags=["settings"])


@router.get("/settings")
async def get_settings() -> dict[str, Any]:
    """초기 hydration용 설정 조회 — API_SPEC §5.10.1.

    config.yaml + 런타임 머지 결과를 반환. 민감 필드(api_key)는 마스킹.
    """
    svc = get_services()
    return svc.settings_manager.export_masked()


@router.patch("/settings")
async def patch_settings(body: dict[str, Any]) -> dict[str, Any]:
    """설정 부분 갱신 — API_SPEC §5.10.2 / §5.10.3.

    중첩 키는 점 표기 또는 객체 머지 둘 다 허용.
    응답은 갱신된 전체 객체 + updated_fields + updated_at.
    config.yaml은 매 호출 시 영구 갱신 (save_to_file).
    """
    svc = get_services()
    try:
        updated_settings, updated_fields = svc.settings_manager.patch(body)
    except ProtectedFieldError as e:
        # §5.10.4 보호 필드
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "PROTECTED_FIELD",
                    "stage": "validation",
                    "message": f"보호 필드는 변경할 수 없습니다: {e.field}",
                    "details": {"field": e.field},
                }
            },
        )
    except ValidationError as e:
        # 타입 불일치 / 값 검증 실패
        raise HTTPException(
            status_code=422,
            detail={
                "error": {
                    "code": "INVALID_SETTINGS",
                    "stage": "validation",
                    "message": "설정 값이 스키마와 일치하지 않습니다.",
                    "details": {"errors": e.errors()},
                }
            },
        )

    return {
        "settings": updated_settings,
        "updated_fields": updated_fields,
        "updated_at": svc.settings_manager.updated_at_now().isoformat(),
    }
