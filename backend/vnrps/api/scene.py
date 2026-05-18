"""Scene API — GET /scene/state + POST /scene/turn.

API_SPEC §5.1, §5.2 / SPEC.md S-01 step 4~7, S-02 step 3~17, S-09.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException

from vnrps.api.deps import RequestContext, get_services, parse_headers
from vnrps.db.repositories.memory_repo import MemoryRepository
from vnrps.db.repositories.regen_repo import RegenRepository
from vnrps.db.repositories.sessions_repo import SessionsRepository
from vnrps.db.repositories.turns_repo import TurnsRepository
from vnrps.orchestrator import Orchestrator
from vnrps.schemas.sse import ErrorPayload, TurnPausedPayload
from vnrps.schemas.turn import (
    RegenCandidateView,
    RegenState,
    SceneState,
    SessionMeta,
    TurnRequest,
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
