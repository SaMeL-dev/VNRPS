"""SSE Emitter — API_SPEC §6 SSE 이벤트 18종을 FastAPI StreamingResponse로 송출.

사용법:
    emitter = SSEEmitter()
    await emitter.emit_turn_started(TurnStartedPayload(...))
    await emitter.emit_text_chunk(TextChunkPayload(...))
    ...
    return emitter.streaming_response()

Orchestrator가 emitter 인스턴스를 생성하고, 각 처리 단계에서 emit_* 메서드를
호출하면 내부 asyncio.Queue에 SSE 프레임이 적재된다.
streaming_response()는 Queue를 소비하는 async generator를 StreamingResponse로 감싼다.
"""

from __future__ import annotations

import asyncio
import json
from typing import AsyncGenerator, Union

from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from vnrps.schemas.sse import (
    AudioFragmentPayload,
    BranchCompletedPayload,
    BranchFailedPayload,
    BranchProgressPayload,
    BranchStartedPayload,
    DebugCapturePayload,
    ErrorPayload,
    MemoryUpdatedPayload,
    RefusalDetectedPayload,
    RegenCompletedPayload,
    RegenStartedPayload,
    SceneImagePayload,
    SuggestionsPayload,
    TextChunkPayload,
    TokenUsagePayload,
    TurnCompletePayload,
    TurnPausedPayload,
    TurnStartedPayload,
)

_SENTINEL = object()

# §6.2: 종료 신호 이벤트. 이들 수신 후 SSE 연결 종료.
_TERMINAL_EVENTS = frozenset({
    "turn_complete",
    "turn_paused",
    "regen_completed",
    "branch_completed",
    "branch_failed",
})

SSEPayload = Union[
    TurnStartedPayload,
    TextChunkPayload,
    AudioFragmentPayload,
    SceneImagePayload,
    RefusalDetectedPayload,
    SuggestionsPayload,
    MemoryUpdatedPayload,
    TokenUsagePayload,
    TurnCompletePayload,
    TurnPausedPayload,
    ErrorPayload,
    RegenStartedPayload,
    RegenCompletedPayload,
    BranchStartedPayload,
    BranchProgressPayload,
    BranchCompletedPayload,
    BranchFailedPayload,
    DebugCapturePayload,
]


def _format_sse(event: str, data: str, event_id: str | None = None) -> str:
    """§6.1 공통 포맷: 단일 라인 JSON + 빈 줄 경계."""
    lines = [f"event: {event}", f"data: {data}"]
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append("")
    lines.append("")
    return "\n".join(lines)


class SSEEmitter:
    """비동기 큐 기반 SSE 이벤트 송출기.

    하나의 HTTP 요청(턴/리젠/브랜치) 당 하나의 인스턴스를 생성한다.
    """

    def __init__(self) -> None:
        self._queue: asyncio.Queue[str | object] = asyncio.Queue()
        self._event_counts: dict[str, int] = {}
        self._closed = False

    # ── 내부 헬퍼 ──

    async def _emit(self, event: str, payload: BaseModel) -> None:
        if self._closed:
            return
        data = payload.model_dump_json()
        frame = _format_sse(event, data)
        self._event_counts[event] = self._event_counts.get(event, 0) + 1
        await self._queue.put(frame)
        if event in _TERMINAL_EVENTS:
            await self._close()

    async def _close(self) -> None:
        if not self._closed:
            self._closed = True
            await self._queue.put(_SENTINEL)

    # ── 정상 턴 이벤트 9종 ──

    async def emit_turn_started(self, payload: TurnStartedPayload) -> None:
        await self._emit("turn_started", payload)

    async def emit_text_chunk(self, payload: TextChunkPayload) -> None:
        await self._emit("text_chunk", payload)

    async def emit_audio_fragment(self, payload: AudioFragmentPayload) -> None:
        await self._emit("audio_fragment", payload)

    async def emit_scene_image(self, payload: SceneImagePayload) -> None:
        await self._emit("scene_image", payload)

    async def emit_refusal_detected(self, payload: RefusalDetectedPayload) -> None:
        await self._emit("refusal_detected", payload)

    async def emit_suggestions(self, payload: SuggestionsPayload) -> None:
        await self._emit("suggestions", payload)

    async def emit_memory_updated(self, payload: MemoryUpdatedPayload) -> None:
        await self._emit("memory_updated", payload)

    async def emit_token_usage(self, payload: TokenUsagePayload) -> None:
        await self._emit("token_usage", payload)

    async def emit_debug_capture(self, payload: DebugCapturePayload) -> None:
        # §6.3.18 (v0.2.18, 18종째). turn_complete 직전 발화. token_usage와 동형.
        await self._emit("debug_capture", payload)

    async def emit_turn_complete(self, payload: TurnCompletePayload) -> None:
        await self._emit("turn_complete", payload)

    async def emit_turn_paused(self, payload: TurnPausedPayload) -> None:
        await self._emit("turn_paused", payload)

    async def emit_error(self, payload: ErrorPayload) -> None:
        await self._emit("error", payload)

    # ── Regenerate 이벤트 2종 ──

    async def emit_regen_started(self, payload: RegenStartedPayload) -> None:
        await self._emit("regen_started", payload)

    async def emit_regen_completed(self, payload: RegenCompletedPayload) -> None:
        await self._emit("regen_completed", payload)

    # ── Branch 이벤트 4종 ──

    async def emit_branch_started(self, payload: BranchStartedPayload) -> None:
        await self._emit("branch_started", payload)

    async def emit_branch_progress(self, payload: BranchProgressPayload) -> None:
        await self._emit("branch_progress", payload)

    async def emit_branch_completed(self, payload: BranchCompletedPayload) -> None:
        await self._emit("branch_completed", payload)

    async def emit_branch_failed(self, payload: BranchFailedPayload) -> None:
        await self._emit("branch_failed", payload)

    # ── 스트림 소비 ──

    @property
    def event_counts(self) -> dict[str, int]:
        return dict(self._event_counts)

    async def _generate(self) -> AsyncGenerator[str, None]:
        while True:
            item = await self._queue.get()
            if item is _SENTINEL:
                break
            yield item  # type: ignore[misc]

    def streaming_response(self) -> StreamingResponse:
        """FastAPI 라우터에서 직접 return할 수 있는 StreamingResponse."""
        return StreamingResponse(
            self._generate(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )
