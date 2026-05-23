"""Session API — DELETE /sessions/{session_id}.

API_SPEC §5.21 / SPEC.md (세션 영구 삭제, 휴지통 없음, MVP).

부수 동작 (§5.21.4):
1. 활성 세션 (= 현재 턴 진행 중) 삭제 시도 → 409 ACTIVE_SESSION_DELETE
2. 세션 폴더 전체 삭제 (session.db, chroma_db/, scene_cache/)
3. sessions 테이블 row DELETE — 세션별 DB에 있어서 폴더 삭제로 자동 정리
4. parent/child 처리: 분기로 파생된 자식 세션의 parent_session_id는 best-effort로 null 갱신
"""

from __future__ import annotations

import logging
import shutil
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Header, HTTPException

from vnrps.api.deps import get_services
from vnrps.api.scene import _active_sessions
from vnrps.db.repositories.sessions_repo import SessionsRepository

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/sessions", tags=["sessions"])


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

    # 4) 캐시 정리 (engine, session factory, embedding service)
    cache_key = f"{story_id}/{user_id}/{session_id}"
    engine = svc._db_engines.pop(cache_key, None)
    svc._session_factories.pop(cache_key, None)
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
    if session_dir.exists():
        try:
            shutil.rmtree(session_dir)
        except Exception as e:  # noqa: BLE001
            logger.error("Failed to remove session folder %s: %s", session_dir, e)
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
                            "reason": str(e),
                        },
                    }
                },
            )

    # 6) parent/child 처리: 자식 세션의 parent_session_id → null
    #    같은 user/story 하위 세션 폴더들을 스캔하여 parent_session_id가 일치하는 것만 갱신
    await _nullify_child_parent_refs(svc, story_id, user_id, deleted_session_id=session_id)

    deleted_at = datetime.now(timezone.utc).isoformat()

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
# 내부 헬퍼
# ────────────────────────────────────────────

async def _nullify_child_parent_refs(
    svc,
    story_id: str,
    user_id: str,
    deleted_session_id: str,
) -> None:
    """삭제된 세션을 parent로 가진 자식 세션들의 parent_session_id를 null로 갱신.

    §5.21.4 parent/child 처리. 세션 메타가 세션별 DB에 있으므로
    같은 user/story 하위 모든 세션 폴더를 스캔해야 한다. best-effort 처리:
    실패해도 deletion API는 성공 응답.
    """
    sessions_root = Path("stories") / story_id / "users" / user_id / "sessions"
    if not sessions_root.exists():
        return

    for child_dir in sessions_root.iterdir():
        if not child_dir.is_dir():
            continue
        child_session_id = child_dir.name
        if child_session_id == deleted_session_id:
            continue

        child_db = child_dir / "session.db"
        if not child_db.exists():
            continue

        try:
            factory = await svc.get_db_session_factory(
                story_id, user_id, child_session_id
            )
            async with factory() as db:
                child_repo = SessionsRepository(db)
                meta = await child_repo.get(child_session_id)
                if meta is None:
                    continue
                if meta.get("parent_session_id") != deleted_session_id:
                    continue

                # parent_session_id null로 갱신.
                # sessions_repo.update_meta는 title/thumbnail_path만 허용하므로
                # 직접 SQL UPDATE 수행. (스키마 변경 X, repository 인터페이스만 사용)
                from sqlalchemy import update as sa_update

                from vnrps.db.models import Session as SessionModel

                stmt = (
                    sa_update(SessionModel)
                    .where(SessionModel.session_id == child_session_id)
                    .values(parent_session_id=None)
                )
                await db.execute(stmt)
                await db.commit()
                logger.info(
                    "Cleared parent_session_id on child session %s (parent=%s)",
                    child_session_id,
                    deleted_session_id,
                )
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "Failed to nullify parent ref on child %s: %s",
                child_session_id,
                e,
            )
            continue
