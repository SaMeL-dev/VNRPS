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
import time
from datetime import datetime, timezone

from vnrps.image.comfyui_adapter import ComfyUIAdapter
from vnrps.llm.main_adapter import LLMAdapter
from vnrps.llm.refusal import check_refusal
from vnrps.memory.manager import MemoryManager
from vnrps.parser.meta_tags import parse_meta_tags, strip_all_meta_tags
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
from vnrps.story.loader import StoryLoader
from vnrps.tts.dispatcher import TTSDispatcher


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
        system_prompt = self._build_system_prompt(
            story_id=story_id,
            memory_ctx=memory_ctx,
            image_enabled=image_enabled,
            suggestions_enabled=suggestions_enabled,
            current_turn_id=new_turn_id,
        )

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
                system_prompt=system_prompt,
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

    def _build_system_prompt(
        self,
        story_id: str,
        memory_ctx: dict,
        image_enabled: bool,
        suggestions_enabled: bool,
        current_turn_id: int,
    ) -> str:
        """9단계 시스템 프롬프트 조립. 7단계에서 페르소나 로드 연결 예정."""
        sections: list[str] = []

        # [1] NSFW 컨텍스트 + Hard Limits (stub)
        sections.append("[1] NSFW Context + Hard Limits\n(페르소나 헤더에서 로드 예정)")

        # [2] 라나 페르소나 본문 (stub)
        persona = self._story.load_persona(story_id)
        if persona:
            sections.append(f"[2] Persona\n{persona}")
        else:
            sections.append("[2] Persona\n(페르소나 로드 예정)")

        # [3] Output Order
        output_order = "[3] Output Order\n"
        output_order += "1. First: [CREATE_IMG: ...]\n" if image_enabled else ""
        output_order += "2. Then: Full scene response (narration + dialogue)\n"
        output_order += "3. Last: [SUGGESTIONS: ...]" if suggestions_enabled else ""
        sections.append(output_order)

        # [4] Relations / Goals
        relations = memory_ctx.get("relations", [])
        goals = memory_ctx.get("goals", [])
        sections.append(f"[4] Relations / Goals\n{relations}\n{goals}")

        # [5] 세계관
        worldbuilding = self._story.load_worldbuilding(story_id)
        if worldbuilding:
            sections.append(f"[5] Worldbuilding\n{worldbuilding}")

        # [6] Long-term 검색 결과
        long_term = memory_ctx.get("long_term", [])
        if long_term:
            lt_text = "\n".join(
                f"[과거 사건] {e.get('title', '')}: {e.get('summary', '')}"
                for e in long_term
            )
            sections.append(f"[6] Long-term Memory\n{lt_text}")

        # [7] Short-term Memory
        short_term = memory_ctx.get("short_term", [])
        if short_term:
            st_text = "\n".join(
                f"[직전 씬] {e.get('title', '')}: {e.get('summary', '')}"
                for e in short_term
            )
            sections.append(f"[7] Short-term Memory\n{st_text}")

        # [8] 유저 노트 (stub)
        sections.append("[8] User Note\n(유저 노트 로드 예정)")

        # [9] 시간축 메타
        sections.append(f"[9] Time Meta\n현재 글로벌 턴 ID: {current_turn_id}")

        return "\n\n---\n\n".join(sections)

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
        placeholder_index: int = 0,
    ) -> None:
        try:
            result = await self._image.generate(prompt)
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
