"""Session API — GET/POST/PATCH/DELETE /sessions.

API_SPEC §5.18 (GET 목록), §5.19 (POST 생성), §5.20 (PATCH 메타), §5.21 (DELETE).
SPEC.md S-17 ~ S-20 정합.

부수 동작 (§5.21.4):
1. 활성 세션 (= 현재 턴 진행 중) 삭제 시도 → 409 ACTIVE_SESSION_DELETE
2. 세션 폴더 전체 삭제 (session.db, chroma_db/, scene_cache/)
3. sessions 테이블 row DELETE — 세션별 DB에 있어서 폴더 삭제로 자동 정리
4. parent/child 처리: 분기로 파생된 자식 세션의 parent_session_id는 그대로 유지 (분기 메타 보존, SPEC S-20 정합)

11-A 후속 (사용자 Q3 옵션 B):
세션 메타는 세션별 DB에 영속화하지만, `stories/{story}/users/{user}/sessions_index.json`
에 메타 인덱스를 미러링하여 GET /sessions가 폴더 스캔·N×DB 조회 없이 응답하도록 함.
인덱스 동기화 실패는 best-effort로 로깅만 하고 메인 응답은 성공 처리한다.
인덱스 부재·손상 시 자동 rebuild + save (회복 fallback).
"""

from __future__ import annotations

import asyncio
import gc
import logging
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Body, Header, HTTPException, Query

from vnrps.api.deps import get_services
from vnrps.api.scene import _active_sessions
from vnrps.db.repositories.sessions_repo import SessionsRepository
from vnrps.db.repositories.turns_repo import TurnsRepository
from vnrps.orchestrator import generate_opening_assets
from vnrps.parser.meta_tags import strip_all_meta_tags
from vnrps.schemas.session import (
    SessionCreateRequest,
    SessionCreateResponse,
    SessionListItem,
    SessionListResponse,
    SessionPatchRequest,
    SessionPatchResponse,
    SessionSortKey,
    ThumbnailListItem,
    ThumbnailListResponse,
)
from vnrps.session import index as session_index
from vnrps.session.manager import SessionManager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/sessions", tags=["sessions"])


# ────────────────────────────────────────────
# 인덱스 동기화 헬퍼 — best-effort 로깅
# ────────────────────────────────────────────


def _safe_upsert_index(
    story_id: str,
    user_id: str,
    entry: dict,
    *,
    context: str,
) -> None:
    """인덱스 upsert. 실패해도 응답은 진행 (best-effort)."""
    try:
        session_index.upsert_session(story_id, user_id, entry)
    except Exception as e:  # noqa: BLE001
        logger.warning(
            "sessions_index upsert 실패 (%s): story=%s session=%s err=%s",
            context,
            story_id,
            entry.get("session_id"),
            e,
        )


def _safe_remove_index(
    story_id: str,
    user_id: str,
    session_id: str,
    *,
    context: str,
) -> None:
    """인덱스 remove. 실패해도 응답은 진행 (best-effort)."""
    try:
        session_index.remove_session(story_id, user_id, session_id)
    except Exception as e:  # noqa: BLE001
        logger.warning(
            "sessions_index remove 실패 (%s): story=%s session=%s err=%s",
            context,
            story_id,
            session_id,
            e,
        )


async def _derive_current_day(
    factory_provider,
    story_id: str,
    user_id: str,
    session_id: str,
) -> int:
    """세션의 마지막 turn에서 current_day 도출 (인덱스 갱신용).

    빈 세션이거나 도출 실패 시 1 반환. factory_provider는
    ``svc.get_db_session_factory`` 같은 callable.
    """
    try:
        factory = await factory_provider(story_id, user_id, session_id)
        async with factory() as db:
            turns_repo = TurnsRepository(db)
            current_turn_id = await turns_repo.get_current_turn_id(session_id)
            if current_turn_id < 0:
                return 1
            last_turn = await turns_repo.get(session_id, current_turn_id)
            if last_turn:
                return int(last_turn.get("day") or 1)
    except Exception as e:  # noqa: BLE001
        logger.debug(
            "current_day 도출 실패 — 기본값 1 사용 (session=%s): %s", session_id, e
        )
    return 1


# ────────────────────────────────────────────
# GET /sessions  — API_SPEC §5.18 / SPEC S-17
# ────────────────────────────────────────────


@router.get("", response_model=SessionListResponse)
async def list_sessions(
    story_id: Optional[str] = Query(None),
    sort: SessionSortKey = Query("last_played"),
    limit: int = Query(50, ge=1, le=100),
    x_user_id: Optional[str] = Header(None),
) -> SessionListResponse:
    """현재 사용자의 세션 목록 조회 — API_SPEC §5.18.

    11-A 후속 (옵션 B): `sessions_index.json` 우선 사용. 인덱스 부재 시 자동
    rebuild + save (폴더 스캔 + N×DB 조회). `current_time_of_day`는 인덱스에는
    저장하지 않으므로 fast path에서는 기본값 사용 — 정확한 값은 Play 화면 진입 시
    SceneStateResponse에서 도출된다 (UI_SPEC §6.13 정합).
    """
    svc = get_services()
    user_id = x_user_id or "local"

    sess_mgr = SessionManager()

    # story_id 미전송: 모든 작품의 인덱스를 합쳐서 반환
    story_ids = [story_id] if story_id else _list_story_ids_with_user(user_id)

    items: list[SessionListItem] = []
    for sid in story_ids:
        cover_image = _resolve_cover_image(svc, sid)
        entries = await session_index.read_all(
            sid, user_id, svc.get_db_session_factory
        )
        for entry in entries:
            session_id = entry.get("session_id")
            if not session_id:
                continue
            thumbnail_path = entry.get("thumbnail_path")
            thumbnail_url = sess_mgr.resolve_thumbnail_url(
                story_id=sid,
                session_id=session_id,
                thumbnail_path=thumbnail_path,
                cover_image=cover_image,
            )

            try:
                items.append(
                    SessionListItem(
                        session_id=session_id,
                        story_id=sid,
                        title=entry.get("title") or session_id,
                        thumbnail_path=thumbnail_path,
                        thumbnail_url=thumbnail_url,
                        created_at=entry["created_at"],
                        last_played_at=entry["last_played_at"],
                        turn_count=entry.get("turn_count") or 0,
                        current_day=entry.get("current_day") or 1,
                        # current_time_of_day는 인덱스에 저장하지 않음 — Play 진입 시 정확값 도출
                        current_time_of_day="오후",
                        parent_session_id=entry.get("parent_session_id"),
                        branched_from_turn_id=entry.get("branched_from_turn_id"),
                    )
                )
            except Exception as e:  # noqa: BLE001
                logger.warning(
                    "Skipping entry %s in index list (validation failed): %s",
                    session_id,
                    e,
                )
                continue

    # 정렬 (§5.18.2)
    items = _sort_sessions(items, sort)

    # 제한
    items = items[:limit]

    return SessionListResponse(user_id=user_id, total=len(items), sessions=items)


def _list_story_ids_with_user(user_id: str) -> list[str]:
    """`stories/{story}/users/{user_id}/`가 존재하는 모든 story_id."""
    root = Path("stories")
    if not root.exists():
        return []
    result: list[str] = []
    for story_dir in root.iterdir():
        if not story_dir.is_dir():
            continue
        if (story_dir / "users" / user_id).exists():
            result.append(story_dir.name)
    return result


def _sort_sessions(
    items: list[SessionListItem], sort: SessionSortKey
) -> list[SessionListItem]:
    if sort == "created":
        return sorted(items, key=lambda x: x.created_at, reverse=True)
    if sort == "title":
        return sorted(items, key=lambda x: x.title)
    # default: last_played
    return sorted(items, key=lambda x: x.last_played_at, reverse=True)


def _resolve_cover_image(svc, story_id: str) -> Optional[str]:
    """meta.yaml의 cover_image 상대 경로 (작품 썸네일 상속용)."""
    try:
        meta = svc.story_loader.load_meta(story_id)
        cover = meta.get("cover_image")
        return cover if isinstance(cover, str) else None
    except Exception:  # noqa: BLE001
        return None


# ────────────────────────────────────────────
# POST /sessions  — API_SPEC §5.19 / SPEC S-18
# ────────────────────────────────────────────


@router.post("", status_code=201, response_model=SessionCreateResponse)
async def create_session(
    body: SessionCreateRequest,
    x_user_id: Optional[str] = Header(None),
) -> SessionCreateResponse:
    """신규 세션 생성 — API_SPEC §5.19.

    부수 동작 (§5.19.4):
      1. UUID v4 발급
      2. 폴더 생성 + 빈 session.db 초기화 (스키마 마이그레이션 적용)
      3. 빈 chroma_db/ 초기화 (EmbeddingService 첫 호출 시 자동)
      4. sessions 테이블 row INSERT
      5. current_turn_id=0 응답
    """
    svc = get_services()
    user_id = x_user_id or "local"
    story_id = body.story_id

    # 작품 존재 검증
    if not svc.story_loader.exists(story_id):
        raise HTTPException(
            status_code=404,
            detail={
                "error": {
                    "code": "STORY_NOT_FOUND",
                    "stage": "validation",
                    "message": f"작품을 찾을 수 없습니다: {story_id}",
                    "details": {"story_id": story_id},
                }
            },
        )

    sess_mgr = SessionManager()
    existing_dirs = sess_mgr.iter_session_dirs(story_id, user_id)

    # ── 빈 세션 재사용 (QA 4-1: 무한 세션 생성 방지) ──
    # 실제 사용자 턴이 없는 세션(DB sessions.turn_count == 0; 오프닝 turn 0은
    # increment_turn_count 대상이 아니므로 0 유지)이 이미 있으면 새로 만들지 않고
    # 가장 최근 것을 재사용한다. index의 turn_count는 게임플레이 중 갱신되지 않아
    # stale일 수 있으므로 각 세션 DB의 turn_count를 직접 확인한다.
    #
    # QA 7라운드 추가 보호 (무한 신규 세션 root cause 2 — 부서진 폴더 재사용 차단):
    # DELETE 후 WinError 32 등으로 폴더가 잔존하면 read_all이 broken_folders로 등록.
    # broken 폴더는 session.db 가 있더라도 sessions row가 없어 srepo.get()이 None을
    # 반환 → if 분기에 안 잡혀 영향 없음이 정상이지만, Windows file-lock 잔여로 인해
    # session.db 가 이전 인스턴스 데이터를 읽혀버리는 케이스가 있어 명시적 제외.
    broken_ids = session_index.read_broken_folders(story_id, user_id)
    empty_metas: list[dict] = []
    for d in existing_dirs:
        sid = d.name
        if sid in broken_ids:
            logger.debug("빈 세션 재사용 후보에서 broken 폴더 제외: session=%s", sid)
            continue
        try:
            fac = await svc.get_db_session_factory(story_id, user_id, sid)
            async with fac() as db:
                srepo = SessionsRepository(db)
                meta = await srepo.get(sid)
            if meta is not None and (meta.get("turn_count") or 0) == 0:
                empty_metas.append(meta)
        except Exception as e:  # noqa: BLE001
            logger.debug("빈 세션 탐색 중 건너뜀 (session=%s): %s", sid, e)
            continue

    if empty_metas:
        reuse = max(
            empty_metas,
            key=lambda m: m.get("last_played_at") or m.get("created_at"),
        )
        reuse_sid = reuse["session_id"]
        fac = await svc.get_db_session_factory(story_id, user_id, reuse_sid)
        async with fac() as db:
            cur = await TurnsRepository(db).get_current_turn_id(reuse_sid)
        db_path = svc.settings_manager.resolve_db_path(story_id, user_id, reuse_sid)
        logger.info(
            "빈 세션 재사용: session=%s story=%s user=%s", reuse_sid, story_id, user_id
        )
        return SessionCreateResponse(
            session_id=reuse_sid,
            story_id=story_id,
            user_id=user_id,
            title=reuse.get("title") or reuse_sid,
            created_at=reuse["created_at"],
            current_turn_id=max(cur, 0),
            session_db_path=str(db_path).replace("\\", "/"),
        )

    # 1) UUID v4 발급
    new_session_id = str(uuid.uuid4())

    # 자동 제목 ("에피소드 N", SPEC S-18 step 2)
    title = body.title or sess_mgr.generate_auto_title(len(existing_dirs))

    # 2) DB 세션 팩토리 — get_db_session_factory가 폴더 생성 + 스키마 초기화 책임
    try:
        factory = await svc.get_db_session_factory(story_id, user_id, new_session_id)
    except Exception as e:  # noqa: BLE001
        logger.error("Failed to initialize new session DB %s: %s", new_session_id, e)
        raise HTTPException(
            status_code=500,
            detail={
                "error": {
                    "code": "SESSION_CREATE_FAILED",
                    "stage": "filesystem",
                    "message": "신규 세션 DB 초기화에 실패했습니다.",
                    "details": {"session_id": new_session_id, "reason": str(e)},
                }
            },
        ) from e

    # 3) sessions row INSERT + 오프닝 씬 turn 0 INSERT
    async with factory() as db:
        sessions_repo = SessionsRepository(db)
        created = await sessions_repo.create(
            session_id=new_session_id,
            story_id=story_id,
            user_id=user_id,
            title=title,
        )

        # QA 4-1: 새 세션 진입 시 라나 세계관 0턴 화면이 보이도록 오프닝을 turn 0으로 삽입.
        # 기존엔 GET /scene/state의 session_meta is None 분기에서만 삽입됐는데, POST가
        # sessions row를 먼저 만들어 그 분기를 못 타 새 세션이 빈 화면이었음.
        # increment_turn_count는 호출하지 않음 → turn_count는 0 유지(빈 세션 재사용 정합).
        #
        # QA 5라운드: assistant_response에는 메타 태그 제거된 cleaned 텍스트 저장.
        # raw 메타 태그가 본문에 그대로 노출되던 UI 버그 + working_context에 들어가
        # LLM API가 alternation/형식 패턴에 반응하던 회귀 두 건 동시 해소.
        # assistant_response_raw에는 원본 보존(GET /scene/turns SUGGESTIONS 복원용).
        opening = svc.story_loader.get_opening_scene(story_id)
        opening_scheduled = False
        if opening:
            turns_repo = TurnsRepository(db)
            await turns_repo.add_with_id(
                turn_id=0,
                session_id=new_session_id,
                user_input="",
                assistant_response=strip_all_meta_tags(opening),
                assistant_response_raw=opening,
                day=1,
                time_of_day="오후",
                active_provider="system",
            )
            opening_scheduled = True

        await db.commit()

    # ── opening 자산 백그라운드 생성 (메타 태그 효과 — 이미지·TTS, QA 5라운드 후속) ──
    # DB commit이 끝난 뒤 fire-and-forget으로 ComfyUI/TTS 호출.
    # GET /scene/turns가 디스크의 0.png / 0.wav 존재 여부로 url 부여 → 첫 진입 또는
    # 새로고침 시 자연 표시. 응답은 즉시 반환.
    if opening_scheduled and opening:
        asyncio.create_task(
            generate_opening_assets(
                image_adapter=svc.image_adapter,
                tts_dispatcher=svc.tts_dispatcher,
                settings=svc.settings_manager.settings,
                story_id=story_id,
                user_id=user_id,
                session_id=new_session_id,
                opening_raw=opening,
                voice_mode=svc.settings_manager.settings.tts.voice_mode,
                image_enabled=svc.settings_manager.settings.image.enabled,
            )
        )

    db_path = svc.settings_manager.resolve_db_path(story_id, user_id, new_session_id)

    # ── 인덱스 동기화 (best-effort) ──
    _safe_upsert_index(
        story_id,
        user_id,
        session_index.normalize_entry(
            session_id=new_session_id,
            title=title,
            thumbnail_path=None,
            turn_count=0,
            current_day=1,
            last_played_at=created["last_played_at"],
            created_at=created["created_at"],
            parent_session_id=None,
            branched_from_turn_id=None,
        ),
        context="POST /sessions",
    )

    logger.info(
        "Session created: session=%s story=%s user=%s title=%s",
        new_session_id,
        story_id,
        user_id,
        title,
    )

    return SessionCreateResponse(
        session_id=new_session_id,
        story_id=story_id,
        user_id=user_id,
        title=title,
        created_at=created["created_at"],
        current_turn_id=0,
        session_db_path=str(db_path).replace("\\", "/"),
    )


# ────────────────────────────────────────────
# PATCH /sessions/{session_id}  — API_SPEC §5.20 / SPEC S-19
# ────────────────────────────────────────────


@router.patch("/{session_id}", response_model=SessionPatchResponse)
async def patch_session(
    session_id: str,
    body: SessionPatchRequest = Body(...),
    x_user_id: Optional[str] = Header(None),
    x_story_id: Optional[str] = Header(None),
) -> SessionPatchResponse:
    """세션 메타 부분 갱신 — API_SPEC §5.20.

    - title / thumbnail_path 양쪽 갱신 허용
    - thumbnail_path: null 명시 시 작품 썸네일 상속 복귀 (DB 컬럼 NULL로 설정)
    - thumbnail_path 검증: API_SPEC §5.20.2의 _regen_ / 다른 세션 / 존재하지 않는 파일
    """
    svc = get_services()
    user_id = x_user_id or "local"
    story_id = x_story_id or svc.settings_manager.settings.story.active

    # 갱신 필드 결정 — model_fields_set으로 null 명시와 미전송 구분
    fields_set = body.model_fields_set
    if "title" not in fields_set and "thumbnail_path" not in fields_set:
        raise HTTPException(
            status_code=400,
            detail={
                "error": {
                    "code": "EMPTY_PATCH",
                    "stage": "validation",
                    "message": "갱신할 필드가 없습니다.",
                }
            },
        )

    patch: dict = {}

    if "title" in fields_set:
        if body.title is None or body.title.strip() == "":
            raise HTTPException(
                status_code=400,
                detail={
                    "error": {
                        "code": "INVALID_TITLE",
                        "stage": "validation",
                        "message": "title은 비어 있을 수 없습니다.",
                    }
                },
            )
        patch["title"] = body.title

    sess_mgr = SessionManager()
    if "thumbnail_path" in fields_set:
        if body.thumbnail_path is None:
            # null 명시 → 작품 썸네일 상속 복귀
            patch["thumbnail_path"] = None
        else:
            ok, code, message = sess_mgr.validate_thumbnail_path(
                story_id=story_id,
                user_id=user_id,
                session_id=session_id,
                thumbnail_path=body.thumbnail_path,
            )
            if not ok:
                status_code = 404 if code == "IMAGE_NOT_FOUND" else 400
                raise HTTPException(
                    status_code=status_code,
                    detail={
                        "error": {
                            "code": code,
                            "stage": "validation",
                            "message": message,
                            "details": {
                                "session_id": session_id,
                                "thumbnail_path": body.thumbnail_path,
                            },
                        }
                    },
                )
            patch["thumbnail_path"] = body.thumbnail_path

    # DB 갱신
    factory = await svc.get_db_session_factory(story_id, user_id, session_id)
    async with factory() as db:
        sessions_repo = SessionsRepository(db)
        # 세션 존재 여부 확인
        existing = await sessions_repo.get(session_id)
        if existing is None:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": {
                        "code": "SESSION_NOT_FOUND",
                        "stage": "validation",
                        "message": f"세션을 찾을 수 없습니다: {session_id}",
                        "details": {"session_id": session_id},
                    }
                },
            )
        try:
            result = await sessions_repo.update_meta(session_id, patch)
        except ValueError as e:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": {
                        "code": "SESSION_NOT_FOUND",
                        "stage": "validation",
                        "message": str(e),
                    }
                },
            ) from e
        await db.commit()

    # update_meta는 last_played_at도 갱신하므로 응답 updated_fields에서 제외 (사용자 의도 외 자동 필드)
    updated_fields = [f for f in result["updated_fields"] if f != "last_played_at"]

    # ── 인덱스 동기화 (best-effort) ──
    # PATCH 후 최신 메타 재조회 후 인덱스 entry 재작성
    try:
        factory = await svc.get_db_session_factory(story_id, user_id, session_id)
        async with factory() as db:
            sessions_repo = SessionsRepository(db)
            meta = await sessions_repo.get(session_id)
        if meta is not None:
            current_day = await _derive_current_day(
                svc.get_db_session_factory, story_id, user_id, session_id
            )
            _safe_upsert_index(
                story_id,
                user_id,
                session_index.normalize_entry(
                    session_id=session_id,
                    title=meta["title"],
                    thumbnail_path=meta.get("thumbnail_path"),
                    turn_count=meta.get("turn_count") or 0,
                    current_day=current_day,
                    last_played_at=meta.get("last_played_at"),
                    created_at=meta.get("created_at"),
                    parent_session_id=meta.get("parent_session_id"),
                    branched_from_turn_id=meta.get("branched_from_turn_id"),
                ),
                context="PATCH /sessions",
            )
    except Exception as e:  # noqa: BLE001
        logger.warning(
            "sessions_index 동기화 실패 (PATCH): story=%s session=%s err=%s",
            story_id,
            session_id,
            e,
        )

    logger.info(
        "Session patched: session=%s fields=%s",
        session_id,
        updated_fields,
    )

    return SessionPatchResponse(
        session_id=session_id,
        updated_fields=updated_fields,
        updated_at=result["updated_at"],
    )


# ────────────────────────────────────────────
# DELETE /sessions/{session_id}  — API_SPEC §5.21 (10단계 구현, 본 11단계는 유지)
# ────────────────────────────────────────────


@router.delete("/{session_id}")
async def delete_session(
    session_id: str,
    x_user_id: str | None = Header(None),
    x_story_id: str | None = Header(None),
) -> dict:
    """세션 영구 삭제 — API_SPEC §5.21.

    `session_id`는 URL path에서 지정. ctx.session_id (X-Session-Id)와 별개로
    삭제 대상 자체를 path에서 결정한다.

    §5.21.4:
    - 활성 세션이면 409 ACTIVE_SESSION_DELETE
    - 세션 폴더 전체 삭제 (session.db, chroma_db/, scene_cache/)
    - sessions row는 세션별 DB에 있어 폴더 삭제로 자동 정리
    """
    svc = get_services()

    user_id = x_user_id or "local"
    story_id = x_story_id or svc.settings_manager.settings.story.active

    # 1) 활성 세션 (turn 진행 중) 차단 — §5.21.4 #1
    if session_id in _active_sessions:
        raise HTTPException(
            status_code=409,
            detail={
                "error": {
                    "code": "ACTIVE_SESSION_DELETE",
                    "stage": "validation",
                    "message": "현재 턴이 진행 중인 세션은 삭제할 수 없습니다. 잠시 후 다시 시도하세요.",
                    "details": {"session_id": session_id},
                }
            },
        )

    # 2) 세션 존재 여부 확인 + DB row 정리
    # sessions 테이블이 세션별 DB에 있으므로, 세션이 존재하지 않으면 DB 파일 자체가 없거나
    # 해당 row가 없을 수 있다. 폴더 또는 sessions row 둘 다 부재 시 404 반환.
    db_path = svc.settings_manager.resolve_db_path(story_id, user_id, session_id)
    session_dir = db_path.parent  # stories/{story_id}/users/{user_id}/sessions/{session_id}

    folder_exists = session_dir.exists()
    db_file_exists = db_path.exists()

    # 폴더도 없고 DB 파일도 없다면 → 404
    if not folder_exists and not db_file_exists:
        raise HTTPException(
            status_code=404,
            detail={
                "error": {
                    "code": "SESSION_NOT_FOUND",
                    "stage": "validation",
                    "message": f"세션을 찾을 수 없습니다: {session_id}",
                    "details": {"session_id": session_id},
                }
            },
        )

    # 3) 세션별 DB의 sessions row 삭제 (폴더 삭제 전에 row 조회/삭제)
    #    polling for parent_session_id (자식 세션 처리용)
    row_found = False
    try:
        if db_file_exists:
            factory = await svc.get_db_session_factory(story_id, user_id, session_id)
            async with factory() as db:
                sessions_repo = SessionsRepository(db)
                existing = await sessions_repo.get(session_id)
                if existing is not None:
                    row_found = True
                    try:
                        await sessions_repo.delete_session(session_id)
                        await db.commit()
                    except ValueError:
                        # 이미 다른 트랜잭션에서 삭제되었을 수 있음 — 무시
                        await db.rollback()
    except Exception as e:  # noqa: BLE001
        # DB row 정리 실패해도 폴더 삭제는 시도. 폴더가 사라지면 row도 함께 사라짐.
        logger.warning(
            "Failed to delete sessions row before folder removal (session=%s): %s",
            session_id,
            e,
        )

    # DB row도 없고 폴더만 잔여라면 → row_found=False지만 폴더 삭제는 진행
    # 단, 둘 다 명시적으로 부재한 경우 (drive-by call)는 위에서 404로 차단됨

    # 4) 캐시 정리 (engine, session factory, embedding service, init lock)
    #    Windows file lock 해제 순서가 중요:
    #     1) engine.dispose() → aiosqlite connection pool 해제 → session.db 잠금 풀림
    #     2) embedding_svc.close() → chromadb client.close() → chroma.sqlite3 잠금 풀림
    #    캐시 pop은 disposal 전에 수행 (다른 요청이 stale engine을 재획득하지 못하게).
    cache_key = f"{story_id}/{user_id}/{session_id}"
    engine = svc._db_engines.pop(cache_key, None)
    svc._session_factories.pop(cache_key, None)
    svc._engine_init_locks.pop(cache_key, None)
    if engine is not None:
        try:
            await engine.dispose()
        except Exception as e:  # noqa: BLE001
            logger.warning("Engine dispose failed (session=%s): %s", session_id, e)

    embedding_svc = svc._embedding_services.pop(cache_key, None)
    if embedding_svc is not None:
        try:
            embedding_svc.close()
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "EmbeddingService close failed (session=%s): %s", session_id, e
            )

    # 5) 세션 폴더 전체 삭제 (§5.21.4 #2)
    #    Windows에서는 aiosqlite/chromadb close 직후에도 OS가 핸들을 풀기까지 짧은
    #    딜레이가 있을 수 있어 재시도. 각 시도 사이 GC + sleep으로 핸들 회수 유도.
    if session_dir.exists():
        await _rmtree_with_retry(session_dir, session_id)

    # 6) parent/child 처리: 자식 세션의 parent_session_id는 그대로 유지 (분기 메타 보존)
    #    SPEC.md S-20 step 6 + 후제 L925 + 에러 케이스 L936 정합. 부모 추적 실패는 UI가 처리.
    #    (v0.2.11 정정: 구 _nullify_child_parent_refs 헬퍼 제거)

    deleted_at = datetime.now(timezone.utc).isoformat()

    # ── 인덱스 동기화 (best-effort) ──
    _safe_remove_index(story_id, user_id, session_id, context="DELETE /sessions")

    logger.info(
        "Session deleted: session=%s story=%s user=%s row_found=%s",
        session_id,
        story_id,
        user_id,
        row_found,
    )

    # 7) 응답 (§5.21.3)
    return {
        "session_id": session_id,
        "deleted": True,
        "deleted_at": deleted_at,
    }


# ────────────────────────────────────────────
# GET /sessions/{session_id}/thumbnails  — API_SPEC §5.23 / SPEC S-19
# ────────────────────────────────────────────


@router.get(
    "/{session_id}/thumbnails",
    response_model=ThumbnailListResponse,
)
async def list_session_thumbnails(
    session_id: str,
    x_user_id: Optional[str] = Header(None),
    x_story_id: Optional[str] = Header(None),
) -> ThumbnailListResponse:
    """세션의 scene_cache 영속화 이미지 목록 — API_SPEC §5.23.

    EpisodeCard의 ThumbGalleryModal (S-19 썸네일 변경) 용도.
    `_regen_` 접미사 휘발성 파일은 제외 (Forbidden 7 정합).

    빈 scene_cache는 200 + thumbnails=[]. 세션 폴더 자체가 없으면 404.
    """
    svc = get_services()
    user_id = x_user_id or "local"
    story_id = x_story_id or svc.settings_manager.settings.story.active

    sess_mgr = SessionManager()
    raw = sess_mgr.list_thumbnails(
        story_id=story_id,
        user_id=user_id,
        session_id=session_id,
    )
    if raw is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": {
                    "code": "SESSION_NOT_FOUND",
                    "stage": "validation",
                    "message": f"세션을 찾을 수 없습니다: {session_id}",
                    "details": {"session_id": session_id},
                }
            },
        )

    items = [ThumbnailListItem(**entry) for entry in raw]

    return ThumbnailListResponse(
        session_id=session_id,
        total=len(items),
        thumbnails=items,
    )


# ────────────────────────────────────────────
# POST /sessions/rebuild_index — 11-A 후속 (옵션 B)
# ────────────────────────────────────────────


@router.post("/rebuild_index")
async def rebuild_sessions_index(
    story_id: str = Query(..., description="대상 작품 ID"),
    x_user_id: Optional[str] = Header(None),
) -> dict:
    """`sessions_index.json` 강제 재구성 — 회복용 엔드포인트.

    인덱스 손상·외부 수동 폴더 변경 후 복구용. 폴더 스캔 + 각 session.db 조회로
    인덱스를 처음부터 재구성하고 disk에 즉시 저장한다.

    응답: ``{"rebuilt": true, "total_sessions": N, "story_id": "..."}``.
    """
    svc = get_services()
    user_id = x_user_id or "local"

    # 작품 존재 검증
    if not svc.story_loader.exists(story_id):
        raise HTTPException(
            status_code=404,
            detail={
                "error": {
                    "code": "STORY_NOT_FOUND",
                    "stage": "validation",
                    "message": f"작품을 찾을 수 없습니다: {story_id}",
                    "details": {"story_id": story_id},
                }
            },
        )

    try:
        data = await session_index.rebuild(
            story_id, user_id, svc.get_db_session_factory
        )
    except Exception as e:  # noqa: BLE001
        logger.error(
            "sessions_index rebuild 실패: story=%s user=%s err=%s",
            story_id,
            user_id,
            e,
        )
        raise HTTPException(
            status_code=500,
            detail={
                "error": {
                    "code": "INDEX_REBUILD_FAILED",
                    "stage": "filesystem",
                    "message": "인덱스 재구성에 실패했습니다.",
                    "details": {"story_id": story_id, "reason": str(e)},
                }
            },
        ) from e

    total = len(data.get("sessions") or [])
    logger.info(
        "sessions_index rebuilt: story=%s user=%s total=%s", story_id, user_id, total
    )
    return {
        "rebuilt": True,
        "story_id": story_id,
        "total_sessions": total,
    }


# ────────────────────────────────────────────
# 내부 헬퍼
# ────────────────────────────────────────────
# (v0.2.11: _nullify_child_parent_refs 제거 — SPEC.md S-20 분기 메타 보존 정합)


async def _rmtree_with_retry(
    session_dir: Path,
    session_id: str,
    attempts: int = 5,
    delay: float = 0.2,
) -> None:
    """Windows file lock 잔여 대응. ``shutil.rmtree`` 를 재시도하며 호출.

    aiosqlite/chromadb close 직후 OS가 sqlite-wal·sqlite-shm·sqlite 본체 핸들을
    풀기까지 수 ms ~ 수백 ms 딜레이가 있을 수 있다. 각 시도 사이 ``gc.collect()`` 로
    Python GC 보조 + ``asyncio.sleep`` 으로 OS 회수 시간을 준다.

    모든 시도가 실패하면 HTTPException 500 SESSION_DELETE_FAILED.
    """
    last_exc: Optional[BaseException] = None
    for attempt in range(1, attempts + 1):
        try:
            shutil.rmtree(session_dir)
            if attempt > 1:
                logger.info(
                    "Session folder removed after retry (session=%s attempt=%d)",
                    session_id,
                    attempt,
                )
            return
        except FileNotFoundError:
            # 이미 다른 경로로 삭제 완료 — 성공으로 간주
            return
        except Exception as e:  # noqa: BLE001
            last_exc = e
            logger.warning(
                "rmtree attempt %d/%d failed (session=%s): %s",
                attempt,
                attempts,
                session_id,
                e,
            )
            if attempt == attempts:
                break
            gc.collect()
            await asyncio.sleep(delay * attempt)  # 점진 backoff

    logger.error(
        "Failed to remove session folder after %d attempts %s: %s",
        attempts,
        session_dir,
        last_exc,
    )
    raise HTTPException(
        status_code=500,
        detail={
            "error": {
                "code": "SESSION_DELETE_FAILED",
                "stage": "filesystem",
                "message": "세션 폴더 삭제에 실패했습니다.",
                "details": {
                    "session_id": session_id,
                    "path": str(session_dir),
                    "reason": str(last_exc) if last_exc else "unknown",
                    "attempts": attempts,
                },
            }
        },
    )
