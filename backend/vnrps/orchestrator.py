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
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from vnrps.image.comfyui_adapter import ComfyUIAdapter
from vnrps.llm.claude_adapter import attach_cache_control_to_last
from vnrps.llm.main_adapter import LLMAdapter
from vnrps.llm.refusal import check_refusal
from vnrps.memory.manager import MemoryManager
from vnrps.parser.meta_tags import parse_meta_tags, strip_all_meta_tags
from vnrps.story.loader import StoryLoader
from vnrps.tts.dispatcher import (
    TTSDispatcher,
    build_wav,
    detect_first_sentence_boundary,
    prepare_tts_text,
)
from vnrps.schemas.sse import (
    AudioFragmentPayload,
    DebugCapturePayload,
    ErrorPayload,
    MemoryUpdatedPayload,
    ParsedMetaTag,
    PromptSection,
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
    gauge_state: Optional[dict] = None,
    stages_def: Optional[dict] = None,
) -> list[dict]:
    """동적 suffix content block 배열. 매 턴 변동, cache 마커 X (SoT §8.1, v0.2.13).

    순서: [4] Relations/Goals → [5] Worldbuilding → [6] Long-term →
    [7] Short-term → [8] User Note → [9] Time Meta → [10] Output Order.

    v0.2.13: Output Order가 정적 prefix → 동적 suffix 마지막으로 이동 (사용자 결정 옵션 B).
    LLM "방금 본 지시" 효과로 출력 형식 준수도 향상 부가 효과.

    v0.2.15: [4] Relations/Goals 블록 확장 — 게이지 상태 + 현재 단계 허용/금지 +
    게이지 변동 트리거(stages.yaml preferences) 주입. [10] Output Order에
    Reasoning 5단계 + 메타 태그 5종 출력 순서 가이드 추가.

    Args:
        gauge_state: MemoryRepository.get_gauge_state 결과 (또는 시드 직후 값).
            None이면 [게이지 상태] 블록 생략. 형식: {affection, submission, stage}.
        stages_def: StoryLoader.load_stages 결과. None/빈 dict이면 단계 허용/금지·
            변동 트리거 블록 생략 (게이지 시스템 비활성 fallback).
    """
    blocks: list[dict] = []

    # [4] Relations / Goals (v0.2.15 — 게이지·단계 주입 확장, API_SPEC §8.1)
    relations = memory_ctx.get("relations", [])
    goals = memory_ctx.get("goals", [])
    section_4 = _build_relations_goals_block(
        relations=relations,
        goals=goals,
        gauge_state=gauge_state,
        stages_def=stages_def,
    )
    blocks.append({"type": "text", "text": section_4})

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
    # v0.2.15: Reasoning 5단계 + 메타 태그 5종 출력 순서 가이드 추가 (API_SPEC §8.1).
    # 응답 직전 노출하여 LLM "방금 본 지시" 효과 + image/suggestions 토글 변화 시 캐시 무효화 회피.
    blocks.append({"type": "text", "text": _build_output_order_block(
        image_enabled=image_enabled,
        suggestions_enabled=suggestions_enabled,
    )})

    return blocks


def _build_relations_goals_block(
    relations: list,
    goals: list,
    gauge_state: Optional[dict],
    stages_def: Optional[dict],
) -> str:
    """[4] Relations / Goals 블록 본문 조립 (v0.2.15).

    API_SPEC §8.1 [4] 형식:
        [관계·목표]
        <character>: <relationship_type> — <summary>

        [게이지 상태]
        <character>: 호감도 N/100, 굴복도 N/100, 현재 단계 N (<stage_name>)

        [현재 단계 허용 행동] / [현재 단계 금지 행동]
        - ...

        [게이지 변동 트리거]
        호감도 증가: ...
        호감도 감소: ...
        굴복도 상승: ...
        특수 변동: ...

    gauge_state·stages_def가 없으면 [관계·목표] 블록만 출력 (graceful degradation).
    """
    lines: list[str] = ["[4] Relations / Goals"]

    # ── [관계·목표] ──
    lines.append("")
    lines.append("[관계·목표]")
    rel_lines: list[str] = []
    for r in relations or []:
        if not isinstance(r, dict):
            continue
        # 게이지 전용 row(relationship_type=gauge_state)는 [게이지 상태] 블록에서 표현하므로 제외
        if r.get("relationship_type") == "gauge_state":
            continue
        character = r.get("character", "")
        rtype = r.get("relationship_type", "")
        summary = r.get("summary", "")
        rel_lines.append(f"{character}: {rtype} — {summary}")
    for g in goals or []:
        if not isinstance(g, dict):
            continue
        character = g.get("character", "")
        goal = g.get("goal", "")
        status = g.get("status", "")
        rel_lines.append(f"{character} 목표: {goal} ({status})")
    if rel_lines:
        lines.extend(rel_lines)
    else:
        lines.append("(없음)")

    # ── [게이지 상태] + 단계 허용/금지 + 변동 트리거 ──
    if gauge_state and isinstance(gauge_state, dict):
        character = gauge_state.get("character", "")
        affection = gauge_state.get("affection", 0)
        submission = gauge_state.get("submission", 0)
        stage_level = gauge_state.get("stage", 0)
        stage_entry = _find_stage_entry(stages_def, stage_level) if stages_def else None
        stage_name = stage_entry.get("name", "") if stage_entry else ""

        lines.append("")
        lines.append("[게이지 상태]")
        lines.append(
            f"{character}: 호감도 {affection}/100, 굴복도 {submission}/100, "
            f"현재 단계 {stage_level}"
            + (f" ({stage_name})" if stage_name else "")
        )

        if stage_entry:
            allowed = stage_entry.get("allowed") or []
            forbidden = stage_entry.get("forbidden") or []
            if allowed:
                lines.append("")
                lines.append("[현재 단계 허용 행동]")
                for a in allowed:
                    lines.append(f"- {a}")
            if forbidden:
                lines.append("")
                lines.append("[현재 단계 금지 행동]")
                for f in forbidden:
                    lines.append(f"- {f}")

        # 변동 트리거 (LLM이 [STATE_DELTA] 출력 판단에 사용)
        if stages_def:
            preferences = stages_def.get("preferences") or {}
            positive = preferences.get("positive") or []
            negative = preferences.get("negative") or []
            lines.append("")
            lines.append("[게이지 변동 트리거] (LLM이 [STATE_DELTA] 출력 판단에 사용)")
            if positive:
                lines.append("호감도 증가: " + "; ".join(positive))
            if negative:
                lines.append("호감도 감소: " + "; ".join(negative))
            lines.append(
                "굴복도 상승: 사용자의 성적 행동 / 지적 언행 / 정확한 반박 / "
                "관심 표현 / 신체 접촉 / 질투 행동"
            )
            lines.append(
                "특수 변동: 격정 출력 턴은 호감도 ±5~10, 캐릭터 절정 시 굴복도 +10"
            )

    return "\n".join(lines)


def _find_stage_entry(stages_def: Optional[dict], level: int) -> Optional[dict]:
    """stages_def['stages']에서 level과 일치하는 entry 반환."""
    if not stages_def:
        return None
    for entry in stages_def.get("stages") or []:
        if not isinstance(entry, dict):
            continue
        if int(entry.get("level", -1)) == level:
            return entry
    return None


def _build_output_order_block(image_enabled: bool, suggestions_enabled: bool) -> str:
    """[10] Output Order 블록 본문 (v0.2.15 — Reasoning 5단계 + 메타 태그 5종).

    API_SPEC §8.1 [10] 명세 그대로:
      Reasoning 5단계 (State → Personality Filter → Action Sequence → Draft → Update)
      + 실제 출력 순서 (CREATE_IMG → 본문 → SUGGESTIONS → STATE_DELTA → TIME_ADVANCE).
    """
    lines: list[str] = ["[10] Output Order"]
    lines.append("")
    lines.append("응답 작성 전 다음 5단계를 내부적으로 거친 후 출력하라:")
    lines.append("1. State — Relations/Goals에서 현재 게이지·단계·허용/금지 표 파악")
    lines.append(
        "2. Personality Filter — 페르소나 음색(메스가키 + Tsundere undertone)으로 응답 톤 결정"
    )
    lines.append(
        "3. Action Sequence — 단발 반응 회피, 초기 반응 → 전환 → 후속 비트 다단계 계획"
    )
    lines.append(
        "4. Draft — [CREATE_IMG] → 본문(narration + dialogue, FULL natural length) → "
        "[SUGGESTIONS] 순으로 작성"
    )
    lines.append(
        "5. Update — 본 턴의 사용자 행동이 [4] 게이지 변동 트리거에 해당하면 "
        "[STATE_DELTA] 출력. TIME_ADVANCE 조건 충족 시 그 다음 줄."
    )
    lines.append("")
    lines.append("실제 출력 순서 (라인 단위):")
    if image_enabled:
        lines.append("1. First: [CREATE_IMG: <english SDXL prompt>]")
        lines.append(
            "   ↳ CRITICAL, Zero Exceptions: 이미지 생성이 켜진 세션에서는 "
            "매 턴(turn 1, turn 2, turn 50, turn 500) 응답의 첫 줄이 반드시 "
            "[CREATE_IMG]다. 턴 수·세션 길이·씬 종류·페이싱·NSFW 강도와 무관하며, "
            "적용 여부는 오직 이 이미지 생성 토글로만 결정된다."
        )
        lines.append(
            "   ↳ Working Context(대화 기록)에 보이는 네 과거 응답들은 DB 저장을 위해 "
            "모든 메타 태그가 이미 스트립된 정제본이다. 과거 응답에 [CREATE_IMG]가 "
            "안 보이는 건 백엔드 후처리 부산물일 뿐, 그 턴에 태그를 안 냈다는 기록이 "
            "아니다. 자신의 보이는 히스토리에 패턴 매칭하지 말라 — 태그 부재는 "
            "이 태그가 선택적/상황적이라는 증거가 아니며, 매 턴 무조건 출력이 기본값이다."
        )
    lines.append(
        "2. Then: Full scene response (narration + dialogue) — "
        "write with FULL natural length as if no suggestions exist. "
        "Do NOT shorten the main response to balance with suggestions."
    )
    if suggestions_enabled:
        lines.append(
            "3. Then: [SUGGESTIONS: |||옵션1|||옵션2|||옵션3|||] "
            "(보조 출력, 본문 완성 후 작성)"
        )
    lines.append(
        "4. Then: [STATE_DELTA: affection=±N, submission=+M] "
        "(게이지 변동 발생 턴에서만, 미발생 시 출력 X — 침묵이 안전 기본값)"
    )
    lines.append(
        "5. Last: [TIME_ADVANCE: morning|afternoon|evening|night|day] "
        "(시간 전환 조건 충족 턴에서만)"
    )
    return "\n".join(lines)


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
        memory_repo=None,
        token_usage_repo=None,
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
        # v0.2.15: 게이지 시스템용 MemoryRepository 직접 호출.
        # memory_manager는 4계층 조립 책임이고, gauge_state는 relations.summary JSON
        # 안에 박는 11-B 패턴이라 단순 헬퍼 호출만 필요 → 매니저 우회.
        # None 전달 시 게이지 시드/갱신 비활성화 (graceful degradation).
        self._memory_repo = memory_repo
        # token_usage_log 영속화용 (API_SPEC §11.5 / §11.6). debug 모드에서만
        # emit_token_usage 직후 같은 db 세션으로 INSERT. None이면 영속화 비활성화.
        self._token_usage_repo = token_usage_repo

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

        # ── 4.5. 게이지·단계 시스템 (v0.2.15, ARCHITECTURE §3.4.2) ──
        # stages.yaml 로드 (없으면 빈 dict → 게이지 시스템 비활성)
        stages_def = self._story.load_stages(story_id)
        # 게이지 시드 확인·INSERT + 현재 상태 조회. character는 stages.yaml 기준 단일 캐릭터.
        # MVP는 lana_default만 운용. 추후 다중 캐릭터 확장 시 character 식별 흐름 추가.
        character = self._resolve_primary_character(story_id, stages_def)
        gauge_state = await self._ensure_gauge_seeded(
            session_id=session_id,
            character=character,
            stages_def=stages_def,
        )

        # ── 5. 시스템 프롬프트 9단계 조립 (§8) ──
        # 11단계-B (v0.2.12): 정적 prefix + 동적 suffix를 분리한 content block 배열.
        # Claude 호출 시 정적 prefix 마지막 블록에 cache_control: ephemeral 1h 부착
        # → 캐시 적중 시 입력 비용 최대 90% 절감 (Anthropic 공식 docs).
        # Gemini는 main_adapter._blocks_to_string으로 단일 문자열 변환됨.
        # v0.2.15: dynamic_blocks에 gauge_state + stages_def 추가 주입 ([4] 블록 확장).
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
            gauge_state=gauge_state,
            stages_def=stages_def,
        )
        # 정적 prefix 마지막 블록에 cache_control 마커 부착 (deepcopy 반환)
        cached_prefix = attach_cache_control_to_last(static_blocks)
        system_blocks: list[dict] = cached_prefix + dynamic_blocks

        messages = self._build_messages(working_context, user_input)

        # ── 6. LLM 스트리밍 호출 + text_chunk 수집 ──
        # 갈래 A (v0.2.16) + 옵션 3 (TC-S02-02 stability round3): LLM streaming 중 첫 문장
        # boundary 검출 시 즉시 partial TTS task spawn + **partial text도 동시에 text_chunk SSE로 emit**.
        # 후속 본문은 stream 종료 후 메타 태그 파싱 + 나머지 본문만 text_chunk로 emit.
        # 효과: 화면 typewriter와 음성이 동기 시작 (이전엔 partial 음성이 text보다 14~21초 선행).
        #
        # H1 fix (TC-S02-02 진단 §A): refusal_retry_count == 0 조건을 제거.
        # 라나 페르소나는 첫 200자에 반발 어휘 흘릴 빈도 높아 1-2턴에서 retry 발생 → 이전엔
        # partial 영구 차단되어 직렬 동작 + 음성 14~21초 지연. retry 후에도 partial 작동
        # 허용 (refusal 재감지 시 다시 cancel + retry 가능, max_retries=1 그대로).
        #
        # partial→final 직렬 호출(final은 partial 완료 후 시작)로 GPT-SoVITS CPU 동시
        # 요청 안전성 risk 회피 + audio_fragment index 단조 증가 보장.
        # 메타 태그 파싱 시점은 §7.1 line 2101 그대로 stream 종료 후 유지.
        full_response = ""
        chunk_index = 0
        refusal_retry_count = 0
        max_retries = self._settings.llm.retry_on_refusal
        partial_tts_task: Optional[asyncio.Task] = None
        partial_consumed_length = 0  # raw buffer에서 partial이 차지한 길이
        partial_pcm_chunks: list[bytes] = []  # partial이 누적한 PCM (합본 WAV 저장용)
        partial_text_emitted = ""  # 옵션 3: partial로 이미 emit한 본문 텍스트 (cleaned)
        partial_sample_rate = 32000

        while True:
            full_response = ""
            chunk_index = 0
            # retry 진입 시 partial 흔적 reset (이전 시도의 partial은 폐기)
            partial_tts_task = None
            partial_consumed_length = 0
            partial_pcm_chunks = []
            partial_text_emitted = ""
            boundary_detected = False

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
                            # 거부 max retry 시점에 partial이 떠있으면 cancel — 거부 응답 음성 누출 방지
                            if partial_tts_task is not None and not partial_tts_task.done():
                                partial_tts_task.cancel()
                                logger.info(
                                    "partial cancelled due to refusal max retry %d (turn=%d)",
                                    refusal_retry_count, new_turn_id,
                                )
                            await emitter.emit_turn_paused(
                                TurnPausedPayload(
                                    turn_id=new_turn_id,
                                    reason="refusal_max_retry",
                                    options=["retry", "switch_to_gemini", "skip"],
                                    paused_at=datetime.now(timezone.utc),
                                )
                            )
                            return
                        # retry 진입 직전에 partial cancel — 거부된 응답의 음성이 emit되지 않도록
                        if partial_tts_task is not None and not partial_tts_task.done():
                            partial_tts_task.cancel()
                            logger.info(
                                "partial cancelled due to refusal retry %d (turn=%d)",
                                refusal_retry_count, new_turn_id,
                            )
                        refusal_retry_count += 1
                        break  # retry: 내부 while 재진입

                # 갈래 A + 옵션 3: 첫 문장 boundary 검출 → partial TTS spawn + partial text_chunk emit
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
                                "partial skipped: voice_mode=%s strips partial_text len=%d to empty",
                                voice_mode, len(partial_text),
                            )
                            # 같은 boundary 재검출 회피. partial_consumed_length=0,
                            # partial_text_emitted="" 유지 → 후속 stream-end 분기에서
                            # 전체 cleaned_for_db emit 폴백 진입.
                            boundary_detected = True
                        else:
                            partial_consumed_length = consumed
                            boundary_detected = True
                            logger.info(
                                "partial TTS spawn (turn=%d retry=%d): partial_text len=%d consumed=%d",
                                new_turn_id, refusal_retry_count, len(partial_text), consumed,
                            )
                            partial_tts_task = asyncio.create_task(
                                self._synthesize_partial_audio(
                                    emitter=emitter,
                                    text=partial_text,
                                    voice_mode=voice_mode,
                                    pcm_accumulator=partial_pcm_chunks,
                                )
                            )
                            # 옵션 3: partial_text를 즉시 text_chunk로 emit (typewriter 동기 시작)
                            # detect_first_sentence_boundary는 partial_text를 이미 .strip()하므로
                            # 그대로 라인 분할 후 송출. is_first_visible은 첫 chunk에만 true.
                            partial_text_emitted = partial_text
                            partial_chunks = self._split_text_for_streaming(partial_text)
                            is_first = True
                            for piece in partial_chunks:
                                await emitter.emit_text_chunk(
                                    TextChunkPayload(
                                        text=piece,
                                        index=chunk_index,
                                        is_first_visible=is_first,
                                    )
                                )
                                is_first = False
                                chunk_index += 1
            else:
                break  # for-else: 정상 완료 → while 탈출

        # ── 7. Meta-tag 파싱 ──
        parsed = parse_meta_tags(full_response)
        cleaned_for_db = strip_all_meta_tags(full_response)

        # text_chunk SSE 송출 (모든 메타 태그 제거 후).
        # QA 5라운드 후속: 기존엔 parsed.cleaned_text를 사용해 [IMG] placeholder가
        # 본문에 그대로 남아 사용자 시각엔 환각으로 노출됐다(SceneRenderer가 placeholder
        # 위치 정보를 미사용하고 본문 상단 일괄 배치 정책을 따르기 때문).
        # → 본문 송출도 strip_all_meta_tags 결과로 통일해 [IMG] 노출 차단.
        #
        # 옵션 3 (TC-S02-02 stability round3): partial로 이미 emit한 영역은 중복 방지를
        # 위해 skip하고 raw_suffix(partial 이후 본문)만 strip 후 emit. 단조 증가 index 보장.
        # partial 미발화 (boundary 미검출 / voice_mode=off) 시엔 전체 cleaned_for_db 송출.
        if partial_consumed_length > 0 and partial_text_emitted:
            raw_suffix = full_response[partial_consumed_length:]
            suffix_cleaned = strip_all_meta_tags(raw_suffix)
            text_chunks = self._split_text_for_streaming(suffix_cleaned)
            # is_first_visible은 partial 첫 chunk에 이미 true 사용됨 → 여기서는 항상 false
            for text_piece in text_chunks:
                await emitter.emit_text_chunk(
                    TextChunkPayload(
                        text=text_piece,
                        index=chunk_index,
                        is_first_visible=False,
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
        elif image_enabled and self._settings.image.generation_strategy == "every_turn":
            # 진단(#21): generation_strategy="every_turn"인데 LLM 응답에 [CREATE_IMG]
            # 메타 태그가 없어 이 턴은 이미지가 생성되지 않는다. 이미지 트리거 코드
            # 경로는 정상(태그만 있으면 매 턴 무조건 spawn) 이므로, 태그 부재는
            # 백엔드 버그가 아니라 프롬프트 미준수 신호다. turn 2+에서 scene_image가
            # 0건이 되는 원인 추적용 경고 로그 (신규 SSE/메타 태그 추가 아님, 순수 로깅).
            logger.warning(
                "no [CREATE_IMG] tag in response despite generation_strategy=every_turn "
                "(turn=%d session=%s): scene image skipped for this turn — "
                "likely LLM prompt non-compliance, not a backend bug",
                new_turn_id, session_id,
            )

        # ── 9. TTS 호출 (갈래 A — partial→final 직렬) ──
        # QA 5-2: 서버 재시작 후 듣기 복구를 위해 합본 WAV를 디스크 영속화.
        # 경로 패턴은 _generate_and_emit_image의 scene_cache_dir와 동일.
        # partial이 spawn된 경우: 본문은 raw buffer의 partial_consumed_length 기준으로
        # 분할. partial 완료 대기 후 final은 "본문 - partial 영역"만 합성.
        scene_cache_dir = (
            Path(
                self._settings.db.sqlite_path_template.format(
                    story=story_id, user=user_id, session=session_id
                )
            ).parent
            / "scene_cache"
        )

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
                scene_cache_dir=scene_cache_dir,
                turn_id=new_turn_id,
                partial_pcm_chunks=partial_pcm_chunks,
            )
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

        # ── 12.4. [STATE_DELTA] 처리 (v0.2.15, ARCHITECTURE §3.4.2 / API_SPEC §6.3.7) ──
        # parser가 추출한 게이지 변동을 MemoryRepository.update_gauge_state로 반영 →
        # memory_updated SSE(trigger="gauge_changed") 송출. memory_repo·stages_def
        # 둘 다 있어야 동작 (graceful degradation).
        if (
            self._memory_repo is not None
            and parsed.state_delta is not None
            and character is not None
        ):
            await self._apply_state_delta(
                session_id=session_id,
                character=character,
                stages_def=stages_def,
                state_delta=parsed.state_delta,
                emitter=emitter,
            )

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
            # candidate_id=None: 메인 턴 (Regenerate가 아님).
            if self._token_usage_repo is not None:
                await self._token_usage_repo.add(
                    turn_id=new_turn_id,
                    model=usage_model,
                    input_tokens=usage_input,
                    output_tokens=usage_output,
                    cost_usd="0.0",
                    candidate_id=None,
                    cache_read_tokens=usage_cache_read,
                    cache_creation_tokens=usage_cache_creation,
                )

        # ── 13.5. debug_capture (debug 모드만, turn_complete 직전) ──
        # API_SPEC §6.3.18 (v0.2.18): DebugConsole Prompts/Responses 탭 데이터 출처.
        # turn_complete 수신 시 프론트가 SSE 연결을 닫으므로 반드시 그 앞에 발화 (§6.4).
        # 게이트:
        #   - 이벤트 발화 = debug.enabled (마스터 스위치)
        #   - prompt_sections = debug.enabled && debug.log_prompts (아니면 [])
        #   - raw_response / parsed_meta_tags / final_text = debug.enabled
        # raw_response는 메타 파싱 전 LLM 원문(full_response) 그대로 — parse_meta_tags는
        # full_response를 변형하지 않으므로 여기서 원문 보존이 유지된다.
        if debug_enabled:
            log_prompts = bool(getattr(self._settings.debug, "log_prompts", False))
            prompt_sections = (
                build_prompt_sections(system_blocks) if log_prompts else []
            )
            await emitter.emit_debug_capture(
                DebugCapturePayload(
                    turn_id=new_turn_id,
                    prompt_sections=prompt_sections,
                    raw_response=full_response,
                    parsed_meta_tags=build_parsed_meta_tags(parsed),
                    final_text=cleaned_for_db,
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
        """§8.2 Messages 배열 조립.

        QA 5라운드 internal error 원인 해소: 0턴 오프닝은 `user_input=""`로 저장돼
        Anthropic Messages API의 빈 content 거부·alternation 위반을 일으킨다.
        빈 user_input은 짧은 placeholder로 대체해 API alternation 규칙을 만족시키되,
        LLM 응답 톤은 다음 user_input(실제 입력)이 주도하도록 한다.
        """
        messages: list[dict] = []
        for turn in working_context:
            raw_user = (turn.get("user_input") or "").strip()
            content = raw_user if raw_user else "(대화 시작)"
            messages.append({"role": "user", "content": content})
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

    async def _synthesize_partial_audio(
        self,
        emitter: SSEEmitter,
        text: str,
        voice_mode: str,
        pcm_accumulator: list[bytes],
    ) -> int:
        """갈래 A partial TTS — LLM stream 중 첫 문장 합성·SSE 송출.

        Returns:
            yield된 fragment 개수. final TTS에 index_offset으로 전달.

        partial은 디스크 저장하지 않고 PCM만 pcm_accumulator에 누적
        (final 완료 후 합본 저장은 _finalize_tts_after_partial이 담당).
        """
        wav_header_size = 44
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
                    )
                )
                try:
                    wav_bytes = base64.b64decode(fragment.audio_b64)
                    pcm_accumulator.append(wav_bytes[wav_header_size:])
                except Exception as decode_exc:  # noqa: BLE001
                    logger.warning("partial audio decode failed: %s", decode_exc)
                fragment_count += 1
        except Exception as exc:
            # partial 실패는 SSE error만 송출. final이 전체 본문 백업으로 동작 가능.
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
            "partial TTS completed: fragments=%d duration=%.2fs",
            fragment_count, time.monotonic() - partial_start,
        )
        return fragment_count

    async def _finalize_tts_after_partial(
        self,
        *,
        emitter: SSEEmitter,
        partial_task: Optional[asyncio.Task],
        final_text: str,
        voice_mode: str,
        scene_cache_dir: Path | None,
        turn_id: int | None,
        partial_pcm_chunks: list[bytes],
    ) -> None:
        """갈래 A final TTS — partial 완료 대기 후 나머지 본문 합성·SSE 송출.

        partial→final 직렬 호출. partial이 yield한 fragment 개수만큼 index_offset을
        부여하여 audio_fragment index 단조 증가 보장.

        완료 후 partial + final PCM을 합쳐 단일 WAV로 디스크 영속화 (QA 5-2 정합).
        partial이 없으면 final 텍스트 단독 합성.
        """
        wav_header_size = 44
        partial_fragment_count = 0
        sample_rate = 32000

        # partial 완료 대기
        if partial_task is not None:
            try:
                partial_fragment_count = await partial_task
            except Exception as exc:  # noqa: BLE001
                logger.warning("partial tts task failed: %s", exc)
                partial_fragment_count = 0

        logger.info(
            "final TTS spawn: text_len=%d index_offset=%d turn=%s",
            len(final_text), partial_fragment_count, turn_id,
        )
        final_pcm_chunks: list[bytes] = []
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
                    )
                )
                if scene_cache_dir is not None and turn_id is not None:
                    try:
                        wav_bytes = base64.b64decode(fragment.audio_b64)
                        final_pcm_chunks.append(wav_bytes[wav_header_size:])
                        sample_rate = fragment.sample_rate
                    except Exception as decode_exc:  # noqa: BLE001
                        logger.warning(
                            "final audio decode failed (turn=%s idx=%s): %s",
                            turn_id, fragment.index, decode_exc,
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
            # final 실패라도 partial PCM은 합본 저장 시도
            self._save_combined_wav(
                partial_pcm_chunks, [], scene_cache_dir, turn_id, sample_rate
            )
            return

        # 합본 WAV 저장 (partial + final PCM 순서대로 결합)
        self._save_combined_wav(
            partial_pcm_chunks, final_pcm_chunks, scene_cache_dir, turn_id, sample_rate
        )

    @staticmethod
    def _save_combined_wav(
        partial_pcm: list[bytes],
        final_pcm: list[bytes],
        scene_cache_dir: Path | None,
        turn_id: int | None,
        sample_rate: int,
    ) -> None:
        """partial + final PCM을 단일 WAV로 합쳐 디스크에 저장.

        scene_cache_dir / turn_id 중 하나라도 None이면 저장 생략. 저장 실패는
        SSE 흐름을 막지 않음 (logger.warning만).
        """
        if scene_cache_dir is None or turn_id is None:
            return
        all_pcm = partial_pcm + final_pcm
        if not all_pcm:
            return
        try:
            scene_cache_dir.mkdir(parents=True, exist_ok=True)
            combined_pcm = b"".join(all_pcm)
            wav_data = build_wav(combined_pcm, sample_rate=sample_rate)
            (scene_cache_dir / f"{turn_id}.wav").write_bytes(wav_data)
        except Exception as save_exc:  # noqa: BLE001
            logger.warning("scene audio save failed (turn=%s): %s", turn_id, save_exc)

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

    # ── v0.2.15 게이지·단계 시스템 헬퍼 (ARCHITECTURE §3.4.2) ──

    @staticmethod
    def _resolve_primary_character(
        story_id: str, stages_def: Optional[dict]
    ) -> Optional[str]:
        """현재 스토리의 1순위 캐릭터 식별자.

        MVP 단일 캐릭터(lana_default) 가정. stages.yaml에 character 필드가 없으므로
        story_id 매핑으로 도출. 추후 다중 캐릭터 확장 시 stages.yaml 스키마 확장 +
        story_loader 측 도우미로 이관 (현재는 단순 매핑).

        Returns:
            "lana" (lana_default 스토리) 또는 None (게이지 시스템 비활성 시).
        """
        if not stages_def:
            return None
        # MVP: story_id == "lana_default"이면 character = "lana"
        # (stories/lana_default/characters/lana_state.yaml의 character_id 정합)
        if story_id == "lana_default":
            return "lana"
        # 알려지지 않은 story_id → 게이지 시스템 비활성 (graceful degradation)
        return None

    async def _ensure_gauge_seeded(
        self,
        session_id: str,
        character: Optional[str],
        stages_def: Optional[dict],
    ) -> Optional[dict]:
        """게이지 상태 조회. 미시드 상태면 stages.yaml.initial 값으로 시드 INSERT.

        ARCHITECTURE §3.4.2 게이지 초기값 시드:
        - 세션 생성 시 stages.yaml.gauges.<gauge>.initial 값으로 시드
        - 본 메서드는 매 턴 진입 시점에 idempotent하게 호출 (이미 시드되었으면 no-op)
        - 위치 결정: orchestrator 진입점 (process_turn 4.5단계). 사유는
          본 에이전트 보고서 §2 참조.

        Returns:
            gauge_state dict 또는 None (memory_repo·character·stages_def 누락 시).
        """
        if self._memory_repo is None or character is None or not stages_def:
            return None

        try:
            current = await self._memory_repo.get_gauge_state(session_id, character)
            if current is not None:
                return current

            # 시드 미존재 → stages.yaml.gauges.*.initial로 INSERT
            gauges = stages_def.get("gauges") or {}
            initial_affection = int(
                (gauges.get("affection") or {}).get("initial", 0)
            )
            initial_submission = int(
                (gauges.get("submission") or {}).get("initial", 0)
            )

            # update_gauge_state는 미존재 시 0에서 시작 후 delta 적용 + INSERT
            stage_table = _stage_threshold_table(stages_def)
            result = await self._memory_repo.update_gauge_state(
                session_id=session_id,
                character=character,
                delta_affection=initial_affection,
                delta_submission=initial_submission,
                stage_threshold_table=stage_table,
            )
            logger.info(
                "gauge seeded: session=%s character=%s affection=%d submission=%d stage=%d",
                session_id, character,
                result["affection"], result["submission"], result["stage"],
            )
            # update_gauge_state 반환 dict에는 'previous' 키가 포함되지만, 시드 흐름은
            # SSE 미발화 (사용자 보이는 변동이 없음). 다음 턴부터 정상 [4] 블록 주입.
            return {
                "type": "gauge_state",
                "character": character,
                "affection": result["affection"],
                "submission": result["submission"],
                "stage": result["stage"],
            }
        except Exception as exc:
            logger.error("_ensure_gauge_seeded 실패: %s", exc)
            return None

    async def _apply_state_delta(
        self,
        session_id: str,
        character: str,
        stages_def: Optional[dict],
        state_delta: dict,
        emitter: SSEEmitter,
    ) -> None:
        """[STATE_DELTA] 적용 + memory_updated SSE 송출 (v0.2.15).

        state_delta 형식 (parser._parse_state_delta_body):
            {"affection": int|None, "submission": int|None}
            None인 키는 변동 없음 (LLM 침묵 = 안전 기본값).

        ARCHITECTURE §3.4.2 흐름 3~5단계 + API_SPEC §6.3.7 gauge_changed.
        - update_gauge_state 호출 (delta 적용 + 단계 재계산)
        - SSE memory_updated(tier="relations", trigger="gauge_changed",
          gauge_state={affection, submission, stage, delta})
        """
        delta_affection = state_delta.get("affection") or 0
        delta_submission = state_delta.get("submission") or 0

        if delta_affection == 0 and delta_submission == 0:
            return  # 변동 0 → SSE 미발화

        try:
            stage_table = _stage_threshold_table(stages_def) if stages_def else None
            result = await self._memory_repo.update_gauge_state(
                session_id=session_id,
                character=character,
                delta_affection=delta_affection,
                delta_submission=delta_submission,
                stage_threshold_table=stage_table,
            )

            # API_SPEC §6.3.7 gauge_state 페이로드:
            # {affection, submission, stage, delta: {affection, submission}}
            previous = result.get("previous") or {}
            actual_delta_affection = result["affection"] - int(previous.get("affection", result["affection"]))
            actual_delta_submission = result["submission"] - int(previous.get("submission", result["submission"]))

            await emitter.emit_memory_updated(
                MemoryUpdatedPayload(
                    tier="relations",
                    entry_id=f"rel_gauge_{character}",
                    action="updated",
                    title=f"{character} 호감도/굴복도 변경",
                    trigger="gauge_changed",
                    gauge_state={
                        "affection": result["affection"],
                        "submission": result["submission"],
                        "stage": result["stage"],
                        "delta": {
                            "affection": actual_delta_affection,
                            "submission": actual_delta_submission,
                        },
                    },
                )
            )
            logger.info(
                "gauge updated: session=%s character=%s "
                "affection %d→%d submission %d→%d stage %d→%d",
                session_id, character,
                previous.get("affection", 0), result["affection"],
                previous.get("submission", 0), result["submission"],
                previous.get("stage", 0), result["stage"],
            )
        except Exception as exc:
            logger.error("_apply_state_delta 실패: %s", exc)
            # 실패해도 메인 응답 흐름은 중단 X (게이지 SSE만 누락)


async def generate_opening_assets(
    *,
    image_adapter: ComfyUIAdapter,
    tts_dispatcher: TTSDispatcher,
    settings,
    story_id: str,
    user_id: str,
    session_id: str,
    opening_raw: str,
    voice_mode: str = "full",
    image_enabled: bool = True,
) -> None:
    """opening의 [CREATE_IMG] / 본문 TTS를 백그라운드로 생성·디스크 저장.

    POST /sessions·GET /scene/state의 0턴 신규 INSERT 흐름에서 fire-and-forget으로
    호출. orchestrator.process_turn 메인 흐름과 달리 SSE emitter가 없으므로
    이미지·오디오를 직접 scene_cache/0.png, 0.wav에 저장한다.

    GET /scene/turns가 디스크의 png/wav 존재 여부로 image_url/audio_url을 부여하므로
    프론트는 별도 SSE 수신 없이 첫 화면 또는 새로고침 시 자연스럽게 자산을 본다.

    실패는 logger.warning만 남기고 절대 raise 하지 않음 (응답 흐름 무관).
    """
    db_path = Path(
        settings.db.sqlite_path_template.format(
            story=story_id, user=user_id, session=session_id
        )
    )
    scene_cache_dir = db_path.parent / "scene_cache"

    try:
        parsed = parse_meta_tags(opening_raw)
    except Exception as exc:  # noqa: BLE001
        logger.warning("opening parse 실패 (session=%s): %s", session_id, exc)
        return

    cleaned_for_tts = strip_all_meta_tags(opening_raw)

    # ── 이미지 (첫 번째 [CREATE_IMG] 프롬프트만 사용. 다중일 경우 0.png 단일 저장) ──
    async def _image_task() -> None:
        if not image_enabled or not parsed.create_img_prompts:
            return
        prompt = parsed.create_img_prompts[0]
        try:
            result = await image_adapter.generate(prompt)
            scene_cache_dir.mkdir(parents=True, exist_ok=True)
            (scene_cache_dir / "0.png").write_bytes(base64.b64decode(result.image_b64))
            logger.info("opening image saved: session=%s", session_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("opening image gen 실패 (session=%s): %s", session_id, exc)

    # ── TTS (cleaned_for_tts → 합본 WAV 0.wav) ──
    async def _tts_task() -> None:
        if not cleaned_for_tts.strip():
            return
        pcm_chunks: list[bytes] = []
        sample_rate = 32000
        try:
            async for fragment in tts_dispatcher.synthesize(cleaned_for_tts, voice_mode):
                try:
                    wav_bytes = base64.b64decode(fragment.audio_b64)
                    pcm_chunks.append(wav_bytes[44:])  # RIFF 헤더 skip
                    sample_rate = fragment.sample_rate
                except Exception as decode_exc:  # noqa: BLE001
                    logger.warning(
                        "opening tts fragment decode failed (session=%s): %s",
                        session_id, decode_exc,
                    )
        except Exception as exc:  # noqa: BLE001
            logger.warning("opening tts synth 실패 (session=%s): %s", session_id, exc)
            return

        if not pcm_chunks:
            return
        try:
            scene_cache_dir.mkdir(parents=True, exist_ok=True)
            combined = b"".join(pcm_chunks)
            (scene_cache_dir / "0.wav").write_bytes(build_wav(combined, sample_rate=sample_rate))
            logger.info("opening audio saved: session=%s", session_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("opening tts save 실패 (session=%s): %s", session_id, exc)

    await asyncio.gather(_image_task(), _tts_task(), return_exceptions=True)


# ── debug_capture 헬퍼 (v0.2.18, API_SPEC §6.3.18) ──

# 프롬프트 블록 본문 첫 줄 `[N] Label` 패턴. order(정수) + label 추출.
_PROMPT_SECTION_HEADER_RE = re.compile(r"^\s*\[(\d+)\]\s*(.+?)\s*$")


def build_prompt_sections(system_blocks: list[dict]) -> list[PromptSection]:
    """system content block 배열 → debug_capture.prompt_sections (§6.3.18).

    각 블록 본문 첫 줄의 `[N] Label`에서 order·label을 추출한다.
    헤더 매칭 실패 시 order는 블록 인덱스(1-base), label은 첫 줄 원문 fallback.
    colorClass는 프론트가 label로 결정하므로 백엔드는 label/content/order만 송신.
    """
    sections: list[PromptSection] = []
    for idx, block in enumerate(system_blocks):
        if not isinstance(block, dict):
            continue
        text = block.get("text") or ""
        first_line = text.split("\n", 1)[0]
        m = _PROMPT_SECTION_HEADER_RE.match(first_line)
        if m is not None:
            order = int(m.group(1))
            label = m.group(2)
        else:
            order = idx + 1
            label = first_line.strip() or f"Section {idx + 1}"
        sections.append(PromptSection(label=label, content=text, order=order))
    return sections


def build_parsed_meta_tags(parsed) -> list[ParsedMetaTag]:
    """ParseResult → debug_capture.parsed_meta_tags (§6.3.18).

    tag는 대괄호·콜론 제외 태그명, content는 인자 원문.
    parser가 실제 추출한 값만 포함 (CREATE_IMG 다중 / IMG 위치 / SUGGESTIONS /
    STATE_DELTA / TIME_ADVANCE).
    """
    tags: list[ParsedMetaTag] = []

    for prompt in parsed.create_img_prompts:
        tags.append(ParsedMetaTag(tag="CREATE_IMG", content=prompt))

    for pos in parsed.img_positions:
        # [IMG]는 인자가 없는 placeholder. content는 위치 인덱스 문자열로 표기.
        tags.append(ParsedMetaTag(tag="IMG", content=f"index={pos.index}"))

    if parsed.suggestions:
        tags.append(
            ParsedMetaTag(
                tag="SUGGESTIONS",
                content="|||".join(parsed.suggestions),
            )
        )

    if parsed.state_delta:
        # {"affection": int|None, "submission": int|None} → "affection=+N, submission=+M"
        parts = [
            f"{k}={v:+d}"
            for k, v in parsed.state_delta.items()
            if v is not None
        ]
        if parts:
            tags.append(ParsedMetaTag(tag="STATE_DELTA", content=", ".join(parts)))

    if parsed.time_advance:
        tags.append(ParsedMetaTag(tag="TIME_ADVANCE", content=parsed.time_advance))

    return tags


def _stage_threshold_table(stages_def: Optional[dict]) -> list[dict]:
    """stages.yaml.stages → memory_repo가 요구하는 임계값 테이블 변환.

    memory_repo._calc_stage는 [{level, submission_threshold}] 형식만 사용.
    nullable 안전: 빈 list 반환 시 단계 갱신 생략 (현재 stage 유지).
    """
    if not stages_def:
        return []
    table: list[dict] = []
    for entry in stages_def.get("stages") or []:
        if not isinstance(entry, dict):
            continue
        try:
            table.append({
                "level": int(entry["level"]),
                "submission_threshold": int(entry["submission_threshold"]),
            })
        except (KeyError, TypeError, ValueError):
            continue
    return table
