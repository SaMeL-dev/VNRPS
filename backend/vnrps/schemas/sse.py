"""SSE 이벤트 페이로드 모델 — API_SPEC §11.3 정의 그대로."""

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel


# ── 정상 턴 이벤트 9종 ──

class TurnStartedPayload(BaseModel):
    turn_id: int
    input_received_at: datetime
    active_provider: Literal["claude", "gemini"]


class TextChunkPayload(BaseModel):
    text: str
    index: int
    is_first_visible: bool = False
    candidate_id: Optional[int] = None


class AudioFragmentPayload(BaseModel):
    audio_b64: str
    index: int
    sentence: str
    format: Literal["wav"] = "wav"
    sample_rate: int = 32000
    duration_ms: int
    candidate_id: Optional[int] = None


class SceneImagePayload(BaseModel):
    image_b64: str
    image_url: str
    prompt: str
    format: Literal["png"] = "png"
    width: int = 1024
    height: int = 1024
    placeholder_index: int = 0
    arrived_after_turn_complete: bool = False
    candidate_id: Optional[int] = None


class RefusalDetectedPayload(BaseModel):
    retry_count: int
    detected_pattern: str
    raw_excerpt: str
    user_action_required: bool = False
    candidate_id: Optional[int] = None


class SuggestionsPayload(BaseModel):
    items: list[str]
    tones: list[str] = ["능청", "도발", "진중"]
    candidate_id: Optional[int] = None


class MemoryUpdatedPayload(BaseModel):
    tier: str
    entry_id: str
    action: Literal["added", "updated", "promoted", "deleted"]
    title: str
    # v0.2.10: API_SPEC §6.3.7. 구 `scene_end_meta_tag`/`periodic` 폐기,
    # `turn_window_threshold` / `time_advance_day` 신설 (ARCHITECTURE §3.4.1 트리거 2종).
    # v0.2.15: `gauge_changed` 추가 (ARCHITECTURE §3.4.2 게이지 시스템).
    # Forbidden 9는 신규 이벤트 추가 금지, enum 확장은 미해당 (CLAUDE.md §12 선례화).
    trigger: Literal[
        "turn_window_threshold",
        "time_advance_day",
        "slot_overflow",
        "user_edit",
        "turn_edit",
        "turn_delete",
        "gauge_changed",
    ]
    # v0.2.15: trigger="gauge_changed"일 때만 동봉. UI GaugePanel 갱신용.
    # 형식: {affection: int, submission: int, stage: int,
    #        delta: {affection: int, submission: int}}
    # 그 외 trigger에서는 None (None은 SSE 페이로드에 포함되지 않음).
    gauge_state: Optional[dict] = None


class TokenUsagePayload(BaseModel):
    input_tokens: int
    output_tokens: int
    model: str
    cost_usd: float
    breakdown: Optional[dict] = None
    # v0.2.12 (11단계-B): Claude 프롬프트 캐싱 적중 통계.
    # Gemini 호출 시에는 항상 0 (Gemini는 명시적 캐시 API 미지원).
    # cache_read_tokens: 캐시 적중분 (재사용된 입력 토큰).
    # cache_creation_tokens: 캐시 쓰기분 (첫 호출 또는 캐시 만료 후 쓰기).
    cache_read_tokens: int = 0
    cache_creation_tokens: int = 0


class TurnCompletePayload(BaseModel):
    turn_id: int
    duration_ms: int
    completed_at: datetime
    events_emitted: dict
    completed_with_error: bool = False


class TurnPausedPayload(BaseModel):
    turn_id: int
    reason: str
    options: list[str]
    paused_at: datetime


class ErrorPayload(BaseModel):
    stage: Literal[
        "llm_call",
        "tts_call",
        "image_call",
        "memory",
        "internal",
        "validation",
        "branch",
    ]
    code: str
    message: str
    fatal: bool = False
    fallback_applied: Optional[str] = None


# ── Regenerate 이벤트 2종 (v0.2.0) ──

class RegenStartedPayload(BaseModel):
    turn_id: int
    candidate_id: int
    started_at: datetime
    active_provider: Literal["claude", "gemini"]


class RegenCompletedPayload(BaseModel):
    turn_id: int
    candidate_id: int
    completed_at: datetime
    duration_ms: int
    total_candidates: int
    events_emitted: dict


# ── Branch 이벤트 4종 (v0.2.0) ──

class BranchStartedPayload(BaseModel):
    new_session_id: str
    from_turn_id: int
    parent_session_id: str
    started_at: datetime


class BranchProgressPayload(BaseModel):
    stage: Literal["copy_db", "copy_chroma_db", "copy_scene_cache", "register_session"]
    progress: float
    message: str


class BranchCompletedPayload(BaseModel):
    new_session_id: str
    parent_session_id: str
    branched_from_turn_id: int
    completed_at: datetime
    session_meta: dict


class BranchFailedPayload(BaseModel):
    new_session_id: str
    failed_stage: str
    code: str
    message: str
    rolled_back: bool
    failed_at: datetime
