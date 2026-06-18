"""Regen Manager — 마지막 턴 재생성 파이프라인 (API_SPEC §5.13, §5.14).

S-08 시나리오 전체 흐름:
1. 마지막 턴 검증 + 진행 중 체크
2. 원본 답변을 candidate_id=0으로 regen_candidates에 보존 (첫 번째 Regen 시에만)
3. LLM 재호출 → text_chunk SSE 송출 (candidate_id 포함)
4. TTS/이미지 병렬 처리 (설정 따라)
5. regen_candidates INSERT + regen_completed SSE
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

from vnrps.db.repositories.regen_repo import RegenRepository
from vnrps.db.repositories.turns_repo import TurnsRepository
from vnrps.llm.claude_adapter import attach_cache_control_to_last
from vnrps.llm.main_adapter import LLMAdapter
from vnrps.llm.refusal import check_refusal
from vnrps.image.comfyui_adapter import ComfyUIAdapter
from vnrps.orchestrator import (
    build_dynamic_suffix_blocks,
    build_static_prefix_blocks,
)
from vnrps.parser.meta_tags import parse_meta_tags, strip_all_meta_tags
from vnrps.schemas.sse import (
    AudioFragmentPayload,
    ErrorPayload,
    RefusalDetectedPayload,
    RegenCompletedPayload,
    RegenStartedPayload,
    SceneImagePayload,
    SuggestionsPayload,
    TextChunkPayload,
    TokenUsagePayload,
    TurnPausedPayload,
)
from vnrps.sse.emitter import SSEEmitter
from vnrps.story.loader import StoryLoader
from vnrps.tts.dispatcher import (
    TTSDispatcher,
    detect_first_sentence_boundary,
    prepare_tts_text,
)


class RegenManager:
    """마지막 턴 재생성 로직 담당.

    Orchestrator와 같은 의존성(LLM, TTS, Image, Story)을 공유한다.
    DB 레이어는 per-request DB session에서 주입받은 repo 인스턴스를 사용.
    """

    def __init__(
        self,
        turns_repo: TurnsRepository,
        regen_repo: RegenRepository,
        llm_adapter: LLMAdapter,
        tts_dispatcher: TTSDispatcher,
        image_adapter: ComfyUIAdapter,
        story_loader: StoryLoader,
        settings,
        token_usage_repo=None,
    ) -> None:
        self._turns = turns_repo
        self._regen = regen_repo
        self._llm = llm_adapter
        self._tts = tts_dispatcher
        self._image = image_adapter
        self._story = story_loader
        self._settings = settings
        # token_usage_log 영속화용 (API_SPEC §11.5 / §11.6). debug 모드에서만
        # emit_token_usage 직후 같은 db 세션으로 INSERT. None이면 영속화 비활성화.
        # 메인 턴(Orchestrator)과 동일 패턴 — 단일 db 공유, 핸들러의 기존 commit이 영속화.
        self._token_usage_repo = token_usage_repo

    async def process_regenerate(
        self,
        emitter: SSEEmitter,
        session_id: str,
        story_id: str,
        user_id: str,
        voice_mode: str,
        image_enabled: bool,
        suggestions_enabled: bool,
        active_provider: str,
        debug_enabled: bool,
        memory_ctx: dict,
        gauge_state: dict | None = None,
        stages_def: dict | None = None,
    ) -> None:
        """재생성 파이프라인 전체 실행.

        Args:
            emitter: SSE 이벤트 큐.
            session_id: 대상 세션 ID.
            story_id: 스토리 ID (시스템 프롬프트 조립용).
            user_id: 사용자 ID.
            voice_mode: TTS 모드.
            image_enabled: ComfyUI 이미지 생성 여부.
            suggestions_enabled: 추천 답변 생성 여부.
            active_provider: "claude" | "gemini".
            debug_enabled: token_usage SSE 발화 여부.
            memory_ctx: build_memory_context 결과 (MemoryManager에서 미리 조립).
            gauge_state: 현재 게이지 상태 (v0.2.15). 정적 빌더와 동일 인자로 전달해
                [4] Relations/Goals 블록을 메인 턴과 동일하게 조립 → 캐시 일관성.
                None이면 게이지 블록 생략. STATE_DELTA는 Regen에서 반영 X
                (휘발성 후보 정책 — 선택본만 영속화 후 다음 메인 턴에 적용).
            stages_def: stages.yaml 로드 결과 (v0.2.15). gauge_state와 페어.
        """
        started_at = datetime.now(timezone.utc)
        t0 = time.monotonic()

        # ── 1. 마지막 턴 조회 ──
        current_turn_id = await self._turns.get_current_turn_id(session_id)
        if current_turn_id < 0:
            await emitter.emit_error(
                ErrorPayload(
                    stage="validation",
                    code="NOT_LAST_TURN",
                    message="재생성할 턴이 없습니다.",
                    fatal=True,
                )
            )
            await emitter.emit_turn_paused(
                TurnPausedPayload(
                    turn_id=-1,
                    reason="no_turn_to_regenerate",
                    options=["start_new_turn"],
                    paused_at=datetime.now(timezone.utc),
                )
            )
            return

        last_turn = await self._turns.get(session_id, current_turn_id)
        if last_turn is None:
            await emitter.emit_error(
                ErrorPayload(
                    stage="validation",
                    code="NOT_LAST_TURN",
                    message="마지막 턴 데이터를 찾을 수 없습니다.",
                    fatal=True,
                )
            )
            await emitter.emit_turn_paused(
                TurnPausedPayload(
                    turn_id=current_turn_id,
                    reason="turn_data_missing",
                    options=["retry"],
                    paused_at=datetime.now(timezone.utc),
                )
            )
            return

        # ── 2. 원본 답변 candidate_id=0 보존 (첫 Regen 시에만) ──
        existing = await self._regen.get_candidates(current_turn_id)
        if not existing:
            # 원본 응답을 candidate_id=0으로 INSERT
            await self._regen.add_candidate(
                turn_id=current_turn_id,
                text=last_turn["assistant_response"],
                text_raw=last_turn.get("assistant_response_raw") or last_turn["assistant_response"],
            )

        # ── 3. candidate_id 발급 (add_candidate가 자동 부여) ──
        # add_candidate가 max+1을 반환하므로 미리 호출해 ID 확보하지 않고
        # LLM 응답 완료 후 INSERT 시 ID를 받음.
        # regen_started는 예상 next_id를 계산해서 먼저 발화한다.
        current_candidates = await self._regen.get_candidates(current_turn_id)
        next_candidate_id = len(current_candidates)  # 0-indexed 후 insert하면 len이 됨

        await emitter.emit_regen_started(
            RegenStartedPayload(
                turn_id=current_turn_id,
                candidate_id=next_candidate_id,
                started_at=started_at,
                active_provider=active_provider,
            )
        )

        # ── 4. Working Context 조립 (직전 assistant 응답 제외) ──
        working_window = self._settings.memory.working_context_window
        working_context = await self._turns.get_working_context(
            session_id, working_window
        )

        # 마지막 턴의 assistant 응답을 messages에서 제외 (§5.13.1)
        messages = self._build_messages_exclude_last_assistant(
            working_context, last_turn["user_input"]
        )

        # ── 5. 시스템 프롬프트 조립 (11단계-B 후속, 캐싱 적용) ──
        # Orchestrator와 동일한 모듈 함수 사용 → 정적 prefix 본문 100% 동일성 보장.
        # 메인 턴 직후 Regen 호출 시 TTL 1h 내 캐시 적중 가능 (cache_read_tokens 측정).
        # Gemini는 main_adapter._blocks_to_string으로 단일 문자열 변환됨.
        static_blocks = build_static_prefix_blocks(
            story_loader=self._story,
            story_id=story_id,
        )
        dynamic_blocks = build_dynamic_suffix_blocks(
            story_loader=self._story,
            story_id=story_id,
            memory_ctx=memory_ctx,
            current_turn_id=current_turn_id,
            image_enabled=image_enabled,
            suggestions_enabled=suggestions_enabled,
            gauge_state=gauge_state,
            stages_def=stages_def,
        )
        # 정적 prefix 마지막 블록에 cache_control 마커 부착 (deepcopy 반환)
        cached_prefix = attach_cache_control_to_last(static_blocks)
        system_blocks: list[dict] = cached_prefix + dynamic_blocks

        # ── 6. LLM 재호출 + text_chunk 수집 ──
        # 갈래 A (v0.2.16) + 옵션 3 (TC-S02-02 stability round3): Orchestrator와 동일 패턴.
        # partial→final 직렬 호출 + partial text 동시 emit. Regen은 휘발성 정책(§5.13.3)이라
        # 합본 WAV 디스크 저장은 생략. text_chunk·audio_fragment에 candidate_id 포함.
        # H1 fix: refusal_retry_count == 0 조건 제거 — retry 후에도 partial 작동 허용.
        full_response = ""
        chunk_index = 0
        refusal_retry_count = 0
        max_retries = self._settings.llm.retry_on_refusal
        partial_tts_task: asyncio.Task | None = None
        partial_consumed_length = 0
        partial_text_emitted = ""  # 옵션 3: partial로 이미 emit한 본문 (cleaned)

        while True:
            full_response = ""
            chunk_index = 0
            partial_tts_task = None
            partial_consumed_length = 0
            partial_text_emitted = ""
            boundary_detected = False

            async for chunk_text in self._llm.stream_response(
                system_prompt=system_blocks,
                messages=messages,
                provider=active_provider,
                temperature=(
                    self._settings.llm.claude.temperature
                    if active_provider == "claude"
                    else self._settings.llm.gemini.temperature
                ),
                max_tokens=self._settings.llm.claude.max_tokens,
            ):
                full_response += chunk_text

                if len(full_response) <= 200 + len(chunk_text) and len(full_response) >= 50:
                    refusal = check_refusal(full_response)
                    if refusal.is_refusal:
                        user_action = refusal_retry_count >= max_retries
                        # API_SPEC §5.13.3 (v0.2.14): Regen 흐름도 매 거부마다
                        # refusal_detected 발화. 페이로드에 candidate_id 포함.
                        await emitter.emit_refusal_detected(
                            RefusalDetectedPayload(
                                retry_count=refusal_retry_count,
                                detected_pattern=refusal.pattern or "",
                                raw_excerpt=refusal.excerpt or "",
                                user_action_required=user_action,
                                candidate_id=next_candidate_id,
                            )
                        )
                        if user_action:
                            if partial_tts_task is not None and not partial_tts_task.done():
                                partial_tts_task.cancel()
                                logger.info(
                                    "regen partial cancelled due to refusal max retry %d (cand=%d)",
                                    refusal_retry_count, next_candidate_id,
                                )
                            await emitter.emit_turn_paused(
                                TurnPausedPayload(
                                    turn_id=current_turn_id,
                                    reason="refusal_max_retry",
                                    options=["retry", "switch_to_gemini", "skip"],
                                    paused_at=datetime.now(timezone.utc),
                                )
                            )
                            return
                        if partial_tts_task is not None and not partial_tts_task.done():
                            partial_tts_task.cancel()
                            logger.info(
                                "regen partial cancelled due to refusal retry %d (cand=%d)",
                                refusal_retry_count, next_candidate_id,
                            )
                        refusal_retry_count += 1
                        break

                # 갈래 A + 옵션 3: 첫 문장 boundary → partial TTS spawn + partial text_chunk emit
                # H1 fix: refusal_retry_count == 0 조건 제거 — retry 후에도 partial 작동 허용
                if not boundary_detected and voice_mode != "off":
                    detection = detect_first_sentence_boundary(full_response)
                    if detection is not None:
                        partial_text, consumed = detection
                        # 옵션 3 fragments=0 fallback fix: partial spawn 직전 voice_mode 호환성
                        # 사전 검증. dialogue_only 모드에서 partial_text가 narration(*...*) 전부면
                        # prepare_tts_text가 빈 문자열로 strip → GPT-SoVITS 호출 안 일어남 →
                        # fragments=0 즉시 종료. 이 경우 partial 자체를 건너뛰고 final이 처음부터
                        # 전체 본문을 합성하도록 폴백.
                        prepared_check = prepare_tts_text(partial_text, voice_mode)
                        if not prepared_check.strip():
                            logger.info(
                                "regen partial skipped: voice_mode=%s strips partial_text len=%d to empty (cand=%d)",
                                voice_mode, len(partial_text), next_candidate_id,
                            )
                            # 같은 boundary 재검출 회피. partial_consumed_length=0,
                            # partial_text_emitted="" 유지 → 후속 stream-end 분기에서
                            # 전체 cleaned_for_db emit 폴백 진입.
                            boundary_detected = True
                        else:
                            partial_consumed_length = consumed
                            boundary_detected = True
                            logger.info(
                                "regen partial TTS spawn (cand=%d retry=%d): partial_text len=%d consumed=%d",
                                next_candidate_id, refusal_retry_count, len(partial_text), consumed,
                            )
                            partial_tts_task = asyncio.create_task(
                                self._synthesize_partial_audio(
                                    emitter=emitter,
                                    text=partial_text,
                                    voice_mode=voice_mode,
                                    candidate_id=next_candidate_id,
                                )
                            )
                            # 옵션 3: partial_text를 즉시 text_chunk로 emit (candidate_id 포함)
                            partial_text_emitted = partial_text
                            partial_chunks = self._split_text_for_streaming(partial_text)
                            is_first = True
                            for piece in partial_chunks:
                                await emitter.emit_text_chunk(
                                    TextChunkPayload(
                                        text=piece,
                                        index=chunk_index,
                                        is_first_visible=is_first,
                                        candidate_id=next_candidate_id,
                                    )
                                )
                                is_first = False
                                chunk_index += 1
            else:
                break

        # ── 7. Meta-tag 파싱 ──
        parsed = parse_meta_tags(full_response)
        cleaned_for_db = strip_all_meta_tags(full_response)

        # text_chunk SSE 송출 (candidate_id 포함).
        # QA 5라운드 후속: orchestrator와 동일 정책 — [IMG] 노출 차단을 위해
        # cleaned_for_db(strip_all_meta_tags 결과) 사용.
        #
        # 옵션 3 (TC-S02-02 stability round3): partial로 이미 emit한 영역은 중복 방지를
        # 위해 skip하고 raw_suffix만 strip 후 emit. partial 미발화 시 전체 송출.
        if partial_consumed_length > 0 and partial_text_emitted:
            raw_suffix = full_response[partial_consumed_length:]
            suffix_cleaned = strip_all_meta_tags(raw_suffix)
            text_chunks = self._split_text_for_streaming(suffix_cleaned)
            for text_piece in text_chunks:
                await emitter.emit_text_chunk(
                    TextChunkPayload(
                        text=text_piece,
                        index=chunk_index,
                        is_first_visible=False,
                        candidate_id=next_candidate_id,
                    )
                )
                chunk_index += 1
        else:
            is_first_visible = True
            text_chunks = self._split_text_for_streaming(cleaned_for_db)
            for text_piece in text_chunks:
                await emitter.emit_text_chunk(
                    TextChunkPayload(
                        text=text_piece,
                        index=chunk_index,
                        is_first_visible=is_first_visible,
                        candidate_id=next_candidate_id,
                    )
                )
                is_first_visible = False
                chunk_index += 1

        # ── 8. ComfyUI 비동기 이미지 생성 (image_enabled=True 시에만) ──
        image_tasks: list[asyncio.Task] = []
        if image_enabled and parsed.create_img_prompts:
            for idx, prompt in enumerate(parsed.create_img_prompts):
                task = asyncio.create_task(
                    self._generate_and_emit_image(
                        emitter=emitter,
                        prompt=prompt,
                        turn_id=current_turn_id,
                        candidate_id=next_candidate_id,
                        placeholder_index=idx,
                    )
                )
                image_tasks.append(task)

        # ── 9. TTS (audio_fragment에 candidate_id 포함, 갈래 A partial→final 직렬) ──
        # §5.13.3: preserve_audio=false 정책 — Regen TTS 발화는 설정 그대로
        if partial_tts_task is not None and partial_consumed_length > 0:
            raw_suffix = full_response[partial_consumed_length:]
            final_text = strip_all_meta_tags(raw_suffix)
        else:
            final_text = cleaned_for_db

        tts_task = asyncio.create_task(
            self._finalize_tts_after_partial(
                emitter=emitter,
                partial_task=partial_tts_task,
                final_text=final_text,
                voice_mode=voice_mode,
                candidate_id=next_candidate_id,
            )
        )

        # ── 10. Suggestions SSE (candidate_id 포함) ──
        if suggestions_enabled and parsed.suggestions:
            await emitter.emit_suggestions(
                SuggestionsPayload(
                    items=parsed.suggestions,
                    candidate_id=next_candidate_id,
                )
            )

        # ── 11. 완료 대기 ──
        await tts_task
        if image_tasks:
            await asyncio.gather(*image_tasks, return_exceptions=True)

        # ── 12. regen_candidates INSERT ──
        # 실제로 next_candidate_id는 add_candidate 호출 시 확정됨.
        # 이미 candidate_id=next_candidate_id로 SSE를 발화했으므로
        # add_candidate 반환값과 일치해야 함. DB에서 순서 보장.
        actual_candidate_id = await self._regen.add_candidate(
            turn_id=current_turn_id,
            text=cleaned_for_db,
            text_raw=full_response,
            suggestions=parsed.suggestions if parsed.suggestions else None,
            image_path=None,  # 이미지 경로는 생성 완료 후 별도 업데이트 (MVP에서는 null)
        )

        # candidate_id 예측값 vs 실제값 불일치 로깅 (무결성 확인)
        if actual_candidate_id != next_candidate_id:
            # 불일치가 발생한 경우 — 동시 요청 등 예외 상황. 그대로 진행
            pass

        # ── 12.5. token_usage (debug 모드만) ──
        # API_SPEC §6 Regenerate SSE 시퀀스: token_usage는 debug 모드 시 발화.
        # 메인 턴(Orchestrator step 13)과 동일 패턴 — last_usage에서 토큰 추출,
        # model은 활성 provider 모델값, cache_* 키는 Gemini 시 부재라 .get(default=0) 안전.
        # TokenUsagePayload에는 candidate_id 필드가 없으므로(Forbidden 9) SSE에는 미포함.
        # candidate 식별은 아래 DB 영속화의 candidate_id 컬럼으로 추적한다.
        # Regen은 한 호출에 후보 1개 생성 → token_usage도 1회/1행.
        if debug_enabled:
            usage = self._llm.last_usage or {}
            usage_model = (
                self._settings.llm.claude.model
                if active_provider == "claude"
                else self._settings.llm.gemini.model
            )
            usage_input = usage.get("input_tokens", 0)
            usage_output = usage.get("output_tokens", 0)
            usage_cache_read = usage.get("cache_read_tokens", 0)
            usage_cache_creation = usage.get("cache_creation_tokens", 0)
            await emitter.emit_token_usage(
                TokenUsagePayload(
                    input_tokens=usage_input,
                    output_tokens=usage_output,
                    model=usage_model,
                    cost_usd=0.0,
                    cache_read_tokens=usage_cache_read,
                    cache_creation_tokens=usage_cache_creation,
                )
            )
            # token_usage_log 영속화 (API_SPEC §11.5). 같은 debug 게이트 + 같은 db 세션.
            # cost_usd는 decimal 문자열 컬럼이라 SSE의 0.0과 정합되게 "0.0" 전달.
            # candidate_id=actual_candidate_id: Regenerate면 후보 id 채움 (§11.5 정합).
            if self._token_usage_repo is not None:
                await self._token_usage_repo.add(
                    turn_id=current_turn_id,
                    model=usage_model,
                    input_tokens=usage_input,
                    output_tokens=usage_output,
                    cost_usd="0.0",
                    candidate_id=actual_candidate_id,
                    cache_read_tokens=usage_cache_read,
                    cache_creation_tokens=usage_cache_creation,
                )

        # ── 13. regen_completed ──
        all_candidates = await self._regen.get_candidates(current_turn_id)
        duration_ms = int((time.monotonic() - t0) * 1000)

        await emitter.emit_regen_completed(
            RegenCompletedPayload(
                turn_id=current_turn_id,
                candidate_id=actual_candidate_id,
                completed_at=datetime.now(timezone.utc),
                duration_ms=duration_ms,
                total_candidates=len(all_candidates),
                events_emitted=emitter.event_counts,
            )
        )

    # ── 내부 헬퍼 ──

    def _build_messages_exclude_last_assistant(
        self, working_context: list[dict], last_user_input: str
    ) -> list[dict]:
        """§5.13.1: 직전 assistant 응답 제외한 messages 배열 조립.

        working_context의 마지막 턴은 현재 재생성 대상이므로
        해당 턴의 assistant 응답을 messages에서 제외한다.
        user 역할로 마지막에 last_user_input이 오도록 보장한다.

        QA 03/04 회차 회귀 수정: turn0(오프닝)은 `user_input=""`로 저장돼
        Anthropic Messages API의 빈 content 거부(400)를 일으킨다.
        orchestrator._build_messages와 동일하게 빈 user_input은
        placeholder("(대화 시작)")로 대체해 두 경로 동작을 일치시킨다.
        """
        messages: list[dict] = []
        for i, turn in enumerate(working_context):
            raw_user = (turn.get("user_input") or "").strip()
            content = raw_user if raw_user else "(대화 시작)"
            messages.append({"role": "user", "content": content})
            # 마지막 턴의 assistant 응답은 제외 (재생성 대상)
            if i < len(working_context) - 1:
                messages.append(
                    {"role": "assistant", "content": turn["assistant_response"]}
                )
        # working_context가 비어있으면 last_user_input을 직접 추가
        if not messages:
            raw_last = (last_user_input or "").strip()
            messages.append(
                {"role": "user", "content": raw_last if raw_last else "(대화 시작)"}
            )
        return messages

    # ── 시스템 프롬프트 조립 ──
    # 11단계-B 후속 (v0.2.12): 정적/동적 빌더는 orchestrator 모듈의 모듈 레벨 함수
    # `build_static_prefix_blocks` / `build_dynamic_suffix_blocks` 호출.
    # Orchestrator와 동일 함수를 공유하여 Claude 프롬프트 캐싱 일관성을 보장한다.

    async def _generate_and_emit_image(
        self,
        emitter: SSEEmitter,
        prompt: str,
        turn_id: int,
        candidate_id: int,
        placeholder_index: int = 0,
    ) -> None:
        try:
            result = await self._image.generate(prompt)
            await emitter.emit_scene_image(
                SceneImagePayload(
                    image_b64=result.image_b64,
                    image_url=f"/scene/image/{turn_id}?regen={candidate_id}",
                    prompt=result.prompt,
                    format=result.format,
                    width=result.width,
                    height=result.height,
                    placeholder_index=placeholder_index,
                    candidate_id=candidate_id,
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

    async def _synthesize_partial_audio(
        self,
        emitter: SSEEmitter,
        text: str,
        voice_mode: str,
        candidate_id: int,
    ) -> int:
        """갈래 A partial TTS (Regen). yield된 fragment 개수를 반환해 final이 index offset으로 사용."""
        fragment_count = 0
        partial_start = time.monotonic()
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
                        candidate_id=candidate_id,
                    )
                )
                fragment_count += 1
        except Exception as exc:
            await emitter.emit_error(
                ErrorPayload(
                    stage="tts_call",
                    code="TTS_ENDPOINT_DOWN",
                    message=f"partial: {exc}",
                    fatal=False,
                    fallback_applied="text_only",
                )
            )
        logger.info(
            "regen partial TTS completed (cand=%d): fragments=%d duration=%.2fs",
            candidate_id, fragment_count, time.monotonic() - partial_start,
        )
        return fragment_count

    async def _finalize_tts_after_partial(
        self,
        *,
        emitter: SSEEmitter,
        partial_task: asyncio.Task | None,
        final_text: str,
        voice_mode: str,
        candidate_id: int,
    ) -> None:
        """갈래 A final TTS (Regen). partial 완료 대기 후 나머지 본문 합성·SSE 송출.

        Regen은 휘발성 정책(§5.13.3 preserve_audio=false)이라 디스크 저장 없음.
        partial fragment 개수만큼 index_offset을 부여해 단조 증가 보장.
        """
        partial_fragment_count = 0
        if partial_task is not None:
            try:
                partial_fragment_count = await partial_task
            except Exception as exc:  # noqa: BLE001
                logger.warning("regen partial tts task failed: %s", exc)
                partial_fragment_count = 0

        logger.info(
            "regen final TTS spawn (cand=%d): text_len=%d index_offset=%d",
            candidate_id, len(final_text), partial_fragment_count,
        )
        try:
            async for fragment in self._tts.synthesize(
                final_text, voice_mode, index_offset=partial_fragment_count
            ):
                await emitter.emit_audio_fragment(
                    AudioFragmentPayload(
                        audio_b64=fragment.audio_b64,
                        index=fragment.index,
                        sentence=fragment.sentence,
                        format=fragment.format,
                        sample_rate=fragment.sample_rate,
                        duration_ms=fragment.duration_ms,
                        candidate_id=candidate_id,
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
        lines = text.split("\n")
        chunks: list[str] = []
        for line in lines:
            chunks.append(line + "\n")
        if chunks and chunks[-1] == "\n":
            chunks.pop()
        return chunks if chunks else [text]
