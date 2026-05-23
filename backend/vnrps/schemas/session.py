"""Session/Story API 모델 — API_SPEC §5.18~§5.23.

11단계-A에서 GET /sessions, POST /sessions, PATCH /sessions/{id},
GET /stories 응답·요청 본문을 정의한다.
DELETE /sessions/{id}는 10단계에 이미 구현되어 있으며 별도 응답 모델 없이
dict 반환을 유지한다.

11단계-A 후속 (§5.23): GET /sessions/{id}/thumbnails — scene_cache의
영속화된 이미지 목록 (regen 휘발성 제외).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


# ──────────────────────────────────────────────
# GET /sessions  — §5.18
# ──────────────────────────────────────────────


class SessionListItem(BaseModel):
    """§5.18.3 응답의 sessions[] 원소."""

    session_id: str
    story_id: str
    title: str
    thumbnail_path: Optional[str] = None
    thumbnail_url: Optional[str] = None
    created_at: datetime
    last_played_at: datetime
    turn_count: int = 0
    current_day: int = 1
    current_time_of_day: str = "오후"
    parent_session_id: Optional[str] = None
    branched_from_turn_id: Optional[int] = None


class SessionListResponse(BaseModel):
    """§5.18.3 응답 본문."""

    user_id: str
    total: int
    sessions: list[SessionListItem]


# ──────────────────────────────────────────────
# POST /sessions — §5.19
# ──────────────────────────────────────────────


class SessionCreateRequest(BaseModel):
    """§5.19.2 요청 본문."""

    story_id: str
    title: Optional[str] = None
    start_scene: Optional[str] = None


class SessionCreateResponse(BaseModel):
    """§5.19.3 응답 본문 (201).

    `session_db_path`는 API_SPEC 원문 `session.db_path`의 파이썬 식별자 표현.
    `populate_by_name`/`alias`를 통해 응답 JSON에서는 원래 키 그대로 직렬화한다.
    """

    session_id: str
    story_id: str
    user_id: str
    title: str
    created_at: datetime
    current_turn_id: int = 0
    session_db_path: str = Field(..., alias="session.db_path")

    model_config = {
        "populate_by_name": True,
    }


# ──────────────────────────────────────────────
# PATCH /sessions/{id} — §5.20
# ──────────────────────────────────────────────


class SessionPatchRequest(BaseModel):
    """§5.20.2 요청 본문 (부분 갱신).

    `thumbnail_path` 명시적 null 전송 시 작품 썸네일 상속으로 복귀.
    구분을 위해 unset 여부는 `model_fields_set`을 사용한다.
    """

    title: Optional[str] = None
    thumbnail_path: Optional[str] = None


class SessionPatchResponse(BaseModel):
    """§5.20.3 응답 본문."""

    session_id: str
    updated_fields: list[str]
    updated_at: datetime


# ──────────────────────────────────────────────
# GET /stories — §5.22
# ──────────────────────────────────────────────


class StoryListItem(BaseModel):
    """§5.22.3 응답의 stories[] 원소."""

    story_id: str
    title: str
    description: str = ""
    cover_image_url: Optional[str] = None
    user_session_count: int = 0
    user_total_turns: int = 0
    last_played_at: Optional[datetime] = None
    created_by: str = ""
    tags: list[str] = []


class StoryListResponse(BaseModel):
    """§5.22.3 응답 본문."""

    total: int
    stories: list[StoryListItem]


# ──────────────────────────────────────────────
# GET /sessions/{session_id}/thumbnails — §5.23
# ──────────────────────────────────────────────


class ThumbnailListItem(BaseModel):
    """§5.23.3 응답의 thumbnails[] 원소."""

    turn_id: int
    filename: str
    image_url: str
    created_at: datetime


class ThumbnailListResponse(BaseModel):
    """§5.23.3 응답 본문."""

    session_id: str
    total: int
    thumbnails: list[ThumbnailListItem]


# ──────────────────────────────────────────────
# 정렬 옵션 enum (GET /sessions)
# ──────────────────────────────────────────────

SessionSortKey = Literal["last_played", "created", "title"]
