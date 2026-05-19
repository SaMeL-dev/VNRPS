"""Memory Pydantic 스키마 — API_SPEC §11.2.

메모리 REST API (§5.3~5.7) 요청/응답 모델.
"""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

MemoryTier = Literal["working", "short_term", "long_term", "relations", "goals"]


class MemoryListRequest(BaseModel):
    tier: MemoryTier
    sort: Literal["recent", "oldest", "day_asc", "day_desc"] = "recent"
    cursor: Optional[str] = None
    limit: int = Field(20, ge=1, le=50)
    fields: Optional[list[str]] = None


class MemoryListResponse(BaseModel):
    tier: MemoryTier
    total: int
    items: list[dict[str, Any]]
    next_cursor: Optional[str] = None
    has_more: bool


class MemoryEditRequest(BaseModel):
    entry_id: str
    tier: MemoryTier
    patch: dict[str, Any]


class MemoryAddRequest(BaseModel):
    tier: MemoryTier
    entry: dict[str, Any]
    anchor: Optional[dict[str, Any]] = None


class MemoryDeleteRequest(BaseModel):
    tier: MemoryTier
    entry_ids: list[str] = Field(..., min_length=1)


class MemoryResummaryStatus(BaseModel):
    """v0.2.0 신규: 턴 수정·삭제 시 재요약 진행 상황."""
    triggered: bool
    affected_tiers: list[str] = []
    affected_entry_ids: list[str] = []
    status: Literal["not_required", "scheduled", "in_progress", "completed", "failed"]
