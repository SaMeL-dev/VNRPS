"""Stories API — GET /stories.

API_SPEC §5.22 / SPEC.md S-17 (EpisodesBrowser 작품 카드 그리드).

MVP는 라나 작품 1개만 반환하지만 stories/ 폴더에 meta.yaml을 둔 모든 작품을
스캔. 향후 작품 추가 시 동일 엔드포인트가 N개 반환.

`user_session_count`, `user_total_turns`, `last_played_at`은 현재 X-User-Id
기준 집계 — 각 작품 하위의 sessions/{session_id}/session.db 를 순회한다.
"""

from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Header

from vnrps.api.deps import get_services
from vnrps.db.repositories.sessions_repo import SessionsRepository
from vnrps.db.repositories.turns_repo import TurnsRepository
from vnrps.schemas.session import StoryListItem, StoryListResponse
from vnrps.session.manager import SessionManager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/stories", tags=["stories"])


@router.get("", response_model=StoryListResponse)
async def list_stories(
    x_user_id: Optional[str] = Header(None),
) -> StoryListResponse:
    """사용 가능한 작품 목록 조회 — API_SPEC §5.22."""
    svc = get_services()
    user_id = x_user_id or "local"

    sess_mgr = SessionManager()

    stories_meta = svc.story_loader.list_stories()

    items: list[StoryListItem] = []
    for story in stories_meta:
        story_id: str = story["story_id"]
        cover_image: Optional[str] = story.get("cover_image")

        cover_url = (
            f"/stories/{story_id}/{cover_image}" if isinstance(cover_image, str) else None
        )

        # user별 집계
        session_dirs = sess_mgr.iter_session_dirs(story_id, user_id)
        session_count = 0
        total_turns = 0
        last_played_at = None

        for session_dir in session_dirs:
            session_id = session_dir.name
            try:
                factory = await svc.get_db_session_factory(
                    story_id, user_id, session_id
                )
            except Exception as e:  # noqa: BLE001
                logger.warning(
                    "Skipping session %s during stories aggregation (engine init failed): %s",
                    session_id,
                    e,
                )
                continue

            try:
                async with factory() as db:
                    sessions_repo = SessionsRepository(db)
                    turns_repo = TurnsRepository(db)

                    meta = await sessions_repo.get(session_id)
                    if meta is None:
                        continue

                    session_count += 1

                    current_turn_id = await turns_repo.get_current_turn_id(session_id)
                    # turn_count는 turns 테이블의 현재 최대 turn_id + 1 (0부터 시작)
                    # 단 opening_scene이 turn_id=0이라면 +1, 빈 세션은 0.
                    if current_turn_id >= 0:
                        total_turns += current_turn_id + 1

                    sess_last_played = meta.get("last_played_at")
                    if sess_last_played and (
                        last_played_at is None or sess_last_played > last_played_at
                    ):
                        last_played_at = sess_last_played
            except Exception as e:  # noqa: BLE001
                logger.warning(
                    "Skipping session %s during stories aggregation (read failed): %s",
                    session_id,
                    e,
                )
                continue

        items.append(
            StoryListItem(
                story_id=story_id,
                title=story.get("title", story_id),
                description=story.get("description", ""),
                cover_image_url=cover_url,
                user_session_count=session_count,
                user_total_turns=total_turns,
                last_played_at=last_played_at,
                created_by=story.get("created_by", ""),
                tags=list(story.get("tags") or []),
            )
        )

    return StoryListResponse(total=len(items), stories=items)
