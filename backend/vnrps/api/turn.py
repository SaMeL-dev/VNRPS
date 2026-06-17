"""Turn API — POST /turn/edit + POST /turn/delete.

API_SPEC §5.15, §5.16 / SPEC.md S-10, S-11, S-12.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException

from vnrps.api.deps import RequestContext, get_services, parse_headers
from vnrps.db.repositories.memory_repo import MemoryRepository
from vnrps.db.repositories.regen_repo import RegenRepository
from vnrps.db.repositories.turns_repo import TurnsRepository
from vnrps.schemas.turn import (
    TurnDeleteRequest,
    TurnDeleteResponse,
    TurnEditRequest,
    TurnEditResponse,
)
from vnrps.turn.editor import TurnEditor

router = APIRouter(prefix="/turn", tags=["turn"])


# ────────────────────────────────────────────
# POST /turn/edit  (§5.15 + S-10)
# ────────────────────────────────────────────

@router.post("/edit")
async def post_turn_edit(
    body: TurnEditRequest,
    ctx: RequestContext = Depends(parse_headers),
) -> TurnEditResponse:
    """특정 턴 내용 수정.

    §5.15.2 검증:
    - assistant_response에 메타 태그 포함 시 400 META_TAG_NOT_ALLOWED
    - 마지막 턴이고 regen 후보 풀이 있으면 409 REGEN_IN_PROGRESS
    - turn_id 미존재 시 404 TURN_NOT_FOUND
    """
    svc = get_services()
    settings = svc.settings_manager.settings
    factory = await svc.get_db_session_factory(ctx.story_id, ctx.user_id, ctx.session_id)

    async with factory() as db:
        turns_repo = TurnsRepository(db)
        regen_repo = RegenRepository(db)
        memory_repo = MemoryRepository(db)

        # scene_cache 경로 (이미지 삭제용 — turn/edit에서는 이미지 삭제 없음, 전달은 함)
        scene_cache_dir = _resolve_scene_cache(
            settings, ctx.story_id, ctx.user_id, ctx.session_id
        )

        # 백그라운드 재요약이 요청 범위 db 세션을 재사용하지 않도록
        # 독립 세션 팩토리(=async_sessionmaker)를 주입한다 (TC-S10-03).
        memory_manager = svc.get_memory_manager(
            story_id=ctx.story_id,
            user_id=ctx.user_id,
            session_id=ctx.session_id,
            memory_repo=memory_repo,
            turns_repo=turns_repo,
            session_factory=factory,
        )

        editor = TurnEditor(
            turns_repo=turns_repo,
            regen_repo=regen_repo,
            memory_repo=memory_repo,
            scene_cache_dir=scene_cache_dir,
            memory_manager=memory_manager,
        )

        # patch dict 변환 (None 필드 제외는 editor 내부에서 처리)
        patch = body.patch.model_dump(exclude_none=True)

        try:
            result = await editor.edit_turn(
                session_id=ctx.session_id,
                turn_id=body.turn_id,
                patch=patch,
            )
        except ValueError as e:
            code = str(e)
            if code == "META_TAG_NOT_ALLOWED":
                raise HTTPException(
                    status_code=400,
                    detail={
                        "error": {
                            "code": "META_TAG_NOT_ALLOWED",
                            "stage": "validation",
                            "message": "assistant_response에 메타 태그가 포함되어 있습니다. 정제본만 허용됩니다.",
                        }
                    },
                )
            elif code == "REGEN_IN_PROGRESS":
                raise HTTPException(
                    status_code=409,
                    detail={
                        "error": {
                            "code": "REGEN_IN_PROGRESS",
                            "stage": "validation",
                            "message": "재생성 후보 풀이 있는 상태에서는 마지막 턴 수정이 불가합니다.",
                        }
                    },
                )
            elif code == "TURN_NOT_FOUND":
                raise HTTPException(
                    status_code=404,
                    detail={
                        "error": {
                            "code": "TURN_NOT_FOUND",
                            "stage": "validation",
                            "message": f"turn_id={body.turn_id}를 찾을 수 없습니다.",
                        }
                    },
                )
            elif code == "EMPTY_PATCH":
                raise HTTPException(
                    status_code=400,
                    detail={
                        "error": {
                            "code": "EMPTY_PATCH",
                            "stage": "validation",
                            "message": "수정할 필드가 없습니다.",
                        }
                    },
                )
            else:
                raise HTTPException(
                    status_code=400,
                    detail={"error": {"code": code, "stage": "validation", "message": code}},
                )

        await db.commit()

    return TurnEditResponse(**result)


# ────────────────────────────────────────────
# POST /turn/delete  (§5.16 + S-11, S-12)
# ────────────────────────────────────────────

@router.post("/delete")
async def post_turn_delete(
    body: TurnDeleteRequest,
    ctx: RequestContext = Depends(parse_headers),
) -> TurnDeleteResponse:
    """턴 삭제 (단일 또는 cascade).

    §5.16.5: turn_id=1 cascade는 세션 초기화와 동등. 그대로 처리.
    에러 케이스:
    - turn_id 미존재 시 404 TURN_NOT_FOUND
    """
    svc = get_services()
    settings = svc.settings_manager.settings
    factory = await svc.get_db_session_factory(ctx.story_id, ctx.user_id, ctx.session_id)

    async with factory() as db:
        turns_repo = TurnsRepository(db)
        regen_repo = RegenRepository(db)
        memory_repo = MemoryRepository(db)

        scene_cache_dir = _resolve_scene_cache(
            settings, ctx.story_id, ctx.user_id, ctx.session_id
        )

        # 백그라운드 재요약이 요청 범위 db 세션을 재사용하지 않도록
        # 독립 세션 팩토리(=async_sessionmaker)를 주입한다 (TC-S10-03).
        memory_manager = svc.get_memory_manager(
            story_id=ctx.story_id,
            user_id=ctx.user_id,
            session_id=ctx.session_id,
            memory_repo=memory_repo,
            turns_repo=turns_repo,
            session_factory=factory,
        )

        editor = TurnEditor(
            turns_repo=turns_repo,
            regen_repo=regen_repo,
            memory_repo=memory_repo,
            scene_cache_dir=scene_cache_dir,
            memory_manager=memory_manager,
        )

        try:
            result = await editor.delete_turn(
                session_id=ctx.session_id,
                turn_id=body.turn_id,
                mode=body.mode,
            )
        except ValueError as e:
            code = str(e)
            if code == "TURN_NOT_FOUND":
                raise HTTPException(
                    status_code=404,
                    detail={
                        "error": {
                            "code": "TURN_NOT_FOUND",
                            "stage": "validation",
                            "message": f"turn_id={body.turn_id}를 찾을 수 없습니다.",
                        }
                    },
                )
            else:
                raise HTTPException(
                    status_code=400,
                    detail={"error": {"code": code, "stage": "validation", "message": code}},
                )

        await db.commit()

    return TurnDeleteResponse(**result)


# ── 내부 헬퍼 ──

def _resolve_scene_cache(settings, story_id: str, user_id: str, session_id: str) -> Path:
    """scene_cache 디렉토리 경로 반환.

    CLAUDE.md §11.6:
      stories/{story_id}/users/{user_id}/sessions/{session_id}/scene_cache/
    """
    db_path = Path(
        settings.db.sqlite_path_template.format(
            story=story_id, user=user_id, session=session_id
        )
    )
    # session.db 파일의 상위 디렉토리 = sessions/{session_id}/
    session_dir = db_path.parent
    return session_dir / "scene_cache"
