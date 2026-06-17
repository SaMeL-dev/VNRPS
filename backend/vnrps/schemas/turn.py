"""요청/응답 모델 — API_SPEC §11.1."""

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class TurnOverrides(BaseModel):
    voice_mode: Optional[Literal["full", "dialogue_only"]] = None
    image_enabled: Optional[bool] = None
    suggestions_enabled: Optional[bool] = None
    active_provider: Optional[Literal["claude", "gemini"]] = None


class TurnRequest(BaseModel):
    user_input: str = Field(..., min_length=1, max_length=8000)
    overrides: Optional[TurnOverrides] = None


# ── Regenerate 요청 모델 (§5.13, §5.14) ──

class RegenerateRequest(BaseModel):
    """v0.2.0 신규: /scene/turn/regenerate 요청 본문"""
    overrides: Optional[TurnOverrides] = None


class RegenerateSelectRequest(BaseModel):
    """v0.2.0 신규: /scene/turn/regenerate/select 요청 본문"""
    turn_id: int
    candidate_id: int = Field(..., ge=0)


# ── Turn 편집/삭제 요청 모델 (§5.15, §5.16) ──

class TurnPatch(BaseModel):
    """§5.15.2 patch 필드 — 부분 갱신."""
    user_input: Optional[str] = None
    assistant_response: Optional[str] = None
    day: Optional[int] = None
    time_of_day: Optional[str] = None


class TurnEditRequest(BaseModel):
    """v0.2.0 신규: /turn/edit 요청 본문"""
    turn_id: int
    patch: TurnPatch


class TurnDeleteRequest(BaseModel):
    """v0.2.0 신규: /turn/delete 요청 본문"""
    turn_id: int
    mode: Literal["single", "cascade"]


# ── Branch 요청 모델 (§5.17) ──

class BranchRequest(BaseModel):
    """v0.2.0 신규: /scene/branch 요청 본문"""
    from_turn_id: int
    new_session_title: Optional[str] = None


# ── 응답 모델 ──

class RegenerateSelectResponse(BaseModel):
    """§5.14.3 /scene/turn/regenerate/select 응답"""
    turn_id: int
    selected_candidate_id: int
    text: str
    switched_at: datetime


class TurnEditResponse(BaseModel):
    """§5.15.3 /turn/edit 응답"""
    turn_id: int
    updated_fields: list[str]
    updated_at: datetime
    edited_by_user: bool = True
    memory_resummary: dict[str, Any]


class TurnDeleteResponse(BaseModel):
    """§5.16.3 /turn/delete 응답"""
    deleted_turn_ids: list[int]
    deleted_at: datetime
    memory_resummary: dict[str, Any]
    cleaned_images: int
    cleaned_audio: int = 0


# ── SceneState 관련 모델 ──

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


# ── 전체 턴 히스토리 모델 (GET /scene/turns — QA 4라운드 히스토리 복원) ──

class TurnHistoryItem(BaseModel):
    turn_id: int
    user_input: str
    assistant_response: str
    day: int
    time_of_day: str
    image_url: Optional[str] = None
    audio_url: Optional[str] = None
    suggestions: list[str] = []
    edited_by_user: bool = False


class TurnsHistoryResponse(BaseModel):
    session_id: str
    story_id: str
    total: int
    turns: list[TurnHistoryItem] = []
