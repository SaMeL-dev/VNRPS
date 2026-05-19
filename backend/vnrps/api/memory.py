"""Memory API — POST /memory/list, GET /memory/detail/{entry_id},
POST /memory/edit, POST /memory/add, POST /memory/delete.

API_SPEC §5.3~5.7 구현.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from vnrps.api.deps import RequestContext, get_services, parse_headers
from vnrps.db.repositories.memory_repo import MemoryRepository
from vnrps.db.repositories.turns_repo import TurnsRepository
from vnrps.schemas.memory import (
    MemoryAddRequest,
    MemoryDeleteRequest,
    MemoryEditRequest,
    MemoryListRequest,
    MemoryListResponse,
)

router = APIRouter(prefix="/memory", tags=["memory"])


# ────────────────────────────────────────────
# POST /memory/list  (§5.3)
# ────────────────────────────────────────────

@router.post("/list", response_model=MemoryListResponse)
async def memory_list(
    body: MemoryListRequest,
    ctx: RequestContext = Depends(parse_headers),
):
    """지정 계층의 메모리 목록 조회 (커서 기반 페이지네이션).

    working 계층 → turns_repo.get_working_context 슬라이스 반환.
    나머지 계층 → memory_repo.list_entries.
    """
    svc = get_services()
    factory = await svc.get_db_session_factory(ctx.story_id, ctx.user_id, ctx.session_id)

    async with factory() as db:
        if body.tier == "working":
            # Working Context는 turns 슬라이스 뷰 — 별도 테이블 영속 X
            turns_repo = TurnsRepository(db)
            settings = svc.settings_manager.settings
            limit = min(body.limit, settings.memory.working_context_window)
            items = await turns_repo.get_working_context(ctx.session_id, limit)
            # fields 필터 적용 (요청 시)
            if body.fields:
                items = [
                    {k: v for k, v in item.items() if k in body.fields}
                    for item in items
                ]
            return MemoryListResponse(
                tier="working",
                total=len(items),
                items=items,
                next_cursor=None,
                has_more=False,
            )

        memory_repo = MemoryRepository(db)
        result = await memory_repo.list_entries(
            session_id=ctx.session_id,
            tier=body.tier,
            sort=body.sort,
            cursor=body.cursor,
            limit=body.limit,
        )

        # fields 필터 적용 (요청 시)
        if body.fields:
            result["items"] = [
                {k: v for k, v in item.items() if k in body.fields}
                for item in result["items"]
            ]

    return MemoryListResponse(**result)


# ────────────────────────────────────────────
# GET /memory/detail/{entry_id}  (§5.4)
# ────────────────────────────────────────────

@router.get("/detail/{entry_id}")
async def memory_detail(
    entry_id: str,
    tier: str,
    ctx: RequestContext = Depends(parse_headers),
):
    """특정 메모리 엔트리의 전체 본문 조회.

    Query param: tier (필수)
    working 계층 → turns_repo.get() 반환.
    """
    svc = get_services()
    factory = await svc.get_db_session_factory(ctx.story_id, ctx.user_id, ctx.session_id)

    async with factory() as db:
        if tier == "working":
            try:
                turn_id = int(entry_id)
            except ValueError:
                raise HTTPException(
                    status_code=400,
                    detail={
                        "error": {
                            "code": "INVALID_ENTRY_ID",
                            "stage": "memory_lookup",
                            "message": f"working 계층 entry_id는 정수형 turn_id여야 합니다: {entry_id}",
                        }
                    },
                )
            turns_repo = TurnsRepository(db)
            row = await turns_repo.get(ctx.session_id, turn_id)
            if row is None:
                raise HTTPException(
                    status_code=404,
                    detail={
                        "error": {
                            "code": "MEMORY_NOT_FOUND",
                            "stage": "memory_lookup",
                            "message": f"Turn {turn_id} not found in session {ctx.session_id}.",
                            "details": {"entry_id": entry_id, "tier": tier},
                        }
                    },
                )
            return row

        # 나머지 계층
        allowed_tiers = ("short_term", "long_term", "relations", "goals")
        if tier not in allowed_tiers:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": {
                        "code": "INVALID_TIER",
                        "stage": "memory_lookup",
                        "message": f"유효하지 않은 tier: {tier}",
                    }
                },
            )

        memory_repo = MemoryRepository(db)
        row = await memory_repo.get_detail(
            session_id=ctx.session_id,
            tier=tier,
            entry_id=entry_id,
        )

    if row is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": {
                    "code": "MEMORY_NOT_FOUND",
                    "stage": "memory_lookup",
                    "message": f"Entry id '{entry_id}' not found.",
                    "details": {"entry_id": entry_id, "tier": tier},
                }
            },
        )

    return row


# ────────────────────────────────────────────
# POST /memory/edit  (§5.5)
# ────────────────────────────────────────────

@router.post("/edit")
async def memory_edit(
    body: MemoryEditRequest,
    ctx: RequestContext = Depends(parse_headers),
):
    """메모리 엔트리 필드 수정.

    working 계층은 수정 불가 (§5.5.2).
    long_term 수정 시 summary/title 변경이 있으면 ChromaDB embedding 재생성.
    """
    if body.tier == "working":
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "EDIT_NOT_ALLOWED",
                    "stage": "memory_edit",
                    "message": "working 계층은 수정할 수 없습니다. turns 원문은 시스템 자동 관리입니다.",
                }
            },
        )

    svc = get_services()
    factory = await svc.get_db_session_factory(ctx.story_id, ctx.user_id, ctx.session_id)

    async with factory() as db:
        memory_repo = MemoryRepository(db)
        try:
            result = await memory_repo.edit(
                session_id=ctx.session_id,
                tier=body.tier,
                entry_id=body.entry_id,
                patch=body.patch,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": {
                        "code": "MEMORY_NOT_FOUND",
                        "stage": "memory_edit",
                        "message": str(exc),
                    }
                },
            )

        # ChromaDB 동기화 (long_term + summary/title 변경 시, DB 세션 내에서)
        mm = svc.get_memory_manager(
            story_id=ctx.story_id,
            user_id=ctx.user_id,
            session_id=ctx.session_id,
            memory_repo=memory_repo,
        )
        await mm.on_memory_edit(
            session_id=ctx.session_id,
            tier=body.tier,
            entry_id=body.entry_id,
            patch=body.patch,
        )

        await db.commit()

    return result


# ────────────────────────────────────────────
# POST /memory/add  (§5.6)
# ────────────────────────────────────────────

@router.post("/add", status_code=201)
async def memory_add(
    body: MemoryAddRequest,
    ctx: RequestContext = Depends(parse_headers),
):
    """메모리 엔트리 수동 추가.

    anchor 지정 시 기준 엔트리의 updated_at ±1초로 삽입 위치 결정.
    long_term 추가 시 ChromaDB에도 embedding 저장.
    """
    if body.tier == "working":
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "ADD_NOT_ALLOWED",
                    "stage": "memory_add",
                    "message": "working 계층에는 수동 추가할 수 없습니다.",
                }
            },
        )

    svc = get_services()
    factory = await svc.get_db_session_factory(ctx.story_id, ctx.user_id, ctx.session_id)

    anchor_relative_to: str | None = None
    anchor_position: str | None = None
    if body.anchor:
        anchor_relative_to = body.anchor.get("relative_to")
        anchor_position = body.anchor.get("position")

    async with factory() as db:
        memory_repo = MemoryRepository(db)
        result = await memory_repo.add(
            session_id=ctx.session_id,
            tier=body.tier,
            entry=body.entry,
            anchor_relative_to=anchor_relative_to,
            anchor_position=anchor_position,
        )

        # ChromaDB 동기화 (long_term 추가 시, DB 세션 내에서)
        new_entry_id = result["entry_id"]
        mm = svc.get_memory_manager(
            story_id=ctx.story_id,
            user_id=ctx.user_id,
            session_id=ctx.session_id,
            memory_repo=memory_repo,
        )
        await mm.on_memory_add(
            session_id=ctx.session_id,
            tier=body.tier,
            entry_id=new_entry_id,
            entry=body.entry,
        )

        await db.commit()

    return result


# ────────────────────────────────────────────
# POST /memory/delete  (§5.7)
# ────────────────────────────────────────────

@router.post("/delete")
async def memory_delete(
    body: MemoryDeleteRequest,
    ctx: RequestContext = Depends(parse_headers),
):
    """메모리 엔트리 삭제 (단일·다중 모두 처리).

    부분 실패 시 deleted/not_found로 분리 반환, HTTP 200 유지.
    long_term 삭제 시 ChromaDB embedding도 같이 삭제.
    """
    if body.tier == "working":
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "DELETE_NOT_ALLOWED",
                    "stage": "memory_delete",
                    "message": "working 계층은 삭제할 수 없습니다.",
                }
            },
        )

    svc = get_services()
    factory = await svc.get_db_session_factory(ctx.story_id, ctx.user_id, ctx.session_id)

    async with factory() as db:
        memory_repo = MemoryRepository(db)
        result = await memory_repo.delete_entries(
            session_id=ctx.session_id,
            tier=body.tier,
            entry_ids=body.entry_ids,
        )

        # ChromaDB 동기화 (long_term 삭제 시, DB 세션 내에서)
        deleted_ids = result.get("deleted", [])
        if deleted_ids:
            mm = svc.get_memory_manager(
                story_id=ctx.story_id,
                user_id=ctx.user_id,
                session_id=ctx.session_id,
                memory_repo=memory_repo,
            )
            await mm.on_memory_delete(
                session_id=ctx.session_id,
                tier=body.tier,
                entry_ids=deleted_ids,
            )

        await db.commit()

    return result
