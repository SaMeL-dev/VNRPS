"""Orchestrator — 메인 턴 처리 흐름 (API_SPEC §5.1 / SPEC.md S-02).

한 턴의 전체 파이프라인을 조율:
1. Regen cleanup (§5.1.6)
2. Working Context 조립 (turns 슬라이스 + 메모리 4계층)
3. 시스템 프롬프트 9단계 조립 (§8)
4. LLM 스트리밍 호출 → text_chunk 수집 + SSE 송출
5. Meta-tag 파싱 → [CREATE_IMG] ComfyUI 비동기 / [SUGGESTIONS] 추출
6. TTS 호출 (prepare_tts_text → GPT-SoVITS streaming_mode=1)
7. 각 이벤트 SSE 송출
8. turns 테이블 INSERT + session turn_count 증가
"""

from __future__ import annotations

import asyncio
import base64
import logging
import time
from datetime import datetime, timezone
from pathlib import Path

from vnrps.image.comfyui_adapter import ComfyUIAdapter
from vnrps.llm.claude_adapter import attach_cache_control_to_last
from vnrps.llm.main_adapter import LLMAdapter
from vnrps.llm.refusal import check_refusal
from vnrps.memory.manager import MemoryManager
from vnrps.parser.meta_tags import parse_meta_tags, strip_all_meta_tags
from vnrps.story.loader import StoryLoader
from vnrps.schemas.sse import (
    AudioFragmentPayload,
    ErrorPayload,
    SceneImagePayload,
    SuggestionsPayload,
    TextChunkPayload,
    TokenUsagePayload,
    TurnCompletePayload,
    TurnPausedPayload,
    TurnStartedPayload,
    RefusalDetectedPayload,
)
from vnrps.sse.emitter import SSEEmitter
from vnrps.tts.dispatcher import TTSDispatcher

logger = logging.getLogger(__name__)


# ── 시스템 프롬프트 빌더 (모듈 레벨, Orchestrator + RegenManager 공유) ──
#
# 11단계-B 후속 (v0.2.12): 캐시 일관성 보장을 위해 정적/동적 분리 빌더를
# 모듈 레벨 함수로 추출. Orchestrator와 RegenManager가 동일 함수를 호출하면
# 정적 prefix 본문이 글자 단위로 100% 동일하여 Claude cache_control 키가 일치
# → 캐시 적중 가능. 한 글자라도 다르면 새 캐시 키가 발생하여 적중 실패.
#
# Read-only 의존성만 받는다 (story_loader는 load_persona / load_worldbuilding 호출,
# 부수효과 없음).

def build_static_prefix_blocks(
    story_loader: StoryLoader,
    story_id: str,
) -> list[dict]:
    """정적 prefix content block 배열. 캐시 적중 대상 (SoT §8.1, v0.2.13).

    단일 블록 반환: [1] Persona (NSFW + Hard Limits + 라나 페르소나 + 메타 태그 가이드 통합).

    Output Order는 v0.2.13에서 동적 suffix로 이동 (사용자 결정 옵션 B). image/suggestions
    토글 변화 시 캐시 무효화 회피 + LLM "방금 본 지시" 효과로 출력 형식 준수도 향상.

    Claude Opus 4.7 최소 캐시 블록 크기 = 4096 tokens. PERSONA.md 전문 + 메타 태그 가이드는
    일반적으로 4096 토큰을 충분히 상회. claude_adapter._warn_if_cache_underflow가 매 호출
    자동 점검 → 4096 미달 시 logger.warning.
    """
    blocks: list[dict] = []

    # [1] Persona (SoT §8.1의 [1] NSFW + [2] Persona + 메타 태그 가이드 통합 블록).
    persona = story_loader.load_persona(story_id)
    if not persona:
        logger.warning("persona 본문 비어있음 — fallback 사용 (story_id=%s)", story_id)
    else:
        logger.debug("persona loaded: %d chars (story_id=%s)", len(persona), story_id)
    persona_text = f"[1] Persona\n{persona}" if persona else "[1] Persona\n(페르소나 로드 예정)"
    blocks.append({"type": "text", "text": persona_text})

    return blocks


def build_dynamic_suffix_blocks(
    story_loader: StoryLoader,
    story_id: str,
    memory_ctx: dict,
    current_turn_id: int,
    image_enabled: bool,
    suggestions_enabled: bool,
) -> list[dict]:
    """동적 suffix content block 배열. 매 턴 변동, cache 마커 X (SoT §8.1, v0.2.13).

    순서: [4] Relations/Goals → [5] Worldbuilding → [6] Long-term →
    [7] Short-term → [8] User Note → [9] Time Meta → [10] Output Order.

    v0.2.13: Output Order가 정적 prefix → 동적 suffix 마지막으로 이동 (사용자 결정 옵션 B).
    LLM "방금 본 지시" 효과로 출력 형식 준수도 향상 부가 효과.
    """
    blocks: list[dict] = []

    # [4] Relations / Goals
    relations = memory_ctx.get("relations", [])
    goals = memory_ctx.get("goals", [])
    blocks.append({"type": "text", "text": f"[4] Relations / Goals\n{relations}\n{goals}"})

    # [5] 세계관 (정적이지만 SoT §8.1 순서상 동적 영역에 위치)
    # NOTE: Phase 2에서 SoT 순서 재검토 시 정적 prefix로 이동 가능
    worldbuilding = story_loader.load_worldbuilding(story_id)
    if worldbuilding:
        blocks.append({"type": "text", "text": f"[5] Worldbuilding\n{worldbuilding}"})

    # [6] Long-term 검색 결과
    long_term = memory_ctx.get("long_term", [])
    if long_term:
        lt_text = "\n".join(
            f"[과거 사건] {e.get('title', '')}: {e.get('summary', '')}"
            for e in long_term
        )
        blocks.append({"type": "text", "text": f"[6] Long-term Memory\n{lt_text}"})

    # [7] Short-term Memory (slot_type별 turn_window + daily_summary, v0.2.10)
    short_term = memory_ctx.get("short_term", [])
    if short_term:
        st_text = "\n".join(
            f"[직전 씬] {e.get('title', '')}: {e.get('summary', '')}"
            for e in short_term
        )
        blocks.append({"type": "text", "text": f"[7] Short-term Memory\n{st_text}"})

    # [8] User Note
    blocks.append({"type": "text", "text": "[8] User Note\n(유저 노트 로드 예정)"})

    # [9] Time Meta
    blocks.append({"type": "text", "text": f"[9] Time Meta\n현재 글로벌 턴 ID: {current_turn_id}"})

    # [10] Output Order (강력 통제, v0.2.13에서 정적 → 동적 이동).
    # 응답 직전 노출하여 LLM "방금 본 지시" 효과 + image/suggestions 토글 변화 시 캐시 무효화 회피.
    output_order = "[10] Output Order\n"
    output_order += "1. First: [CREATE_IMG: ...]\n" if image_enabled else ""
    output_order += "2. Then: Full scene response (narration + dialogue) — write with FULL natural length\n"
    output_order += "3. Last: [SUGGESTIONS: ...]" if suggestions_enabled else ""
    blocks.append({"type": "text", "text": output_order})

    return blocks


class Orchestrator:
    def __init__(
        self,
        turns_repo,
        regen_repo,
        sessions_repo,
        memory_manager: MemoryManager,
        llm_adapter: LLMAdapter,
        tts_dispatcher: TTSDispatcher,
        image_adapter: ComfyUIAdapter,
        story_loader: StoryLoader,
        settings,
    ) -> None:
        self._turns = turns_repo
        self._regen = regen_repo
        self._sessions = sessions_repo
        self._memory = memory_manager
        self._llm = llm_adapter
        self._tts = tts_dispatcher
        self._image = image_adapter
        self._story = story_loader
        self._settings = settings

    async def process_turn(
        self,
        emitter: SSEEmitter,
        session_id: str,
        story_id: str,
        user_id: str,
        user_input: str,
        voice_mode: str,
        image_enabled: bool,
        suggestions_enabled: bool,
        active_provider: str,
        debug_enabled: bool,
    ) -> None:
        """메인 턴 처리 파이프라인. emitter에 SSE 이벤트를 적재한다."""
        started_at = datetime.now(timezone.utc)
        t0 = time.monotonic()

        # ── 1. Regen cleanup (§5.1.6) ──
        current_turn_id = await self._turns.get_current_turn_id(session_id)
        if current_turn_id >= 0:
            has_candidates = await self._regen.has_active_candidates(current_turn_id)
            if has_candidates:
                await self._regen.cleanup_after_turn_advance(current_turn_id)

        # ── 2. turn_id 할당 + turn_started 송출 ──
        new_turn_id = current_turn_id + 1
        await emitter.emit_turn_started(
            TurnStartedPayload(
                turn_id=new_turn_id,
                input_received_at=started_at,
                active_provider=active_provider,
            )
        )

        # ── 3. Working Context 조립 ──
        working_window = self._settings.memory.working_context_window
        working_context = await self._turns.get_working_context(
            session_id, working_window
        )

        # ── 4. 메모리 4계층 조립 ──
        memory_ctx = await self._memory.build_memory_context(
            session_id=session_id,
            user_input=user_input,
            working_context=working_context,
        )

        # ── 5. 시스템 프롬프트 9단계 조립 (§8) ──
        # 11단계-B (v0.2.12): 정적 prefix + 동적 suffix를 분리한 content block 배열.
        # Claude 호출 시 정적 prefix 마지막 블록에 cache_control: ephemeral 1h 부착
        # → 캐시 적중 시 입력 비용 최대 90% 절감 (Anthropic 공식 docs).
        # Gemini는 main_adapter._blocks_to_string으로 단일 문자열 변환됨.
        static_blocks = build_static_prefix_blocks(
            story_loader=self._story,
            story_id=story_id,
        )
        dynamic_blocks = build_dynamic_suffix_blocks(
            story_loader=self._story,
            story_id=story_id,
            memory_ctx=memory_ctx,
            current_turn_id=new_turn_id,
            image_enabled=image_enabled,
            suggestions_enabled=suggestions_enabled,
        )
        # 정적 prefix 마지막 블록에 cache_control 마커 부착 (deepcopy 반환)
        cached_prefix = attach_cache_control_to_last(static_blocks)
        system_blocks: list[dict] = cached_prefix + dynamic_blocks

        messages = self._build_messages(working_context, user_input)

        # ── 6. LLM 스트리밍 호출 + text_chunk 수집 ──
        full_response = ""
        chunk_index = 0
        refusal_retry_count = 0
        max_retries = self._settings.llm.retry_on_refusal

        while True:
            full_response = ""
            chunk_index = 0

            async for chunk_text in self._llm.stream_response(
                system_prompt=system_blocks,
                messages=messages,
                provider=active_provider,
                temperature=self._settings.llm.claude.temperature
                if active_provider == "claude"
                else self._settings.llm.gemini.temperature,
                max_tokens=self._settings.llm.claude.max_tokens,
            ):
                full_response += chunk_text

                # 거부 감지: 첫 200자 누적 시점에 1회 체크
                if len(full_response) <= 200 + len(chunk_text) and len(full_response) >= 50:
                    refusal = check_refusal(full_response)
                    if refusal.is_refusal:
                        user_action = refusal_retry_count >= max_retries
                        await emitter.emit_refusal_detected(
                            RefusalDetectedPayload(
                                retry_count=refusal_retry_count,
                                detected_pattern=refusal.pattern or "",
                                raw_excerpt=refusal.excerpt or "",
                                user_action_required=user_action,
                            )
                        )
                        if user_action:
                            await emitter.emit_turn_paused(
                                TurnPausedPayload(
                                    turn_id=new_turn_id,
                                    reason="refusal_max_retry",
                                    options=["retry", "switch_to_gemini", "skip"],
                                    paused_at=datetime.now(timezone.utc),
                                )
                            )
                            return
                        refusal_retry_count += 1
                        break  # retry: 내부 while 재진입
            else:
                break  # for-else: 정상 완료 → while 탈출

        # ── 7. Meta-tag 파싱 ──
        parsed = parse_meta_tags(full_response)
        cleaned_text = parsed.cleaned_text
        cleaned_for_db = strip_all_meta_tags(full_response)

        # text_chunk SSE 송출 (메타 태그 제거 후)
        is_first_visible = True
        text_chunks = self._split_text_for_streaming(cleaned_text)
        for text_piece in text_chunks:
            await emitter.emit_text_chunk(
                TextChunkPayload(
                    text=text_piece,
                    index=chunk_index,
                    is_first_visible=is_first_visible,
                )
            )
            is_first_visible = False
            chunk_index += 1

        # ── 8. ComfyUI 비동기 이미지 생성 ──
        image_tasks: list[asyncio.Task] = []
        if image_enabled and parsed.create_img_prompts:
            for prompt in parsed.create_img_prompts:
                task = asyncio.create_task(self._generate_and_emit_image(
                    emitter, prompt, new_turn_id, session_id,
                    story_id=story_id,
                    user_id=user_id,
                    placeholder_index=parsed.create_img_prompts.index(prompt),
                ))
                image_tasks.append(task)

        # ── 9. TTS 호출 ──
        tts_task = asyncio.create_task(
            self._synthesize_and_emit_audio(emitter, cleaned_for_db, voice_mode)
        )

        # ── 10. Suggestions SSE 송출 ──
        if suggestions_enabled and parsed.suggestions:
            await emitter.emit_suggestions(
                SuggestionsPayload(items=parsed.suggestions)
            )

        # ── 11. TTS + Image 완료 대기 ──
        await tts_task
        if image_tasks:
            await asyncio.gather(*image_tasks, return_exceptions=True)

        # ── 12. turns 테이블 INSERT ──
        last_turn = await self._turns.get(session_id, current_turn_id) if current_turn_id >= 0 else None
        day = last_turn["day"] if last_turn else 1
        time_of_day = last_turn["time_of_day"] if last_turn else "오후"

        await self._turns.add(
            session_id=session_id,
            user_input=user_input,
            assistant_response=cleaned_for_db,
            assistant_response_raw=full_response,
            day=day,
            time_of_day=time_of_day,
            active_provider=active_provider,
        )
        await self._sessions.increment_turn_count(session_id)

        # ── 12.5. 메모리 트리거 (ARCHITECTURE §3.4.1 / API_SPEC §6.3.7) ──
        # turn_window(5턴 임계) + daily_summary([TIME_ADVANCE: day]) 평가.
        # 트레이드오프: 직렬 await(평균 5턴당 1회 Gemma 호출 비용 발생)이지만
        # 다음 줄의 maybe_auto_revert가 trigger_result를 필요로 하므로
        # asyncio.create_task fire-and-forget 불가.
        trigger_result = await self._memory.on_turn_complete(
            session_id=session_id,
            turn_id=new_turn_id,
            day=day,
            time_advance=parsed.time_advance,
            emitter=emitter,
        )

        # ── 12.6. scope=scene 자동 복귀 (ARCHITECTURE §4.6.1 / API_SPEC §5.8.2) ──
        # scope=permanent 상태에서는 내부에서 no-op.
        await self._llm.maybe_auto_revert(
            time_advance=parsed.time_advance,
            last_window_just_created=trigger_result.get("turn_window_created", False),
            current_day=day,
        )

        # ── 13. token_usage (debug 모드만) ──
        # 11단계-B (v0.2.12): cache_read_tokens / cache_creation_tokens 추가.
        # Gemini 호출 시에는 cache_* 키가 last_usage에 없으므로 .get(default=0) 안전.
        if debug_enabled:
            usage = self._llm.last_usage or {}
            await emitter.emit_token_usage(
                TokenUsagePayload(
                    input_tokens=usage.get("input_tokens", 0),
                    output_tokens=usage.get("output_tokens", 0),
                    model=self._settings.llm.claude.model
                    if active_provider == "claude"
                    else self._settings.llm.gemini.model,
                    cost_usd=0.0,
                    cache_read_tokens=usage.get("cache_read_tokens", 0),
                    cache_creation_tokens=usage.get("cache_creation_tokens", 0),
                )
            )

        # ── 14. turn_complete ──
        duration_ms = int((time.monotonic() - t0) * 1000)
        await emitter.emit_turn_complete(
            TurnCompletePayload(
                turn_id=new_turn_id,
                duration_ms=duration_ms,
                completed_at=datetime.now(timezone.utc),
                events_emitted=emitter.event_counts,
            )
        )

    # ── 시스템 프롬프트 조립 (§8.1) ──
    #
    # 11단계-B 후속 (v0.2.12): 정적/동적 분리 빌더는 모듈 레벨 함수
    # `build_static_prefix_blocks` / `build_dynamic_suffix_blocks`로 이동.
    # Orchestrator + RegenManager가 동일 빌더를 공유하여 캐시 일관성 보장.
    # 자세한 SoT §8.1 구성·캐시 정책은 모듈 docstring 및 빌더 함수 docstring 참조.

    def _build_messages(
        self, working_context: list[dict], user_input: str
    ) -> list[dict]:
        """§8.2 Messages 배열 조립."""
        messages: list[dict] = []
        for turn in working_context:
            messages.append({"role": "user", "content": turn["user_input"]})
            messages.append(
                {"role": "assistant", "content": turn["assistant_response"]}
            )
        messages.append({"role": "user", "content": user_input})
        return messages

    # ── 비동기 헬퍼 ──

    async def _generate_and_emit_image(
        self,
        emitter: SSEEmitter,
        prompt: str,
        turn_id: int,
        session_id: str,
        story_id: str,
        user_id: str,
        placeholder_index: int = 0,
    ) -> None:
        try:
            result = await self._image.generate(prompt)

            # ── 디스크 저장 (3-3a-1): GET /scene/image/{turn_id} 404 + 새로고침 복원용 ──
            # 경로 패턴은 backend/vnrps/api/turn.py:_resolve_scene_cache와 동일.
            # 저장 실패는 SSE emit을 막지 않음 (b64는 이미 전달 예정).
            try:
                db_path = Path(
                    self._settings.db.sqlite_path_template.format(
                        story=story_id, user=user_id, session=session_id
                    )
                )
                scene_cache_dir = db_path.parent / "scene_cache"
                scene_cache_dir.mkdir(parents=True, exist_ok=True)
                image_path = scene_cache_dir / f"{turn_id}.png"
                image_path.write_bytes(base64.b64decode(result.image_b64))
            except Exception as save_exc:
                logger.warning("scene image save failed: %s", save_exc)

            await emitter.emit_scene_image(
                SceneImagePayload(
                    image_b64=result.image_b64,
                    image_url=f"/scene/image/{turn_id}",
                    prompt=result.prompt,
                    format=result.format,
                    width=result.width,
                    height=result.height,
                    placeholder_index=placeholder_index,
                )
            )
        except Exception as exc:
            await emitter.emit_error(
                ErrorPayload(
                    stage="image_call",
                    code="COMFYUI_ERROR",
                    message=str(exc),
                    fatal=False,
                    fallback_applied="no_image",
                )
            )

    async def _synthesize_and_emit_audio(
        self,
        emitter: SSEEmitter,
        text: str,
        voice_mode: str,
    ) -> None:
        try:
            async for fragment in self._tts.synthesize(text, voice_mode):
                await emitter.emit_audio_fragment(
                    AudioFragmentPayload(
                        audio_b64=fragment.audio_b64,
                        index=fragment.index,
                        sentence=fragment.sentence,
                        format=fragment.format,
                        sample_rate=fragment.sample_rate,
                        duration_ms=fragment.duration_ms,
                    )
                )
        except Exception as exc:
            await emitter.emit_error(
                ErrorPayload(
                    stage="tts_call",
                    code="TTS_ENDPOINT_DOWN",
                    message=str(exc),
                    fatal=False,
                    fallback_applied="text_only",
                )
            )

    @staticmethod
    def _split_text_for_streaming(text: str) -> list[str]:
        """청크 분할. 줄바꿈 기준으로 자연스럽게 분할."""
        lines = text.split("\n")
        chunks: list[str] = []
        for line in lines:
            chunks.append(line + "\n")
        if chunks and chunks[-1] == "\n":
            chunks.pop()
        return chunks if chunks else [text]
