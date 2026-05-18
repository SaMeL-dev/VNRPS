"""요청/응답 모델 — API_SPEC §11.1."""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


class TurnOverrides(BaseModel):
    voice_mode: Optional[Literal["full", "dialogue_only"]] = None
    image_enabled: Optional[bool] = None
    suggestions_enabled: Optional[bool] = None
    active_provider: Optional[Literal["claude", "gemini"]] = None


class TurnRequest(BaseModel):
    user_input: str = Field(..., min_length=1, max_length=8000)
    overrides: Optional[TurnOverrides] = None


class RegenCandidateView(BaseModel):
    candidate_id: int
    text: str
    image_url: Optional[str] = None
    suggestions: Optional[list[str]] = None
    created_at: datetime


class RegenState(BaseModel):
    has_candidates: bool
    candidate_count: int = 0
    selected_candidate_id: Optional[int] = None
    candidates: list[RegenCandidateView] = []


class SessionMeta(BaseModel):
    session_id: str
    story_id: str
    user_id: str
    title: str
    thumbnail_path: Optional[str] = None
    thumbnail_url: Optional[str] = None
    created_at: datetime
    last_played_at: datetime
    turn_count: int
    parent_session_id: Optional[str] = None
    branched_from_turn_id: Optional[int] = None


class SceneState(BaseModel):
    session_id: str
    story_id: str
    user_id: str
    current_turn_id: int
    day: int
    time_of_day: str
    last_text: str
    last_image_url: Optional[str] = None
    last_image_b64: Optional[str] = None
    active_provider: Literal["claude", "gemini"]
    voice_mode: Literal["full", "dialogue_only"]
    image_enabled: bool
    suggestions_enabled: bool
    is_turn_in_progress: bool
    session_meta: SessionMeta
    regen_state: RegenState
