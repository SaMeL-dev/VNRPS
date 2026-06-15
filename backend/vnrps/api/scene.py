"""Scene API — GET /scene/state + POST /scene/turn + Regen + Branch.

API_SPEC §5.1, §5.2, §5.13, §5.14, §5.17 / SPEC.md S-01, S-02, S-08, S-09, S-13.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from vnrps.api.deps import RequestContext, get_services, parse_headers
from vnrps.branch.manager import BranchManager
from vnrps.db.repositories.memory_repo import MemoryRepository
from vnrps.db.repositories.regen_repo import RegenRepository
from vnrps.db.repositories.sessions_repo import SessionsRepository
from vnrps.db.repositories.turns_repo import TurnsRepository
from vnrps.orchestrator import Orchestrator
from vnrps.regen.manager import RegenManager
from vnrps.schemas.sse import BranchFailedPayload, ErrorPayload, TurnPausedPayload
from vnrps.schemas.turn import (
    BranchRequest,
    RegenCandidateView,
    RegenerateRequest,
    RegenerateSelectRequest,
    RegenerateSelectResponse,
    RegenState,
    SceneState,
    SessionMeta,
    TurnHistoryItem,
    TurnRequest,
    TurnsHistoryResponse,
)
from vnrps.sse.emitter import SSEEmitter

router = APIRouter(prefix="/scene", tags=["scene"])


# ── 동시 요청 추적 (§5.1.5) ──
_active_sessions: set[str] = set()


# ────────────────────────────────────────────
# GET /scene/state  (§5.2 + S-01 step 4~7 + S-09)
# ────────────────────────────────────────────

@router.get("/state")
async def get_scene_state(
    ctx: RequestContext = Depends(parse_headers),
):
    """현재 활성 세션의 씬 상태 조회.

    S-01 step 4: session.db 부재 시 자동 생성 + 스키마 적용.
    S-09: regen_state 복원.
    """
    svc = get_services()

    # DB 세션 획득 (없으면 자동 생성 — S-01 step 4)
    factory = await svc.get_db_session_factory(ctx.story_id, ctx.user_id, ctx.session_id)

    async with factory() as db:
        turns_repo = TurnsRepository(db)
        regen_repo = RegenRepository(db)
        sessions_repo = SessionsRepository(db)

        # 세션 메타 조회/생성 (S-01 step 5)
        session_meta = await sessions_repo.get(ctx.session_id)
        if session_meta is None:
            session_meta = await sessions_repo.create(
                session_id=ctx.session_id,
                story_id=ctx.story_id,
                user_id=ctx.user_id,
                title=svc.settings_manager.settings.session.default_title,
            )
            await db.commit()

            # S-01 step 5: opening_scene → turn_id=0 INSERT
            opening = svc.story_loader.get_opening_scene(ctx.story_id)
            if opening:
                await turns_repo.add(
                    session_id=ctx.session_id,
                    user_input="",
                    assistant_response=opening,
                    assistant_response_raw=opening,
                    day=1,
                    time_of_day="오후",
                    active_provider="system",
                )
                await db.commit()

        # 마지막 턴 조회
        current_turn_id = await turns_repo.get_current_turn_id(ctx.session_id)
        last_turn = (
            await turns_repo.get(ctx.session_id, current_turn_id)
            if current_turn_id >= 0
            else None
        )

        # S-09: regen_state 복원
        regen_state = await _build_regen_state(regen_repo, current_turn_id)

        settings = svc.settings_manager.settings

        state = SceneState(
            session_id=ctx.session_id,
            story_id=ctx.story_id,
            user_id=ctx.user_id,
            current_turn_id=max(current_turn_id, 0),
            day=last_turn["day"] if last_turn else 1,
            time_of_day=last_turn["time_of_day"] if last_turn else "오후",
            last_text=last_turn["assistant_response"] if last_turn else "",
            last_image_url=f"/scene/image/{current_turn_id}" if last_turn else None,
            last_image_b64=None,
            active_provider=settings.llm.active_provider,
            voice_mode=settings.tts.voice_mode,
            image_enabled=settings.image.enabled,
            suggestions_enabled=settings.suggestions.enabled,
            is_turn_in_progress=ctx.session_id in _active_sessions,
            session_meta=SessionMeta(
                session_id=session_meta["session_id"],
                story_id=session_meta["story_id"],
                user_id=session_meta["user_id"],
                title=session_meta["title"],
                thumbnail_path=session_meta.get("thumbnail_path"),
                created_at=session_meta["created_at"],
                last_played_at=session_meta["last_played_at"],
                turn_count=session_meta.get("turn_count", 0) or 0,
                parent_session_id=session_meta.get("parent_session_id"),
                branched_from_turn_id=session_meta.get("branched_from_turn_id"),
            ),
            regen_state=regen_state,
        )

    return state


# ────────────────────────────────────────────
# GET /scene/turns  (QA 4라운드 — 전체 턴 히스토리 복원)
# ────────────────────────────────────────────

@router.get("/turns")
async def get_scene_turns(
    ctx: RequestContext = Depends(parse_headers),
) -> TurnsHistoryResponse:
    """현재 활성 세션의 전체 턴을 turn_id 오름차순으로 반환.

    세션 진입·분기 후 트랜스크립트 전체를 복원하는 용도. GET /scene/state는
    마지막 턴만 주므로 프론트가 0턴부터 모두 그릴 수 없었던 문제(QA 4-2/4-3) 대응.
    scene_cache에 {turn_id}.png가 실제 존재할 때만 image_url을 부여한다.
    image_url은 <img> 태그가 헤더를 못 보내므로 세션 식별자를 쿼리로 동봉한다.
    """
    svc = get_services()
    settings = svc.settings_manager.settings

    factory = await svc.get_db_session_factory(ctx.story_id, ctx.user_id, ctx.session_id)

    db_path = Path(
        settings.db.sqlite_path_template.format(
            story=ctx.story_id, user=ctx.user_id, session=ctx.session_id
        )
    )
    scene_cache_dir = db_path.parent / "scene_cache"

    async with factory() as db:
        turns_repo = TurnsRepository(db)
        rows = await turns_repo.get_all(ctx.session_id)

    items: list[TurnHistoryItem] = []
    for row in rows:
        turn_id = row["turn_id"]
        image_path = scene_cache_dir / f"{turn_id}.png"
        image_url = (
            f"/scene/image/{turn_id}"
            f"?story_id={ctx.story_id}&user_id={ctx.user_id}&session_id={ctx.session_id}"
            if image_path.is_file()
            else None
        )
        items.append(
            TurnHistoryItem(
                turn_id=turn_id,
                user_input=row["user_input"],
                assistant_response=row["assistant_response"],
                day=row["day"],
                time_of_day=row["time_of_day"],
                image_url=image_url,
                edited_by_user=bool(row.get("edited_by_user")),
            )
        )

    return TurnsHistoryResponse(
        session_id=ctx.session_id,
        story_id=ctx.story_id,
        total=len(items),
        turns=items,
    )


# ────────────────────────────────────────────
# POST /scene/turn  (§5.1 + S-02 step 3~17)
# ────────────────────────────────────────────

@router.post("/turn")
async def post_scene_turn(
    body: TurnRequest,
    ctx: RequestContext = Depends(parse_headers),
):
    """메인 턴 SSE 스트림.

    S-02 전체 흐름: 컨텍스트 조립 → LLM 호출 → TTS·이미지 병렬 → 메모리 갱신 → turn_complete.
    """
    svc = get_services()
    settings = svc.settings_manager.settings

    # §5.1.5 동시 요청 차단
    if ctx.session_id in _active_sessions:
        raise HTTPException(
            status_code=409,
            detail={
                "error": {
                    "code": "TURN_IN_PROGRESS",
                    "stage": "validation",
                    "message": "이전 턴이 아직 진행 중입니다.",
                }
            },
        )

    # 오버라이드 적용
    overrides = body.overrides
    voice_mode = (
        overrides.voice_mode if overrides and overrides.voice_mode else settings.tts.voice_mode
    )
    image_enabled = (
        overrides.image_enabled if overrides and overrides.image_enabled is not None else settings.image.enabled
    )
    suggestions_enabled = (
        overrides.suggestions_enabled
        if overrides and overrides.suggestions_enabled is not None
        else settings.suggestions.enabled
    )
    active_provider = (
        overrides.active_provider if overrides and overrides.active_provider else settings.llm.active_provider
    )

    # DB 세션 획득
    factory = await svc.get_db_session_factory(ctx.story_id, ctx.user_id, ctx.session_id)

    # SSE emitter 생성
    emitter = SSEEmitter()

    async def _run_turn():
        _active_sessions.add(ctx.session_id)
        try:
            async with factory() as db:
                turns_repo = TurnsRepository(db)
                regen_repo = RegenRepository(db)
                sessions_repo = SessionsRepository(db)
                memory_repo = MemoryRepository(db)

                memory_manager = svc.get_memory_manager(
                    story_id=ctx.story_id,
                    user_id=ctx.user_id,
                    session_id=ctx.session_id,
                    memory_repo=memory_repo,
                    turns_repo=turns_repo,
                )

                orchestrator = Orchestrator(
                    turns_repo=turns_repo,
                    regen_repo=regen_repo,
                    sessions_repo=sessions_repo,
                    memory_manager=memory_manager,
                    llm_adapter=svc.llm_adapter,
                    tts_dispatcher=svc.tts_dispatcher,
                    image_adapter=svc.image_adapter,
                    story_loader=svc.story_loader,
                    settings=settings,
                    memory_repo=memory_repo,  # v0.2.15 게이지 시스템용
                )

                await orchestrator.process_turn(
                    emitter=emitter,
                    session_id=ctx.session_id,
                    story_id=ctx.story_id,
                    user_id=ctx.user_id,
                    user_input=body.user_input,
                    voice_mode=voice_mode,
                    image_enabled=image_enabled,
                    suggestions_enabled=suggestions_enabled,
                    active_provider=active_provider,
                    debug_enabled=settings.debug.enabled,
                )

                await db.commit()
        except Exception:
            await emitter.emit_error(
                ErrorPayload(
                    stage="internal",
                    code="INTERNAL_ERROR",
                    message="턴 처리 중 내부 오류가 발생했습니다.",
                    fatal=True,
                )
            )
            await emitter.emit_turn_paused(
                TurnPausedPayload(
                    turn_id=-1,
                    reason="internal_error",
                    options=["retry"],
                    paused_at=datetime.now(timezone.utc),
                )
            )
        finally:
            _active_sessions.discard(ctx.session_id)

    asyncio.create_task(_run_turn())

    return emitter.streaming_response()


# ────────────────────────────────────────────
# POST /scene/turn/regenerate  (§5.13 + S-08)
# ────────────────────────────────────────────

@router.post("/turn/regenerate")
async def post_scene_turn_regenerate(
    body: RegenerateRequest,
    ctx: RequestContext = Depends(parse_headers),
):
    """마지막 턴 LLM 응답 재생성 — SSE 스트림.

    §5.13.4 에러 케이스:
    - 마지막 턴이 없음: 400 NOT_LAST_TURN
    - 진행 중인 턴: 409 TURN_IN_PROGRESS
    """
    svc = get_services()
    settings = svc.settings_manager.settings

    # §5.1.5 동시 요청 차단
    if ctx.session_id in _active_sessions:
        raise HTTPException(
            status_code=409,
            detail={
                "error": {
                    "code": "TURN_IN_PROGRESS",
                    "stage": "validation",
                    "message": "이전 턴이 아직 진행 중입니다.",
                    "details": {"operation": "regenerate"},
                }
            },
        )

    # 오버라이드 적용
    overrides = body.overrides
    voice_mode = (
        overrides.voice_mode if overrides and overrides.voice_mode else settings.tts.voice_mode
    )
    image_enabled = (
        overrides.image_enabled if overrides and overrides.image_enabled is not None
        else settings.image.enabled
    )
    suggestions_enabled = (
        overrides.suggestions_enabled
        if overrides and overrides.suggestions_enabled is not None
        else settings.suggestions.enabled
    )
    active_provider = (
        overrides.active_provider if overrides and overrides.active_provider
        else settings.llm.active_provider
    )

    factory = await svc.get_db_session_factory(ctx.story_id, ctx.user_id, ctx.session_id)
    emitter = SSEEmitter()

    async def _run_regen():
        _active_sessions.add(ctx.session_id)
        try:
            async with factory() as db:
                turns_repo = TurnsRepository(db)
                regen_repo = RegenRepository(db)
                memory_repo = MemoryRepository(db)

                # 마지막 턴 존재 여부 검증
                current_turn_id = await turns_repo.get_current_turn_id(ctx.session_id)
                if current_turn_id < 0:
                    await emitter.emit_error(
                        ErrorPayload(
                            stage="validation",
                            code="NOT_LAST_TURN",
                            message="재생성할 턴이 없습니다.",
                            fatal=True,
                        )
                    )
                    await emitter.emit_turn_paused(
                        TurnPausedPayload(
                            turn_id=-1,
                            reason="no_turn_to_regenerate",
                            options=["start_new_turn"],
                            paused_at=datetime.now(timezone.utc),
                        )
                    )
                    return

                memory_manager = svc.get_memory_manager(
                    story_id=ctx.story_id,
                    user_id=ctx.user_id,
                    session_id=ctx.session_id,
                    memory_repo=memory_repo,
                    turns_repo=turns_repo,
                )

                # working_context 기반 memory_ctx 조립
                working_window = settings.memory.working_context_window
                working_context = await turns_repo.get_working_context(
                    ctx.session_id, working_window
                )
                # 마지막 user_input 조회 (memory_ctx 조립에 사용)
                last_turn = await turns_repo.get(ctx.session_id, current_turn_id)
                last_user_input = last_turn["user_input"] if last_turn else ""

                memory_ctx = await memory_manager.build_memory_context(
                    session_id=ctx.session_id,
                    user_input=last_user_input,
                    working_context=working_context,
                )

                # v0.2.15: 게이지 상태 + stages.yaml 조회 (read-only).
                # Regen은 휘발성 후보이므로 게이지 시드/갱신 없음. 메인 턴에서 이미 시드됨.
                # gauge_state가 None이면 메인 턴이 아직 안 돌았거나 게이지 비활성 스토리.
                stages_def = svc.story_loader.load_stages(ctx.story_id)
                gauge_state = None
                if stages_def and ctx.story_id == "lana_default":
                    gauge_state = await memory_repo.get_gauge_state(
                        ctx.session_id, "lana"
                    )

                regen_manager = RegenManager(
                    turns_repo=turns_repo,
                    regen_repo=regen_repo,
                    llm_adapter=svc.llm_adapter,
                    tts_dispatcher=svc.tts_dispatcher,
                    image_adapter=svc.image_adapter,
                    story_loader=svc.story_loader,
                    settings=settings,
                )

                await regen_manager.process_regenerate(
                    emitter=emitter,
                    session_id=ctx.session_id,
                    story_id=ctx.story_id,
                    user_id=ctx.user_id,
                    voice_mode=voice_mode,
                    image_enabled=image_enabled,
                    suggestions_enabled=suggestions_enabled,
                    active_provider=active_provider,
                    debug_enabled=settings.debug.enabled,
                    memory_ctx=memory_ctx,
                    gauge_state=gauge_state,
                    stages_def=stages_def,
                )

                await db.commit()

        except Exception:
            await emitter.emit_error(
                ErrorPayload(
                    stage="internal",
                    code="INTERNAL_ERROR",
                    message="재생성 처리 중 내부 오류가 발생했습니다.",
                    fatal=True,
                )
            )
            await emitter.emit_turn_paused(
                TurnPausedPayload(
                    turn_id=-1,
                    reason="internal_error",
                    options=["retry"],
                    paused_at=datetime.now(timezone.utc),
                )
            )
        finally:
            _active_sessions.discard(ctx.session_id)

    asyncio.create_task(_run_regen())
    return emitter.streaming_response()


# ────────────────────────────────────────────
# POST /scene/turn/regenerate/select  (§5.14)
# ────────────────────────────────────────────

@router.post("/turn/regenerate/select")
async def post_scene_turn_regenerate_select(
    body: RegenerateSelectRequest,
    ctx: RequestContext = Depends(parse_headers),
) -> RegenerateSelectResponse:
    """Regen 후보 선택 — 정착은 다음 턴 진입 시 cleanup에서 처리.

    §5.14.4: selected=true 마킹만. turns 테이블 갱신은 미발생.
    """
    svc = get_services()
    factory = await svc.get_db_session_factory(ctx.story_id, ctx.user_id, ctx.session_id)

    async with factory() as db:
        regen_repo = RegenRepository(db)
        turns_repo = TurnsRepository(db)

        # 마지막 턴 검증
        current_turn_id = await turns_repo.get_current_turn_id(ctx.session_id)
        if body.turn_id != current_turn_id:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": {
                        "code": "NOT_LAST_TURN",
                        "stage": "validation",
                        "message": "마지막 턴만 후보 선택이 가능합니다.",
                    }
                },
            )

        # 후보 존재 여부 확인
        candidates = await regen_repo.get_candidates(body.turn_id)
        if not candidates:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": {
                        "code": "NO_CANDIDATES",
                        "stage": "validation",
                        "message": "재생성 후보 풀이 비어 있습니다.",
                    }
                },
            )

        # candidate_id 유효성 확인
        candidate_map = {c["candidate_id"]: c for c in candidates}
        if body.candidate_id not in candidate_map:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": {
                        "code": "CANDIDATE_NOT_FOUND",
                        "stage": "validation",
                        "message": f"candidate_id={body.candidate_id}를 찾을 수 없습니다.",
                    }
                },
            )

        # selected 마킹
        try:
            await regen_repo.select(body.turn_id, body.candidate_id)
        except ValueError as e:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": {
                        "code": "CANDIDATE_NOT_FOUND",
                        "stage": "validation",
                        "message": str(e),
                    }
                },
            )

        await db.commit()

        selected = candidate_map[body.candidate_id]

    return RegenerateSelectResponse(
        turn_id=body.turn_id,
        selected_candidate_id=body.candidate_id,
        text=selected["text"],
        switched_at=datetime.now(timezone.utc),
    )


# ────────────────────────────────────────────
# POST /scene/branch  (§5.17 + S-13)
# ────────────────────────────────────────────

@router.post("/branch")
async def post_scene_branch(
    body: BranchRequest,
    ctx: RequestContext = Depends(parse_headers),
):
    """분기 세션 생성 — SSE 스트림.

    §5.17.7 에러 케이스:
    - from_turn_id 미존재: 404 TURN_NOT_FOUND (branch_failed SSE)
    - 디스크 공간 부족 등: branch_failed SSE + cleanup
    """
    svc = get_services()
    settings = svc.settings_manager.settings

    # §5.1.5 동시 요청 차단
    if ctx.session_id in _active_sessions:
        raise HTTPException(
            status_code=409,
            detail={
                "error": {
                    "code": "TURN_IN_PROGRESS",
                    "stage": "validation",
                    "message": "이전 작업이 아직 진행 중입니다.",
                    "details": {"operation": "branch"},
                }
            },
        )

    factory = await svc.get_db_session_factory(ctx.story_id, ctx.user_id, ctx.session_id)
    emitter = SSEEmitter()

    async def _run_branch():
        _active_sessions.add(ctx.session_id)
        try:
            async with factory() as db:
                turns_repo = TurnsRepository(db)
                memory_repo = MemoryRepository(db)
                sessions_repo = SessionsRepository(db)

                stories_base = Path("stories")
                db_template = settings.db.sqlite_path_template

                branch_manager = BranchManager(
                    parent_turns_repo=turns_repo,
                    parent_memory_repo=memory_repo,
                    parent_sessions_repo=sessions_repo,
                    stories_base_dir=stories_base,
                    db_path_template=db_template,
                )

                await branch_manager.process_branch(
                    emitter=emitter,
                    story_id=ctx.story_id,
                    user_id=ctx.user_id,
                    parent_session_id=ctx.session_id,
                    from_turn_id=body.from_turn_id,
                    new_session_title=body.new_session_title,
                )

                await db.commit()

        except Exception:
            await emitter.emit_error(
                ErrorPayload(
                    stage="branch",
                    code="INTERNAL_ERROR",
                    message="분기 생성 중 내부 오류가 발생했습니다.",
                    fatal=True,
                )
            )
            await emitter.emit_branch_failed(
                BranchFailedPayload(
                    new_session_id="",
                    failed_stage="internal",
                    code="INTERNAL_ERROR",
                    message="분기 생성 중 예상치 못한 오류가 발생했습니다.",
                    rolled_back=False,
                    failed_at=datetime.now(timezone.utc),
                )
            )
        finally:
            _active_sessions.discard(ctx.session_id)

    asyncio.create_task(_run_branch())
    return emitter.streaming_response()


# ────────────────────────────────────────────
# GET /scene/image/{turn_id}  (§5.11)
# ────────────────────────────────────────────

@router.get("/image/{turn_id}")
async def get_scene_image(
    turn_id: int,
    regen: int | None = None,
    story_id: str | None = None,
    user_id: str | None = None,
    session_id: str | None = None,
    ctx: RequestContext = Depends(parse_headers),
):
    """씬 이미지 파일 응답 — API_SPEC §5.11.

    경로 패턴은 backend/vnrps/api/turn.py:_resolve_scene_cache 및
    backend/vnrps/orchestrator.py:_generate_and_emit_image의 저장 경로와 동일:
        stories/{story_id}/users/{user_id}/sessions/{session_id}/scene_cache/{turn_id}.png

    regen 쿼리가 있으면 `{turn_id}_regen_{regen}.png`로 조회.
    파일 없으면 404 (§5.11.3).

    QA 4라운드: <img src="/scene/image/N">는 X-Session-Id 헤더를 못 보내 헤더 폴백
    (session="default")으로 엉뚱한 폴더를 조회해 404가 났다. 쿼리 파라미터로 세션
    식별자를 받아 **쿼리가 있으면 우선 적용**, 없으면 기존 헤더 ctx로 폴백한다.
    """
    svc = get_services()
    settings = svc.settings_manager.settings

    resolved_story = story_id or ctx.story_id
    resolved_user = user_id or ctx.user_id
    resolved_session = session_id or ctx.session_id

    db_path = Path(
        settings.db.sqlite_path_template.format(
            story=resolved_story, user=resolved_user, session=resolved_session
        )
    )
    scene_cache_dir = db_path.parent / "scene_cache"

    if regen is not None:
        filename = f"{turn_id}_regen_{regen}.png"
    else:
        filename = f"{turn_id}.png"

    image_path = scene_cache_dir / filename
    if not image_path.exists() or not image_path.is_file():
        raise HTTPException(
            status_code=404,
            detail={
                "error": {
                    "code": "IMAGE_NOT_FOUND",
                    "stage": "validation",
                    "message": f"이미지 파일을 찾을 수 없습니다: {filename}",
                }
            },
        )

    return FileResponse(str(image_path), media_type="image/png")


# ── 내부 헬퍼 ──

async def _build_regen_state(regen_repo: RegenRepository, turn_id: int) -> RegenState:
    """S-09: regen_candidates에서 후보 풀 복원."""
    if turn_id < 0:
        return RegenState(has_candidates=False)

    candidates = await regen_repo.get_candidates(turn_id)
    if not candidates:
        return RegenState(has_candidates=False)

    selected_id = None
    views = []
    for c in candidates:
        if c["selected"]:
            selected_id = c["candidate_id"]
        views.append(
            RegenCandidateView(
                candidate_id=c["candidate_id"],
                text=c["text"],
                image_url=f"/scene/image/{turn_id}?regen={c['candidate_id']}" if c.get("image_path") else None,
                suggestions=c.get("suggestions"),
                created_at=c["created_at"],
            )
        )

    return RegenState(
        has_candidates=True,
        candidate_count=len(views),
        selected_candidate_id=selected_id,
        candidates=views,
    )
