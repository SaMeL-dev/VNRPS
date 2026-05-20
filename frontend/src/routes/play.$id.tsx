/**
 * routes/play.$id.tsx
 * 비주얼 노벨 Play 화면 (UI_SPEC §5.3)
 *
 * 3-zone 레이아웃:
 *   [Story Head Bar] — sticky top, frost-card
 *   [Transcript] — 터닝블록 누적 스크롤
 *   [Composer] — sticky bottom, 입력 + 전송 + 재생성
 *
 * API:
 *   진입: GET /scene/state
 *   턴 전송: POST /scene/turn (SSE)
 *   재생성: POST /scene/turn/regenerate (SSE)
 *   후보 선택: POST /scene/turn/regenerate/select
 *
 * @tanstack/react-router 파일 기반 라우팅 (UI_SPEC §4.2):
 *   createFileRoute("/play/$id") 사용. Route.useParams()로 파라미터 접근.
 */

import {
  useState,
  useRef,
  useEffect,
  useCallback,
  type KeyboardEvent,
  type ChangeEvent,
} from "react";
import { createFileRoute, useNavigate } from "@tanstack/react-router";

export const Route = createFileRoute("/play/$id")({
  component: Play,
});
import {
  ArrowLeft,
  MoreHorizontal,
  RefreshCw,
  Send,
  Volume2,
  VolumeX,
  ImageOff,
  Image as ImageIcon,
} from "lucide-react";

import { useSettings } from "../contexts/SettingsContext";
import { useSceneStream } from "../hooks/useSceneStream";
import { useAudioQueue } from "../hooks/useAudioQueue";
import { useRegenCandidates } from "../hooks/useRegenCandidates";

import SceneRenderer from "../components/SceneRenderer";
import TextStreamer from "../components/TextStreamer";
import SuggestionsBar from "../components/SuggestionsBar";
import TurnMenu from "../components/TurnMenu";
import RegenCompareBar from "../components/RegenCompareBar";

import type {
  TurnStartedPayload,
  TextChunkPayload,
  AudioFragmentPayload,
  SceneImagePayload,
  RefusalDetectedPayload,
  SuggestionsPayload,
  TurnCompletePayload,
  TurnPausedPayload,
  ErrorPayload,
  RegenStartedPayload,
  RegenCompletedPayload,
} from "../hooks/useSceneStream";

// ---- 타입 ----

type ChunkType = "narration" | "character";

interface TurnImageEntry {
  url: string;
  placeholderIndex: number;
  arrivedAfterComplete: boolean;
}

interface TurnEntry {
  turnId: number;
  role: "narration" | "character" | "user";
  text: string;
  images: TurnImageEntry[];
  suggestions: string[];
  isStreaming: boolean;
  audioDuration?: number;
  // 현재 텍스트 타입 (스트리밍 도중 분류용)
  currentChunkType?: ChunkType;
}

// ---- 유틸: ChunkType 추론 ----

function inferChunkType(text: string): ChunkType {
  const trimmed = text.trimStart();
  // asterisk로 감싸진 패턴 → narration
  if (trimmed.startsWith("*") || trimmed.startsWith("（") || trimmed.startsWith("（")) {
    return "narration";
  }
  // 큰따옴표로 시작 → character
  if (trimmed.startsWith('"') || trimmed.startsWith('"') || trimmed.startsWith("「")) {
    return "character";
  }
  return "narration";
}

// ---- 씬 상태 응답 타입 (API_SPEC §5.2) ----

interface SceneStateResponse {
  session_id: string;
  story_id: string;
  current_turn_id: number;
  day: number;
  time_of_day: string;
  last_text: string;
  last_image_url: string | null;
  active_provider: "claude" | "gemini";
  voice_mode: "full" | "dialogue_only";
  image_enabled: boolean;
  suggestions_enabled: boolean;
  is_turn_in_progress: boolean;
  session_meta: {
    title: string;
    thumbnail_path: string | null;
    created_at: string;
    last_played_at: string;
    turn_count: number;
    parent_session_id: string | null;
    branched_from_turn_id: number | null;
  };
  regen_state: {
    has_candidates: boolean;
    candidate_count: number;
    selected_candidate_id: number | null;
    candidates: Array<{
      candidate_id: number;
      text: string;
      image_url: string | null;
      suggestions: string[];
      created_at: string;
    }>;
  };
}

// ---- 메인 컴포넌트 ----

export default function Play() {
  // 파일 기반 라우팅: Route.useParams()로 타입 안전하게 파라미터 접근 (UI_SPEC §4.2)
  const { id: storyId } = Route.useParams();
  const navigate = useNavigate();
  const { settings, updateSettings } = useSettings();

  // 트랜스크립트
  const [turns, setTurns] = useState<TurnEntry[]>([]);
  const [sessionMeta, setSessionMeta] = useState<{
    title: string;
    turnCount: number;
    timeOfDay: string;
  }>({ title: "라나", turnCount: 0, timeOfDay: "" });

  // 입력창
  const [inputText, setInputText] = useState("");
  const [isInputDisabled, setIsInputDisabled] = useState(false);

  // 추천답변
  const [currentSuggestions, setCurrentSuggestions] = useState<string[]>([]);

  // Toast 메시지
  const [toast, setToast] = useState<string | null>(null);
  const toastTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // 헤더 메뉴 열림 여부
  const [headMenuOpen, setHeadMenuOpen] = useState(false);

  // 스크롤 앵커
  const endRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  // 오디오 큐
  const audioQueue = useAudioQueue(settings.voiceMode);

  // Regen 후보
  const regen = useRegenCandidates();

  // 현재 스트리밍 중인 턴 ID ref (클로저 문제 방지)
  const streamingTurnIdRef = useRef<number | null>(null);

  // ---- Toast 표시 ----

  const showToast = useCallback((msg: string, durationMs = 3000) => {
    setToast(msg);
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    toastTimerRef.current = setTimeout(() => setToast(null), durationMs);
  }, []);

  // ---- SSE 핸들러 ----

  const handleTurnStarted = useCallback((payload: TurnStartedPayload) => {
    streamingTurnIdRef.current = payload.turn_id;
    setIsInputDisabled(true);

    // 새 스트리밍 턴 추가 (character 기본, 첫 chunk에서 타입 결정)
    setTurns((prev) => [
      ...prev,
      {
        turnId: payload.turn_id,
        role: "character",
        text: "",
        images: [],
        suggestions: [],
        isStreaming: true,
        currentChunkType: "character",
      },
    ]);
  }, []);

  const handleTextChunk = useCallback((payload: TextChunkPayload) => {
    const turnId = streamingTurnIdRef.current;
    if (turnId === null) return;

    setTurns((prev) =>
      prev.map((t) => {
        if (t.turnId !== turnId) return t;
        const newText = t.text + payload.text;
        // 첫 chunk에서 타입 추론
        const chunkType =
          t.text === "" ? inferChunkType(payload.text) : t.currentChunkType ?? "character";
        return {
          ...t,
          text: newText,
          role: chunkType === "narration" ? "narration" : "character",
          currentChunkType: chunkType,
        };
      })
    );
  }, []);

  const handleAudioFragment = useCallback(
    (payload: AudioFragmentPayload) => {
      const turnId = streamingTurnIdRef.current;
      if (turnId === null) return;

      // RegenCompareBar 활성 중에는 regen context의 candidate_id로 구분
      if (payload.candidate_id !== null) return;

      // chunkType 추론은 현재 스트리밍 턴에서 가져옴
      const currentTurn = turns.find((t) => t.turnId === turnId);
      const chunkType = currentTurn?.currentChunkType ?? "character";

      void audioQueue.enqueue({
        audio_b64: payload.audio_b64,
        index: payload.index,
        turnId,
        chunkType,
        duration_ms: payload.duration_ms,
      });
    },
    [audioQueue, turns]
  );

  const handleSceneImage = useCallback((payload: SceneImagePayload) => {
    const turnId = streamingTurnIdRef.current;
    if (turnId === null) return;
    if (payload.candidate_id !== null) return;

    // base64 이미지를 Blob URL로 변환
    const byteChars = atob(payload.image_b64);
    const byteArr = new Uint8Array(byteChars.length);
    for (let i = 0; i < byteChars.length; i++) {
      byteArr[i] = byteChars.charCodeAt(i);
    }
    const blob = new Blob([byteArr], { type: "image/png" });
    const url = URL.createObjectURL(blob);

    setTurns((prev) =>
      prev.map((t) => {
        if (t.turnId !== turnId) return t;
        return {
          ...t,
          images: [
            ...t.images,
            {
              url,
              placeholderIndex: payload.placeholder_index,
              arrivedAfterComplete: payload.arrived_after_turn_complete,
            },
          ],
        };
      })
    );
  }, []);

  const handleRefusalDetected = useCallback(
    (payload: RefusalDetectedPayload) => {
      if (payload.user_action_required) {
        showToast("응답이 거부되었습니다. LLM을 전환하거나 다시 시도해주세요.", 5000);
      } else {
        showToast("응답 재시도 중…");
      }
    },
    [showToast]
  );

  const handleSuggestions = useCallback((payload: SuggestionsPayload) => {
    if (payload.candidate_id !== null) return;
    setCurrentSuggestions(payload.items);

    // 현재 턴에도 저장
    const turnId = streamingTurnIdRef.current;
    if (turnId === null) return;
    setTurns((prev) =>
      prev.map((t) =>
        t.turnId === turnId ? { ...t, suggestions: [...payload.items] } : t
      )
    );
  }, []);

  const handleTurnComplete = useCallback(
    (_payload: TurnCompletePayload) => {
      setIsInputDisabled(false);
      setTurns((prev) =>
        prev.map((t) =>
          t.turnId === streamingTurnIdRef.current ? { ...t, isStreaming: false } : t
        )
      );
      streamingTurnIdRef.current = null;

      // 세션 턴 카운트 갱신
      setSessionMeta((prev) => ({ ...prev, turnCount: prev.turnCount + 1 }));

      // 스크롤
      setTimeout(() => {
        endRef.current?.scrollIntoView({ behavior: "smooth" });
      }, 100);
    },
    []
  );

  const handleTurnPaused = useCallback(
    (payload: TurnPausedPayload) => {
      setIsInputDisabled(false);
      setTurns((prev) =>
        prev.map((t) =>
          t.turnId === payload.turn_id ? { ...t, isStreaming: false } : t
        )
      );
      streamingTurnIdRef.current = null;
      showToast(`응답이 일시 중지되었습니다: ${payload.reason}`, 5000);
    },
    [showToast]
  );

  const handleError = useCallback(
    (payload: ErrorPayload) => {
      showToast(`오류: ${payload.message}`, 5000);
      if (payload.fatal) {
        setIsInputDisabled(false);
        streamingTurnIdRef.current = null;
      }
    },
    [showToast]
  );

  // Regen SSE 핸들러
  const handleRegenStarted = useCallback(
    (payload: RegenStartedPayload) => {
      regen.startRegen(payload.candidate_id);
      setIsInputDisabled(true);
    },
    [regen]
  );

  const handleRegenCompleted = useCallback(
    (_payload: RegenCompletedPayload) => {
      regen.completeRegen();
      setIsInputDisabled(false);
    },
    [regen]
  );

  // SSE 훅
  const { startStream } = useSceneStream({
    onTurnStarted: handleTurnStarted,
    onTextChunk: handleTextChunk,
    onAudioFragment: handleAudioFragment,
    onSceneImage: handleSceneImage,
    onRefusalDetected: handleRefusalDetected,
    onSuggestions: handleSuggestions,
    onTurnComplete: handleTurnComplete,
    onTurnPaused: handleTurnPaused,
    onError: handleError,
    onRegenStarted: handleRegenStarted,
    onRegenCompleted: handleRegenCompleted,
    // Branch 이벤트는 9~11단계 구현 예정 (placeholder)
    onBranchStarted: (p) => console.debug("[branch_started]", p),
    onBranchProgress: (p) => console.debug("[branch_progress]", p),
    onBranchCompleted: (p) => console.debug("[branch_completed]", p),
    onBranchFailed: (p) => console.debug("[branch_failed]", p),
    // memory_updated, token_usage는 9~11단계
    onMemoryUpdated: (p) => console.debug("[memory_updated]", p),
    onTokenUsage: (p) => console.debug("[token_usage]", p),
  });

  // ---- 진입 시 GET /scene/state ----

  useEffect(() => {
    void (async () => {
      try {
        const res = await fetch(`/scene/state`, {
          headers: {
            "X-User-Id": settings.userId,
            "X-Session-Id": settings.sessionId,
            "X-Story-Id": storyId,
          },
        });

        if (!res.ok) return;

        const data: SceneStateResponse = await res.json();

        // 설정 동기화
        updateSettings({
          voiceMode: data.voice_mode,
          imageEnabled: data.image_enabled,
          activeProvider: data.active_provider,
        });

        // 세션 메타
        setSessionMeta({
          title: data.session_meta.title,
          turnCount: data.session_meta.turn_count,
          timeOfDay: data.time_of_day,
        });

        // 마지막 턴 복원 (씬 상태에서)
        if (data.last_text) {
          const chunkType = inferChunkType(data.last_text);
          setTurns([
            {
              turnId: data.current_turn_id,
              role: chunkType === "narration" ? "narration" : "character",
              text: data.last_text,
              images: data.last_image_url
                ? [{ url: data.last_image_url, placeholderIndex: 0, arrivedAfterComplete: false }]
                : [],
              suggestions: [],
              isStreaming: false,
            },
          ]);
        }

        // Regen 후보 복원
        if (data.regen_state.has_candidates && data.regen_state.candidates.length > 0) {
          const candidates = data.regen_state.candidates.map((c) => ({
            candidateId: c.candidate_id,
            text: c.text,
            images: c.image_url
              ? [{ url: c.image_url, placeholderIndex: 0 }]
              : [],
            suggestions: c.suggestions,
            createdAt: c.created_at,
          }));

          const selectedIndex = data.regen_state.selected_candidate_id ?? 0;
          regen.restoreFromState(candidates, selectedIndex);
        }
      } catch (err) {
        console.warn("[Play] /scene/state 실패:", err);
      }
    })();
    // 진입 1회만 실행
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [storyId]);

  // ---- 턴 전송 ----

  const sendTurn = useCallback(
    (text: string) => {
      if (!text.trim() || isInputDisabled) return;

      // Regen 후보가 있으면 자동 선택 처리 (UI_SPEC §6.8 휘발성 정책)
      if (regen.regenState.candidates.length > 0 && regen.activeCandidate) {
        void selectRegenCandidate(regen.activeCandidate.candidateId);
      }

      // 사용자 입력 턴 추가
      const userTurnId = Date.now(); // 임시 ID (backend 할당 전)
      setTurns((prev) => [
        ...prev,
        {
          turnId: userTurnId,
          role: "user",
          text,
          images: [],
          suggestions: [],
          isStreaming: false,
        },
      ]);
      setInputText("");
      setCurrentSuggestions([]);

      // textarea 높이 리셋
      if (textareaRef.current) {
        textareaRef.current.style.height = "auto";
      }

      startStream(
        "/scene/turn",
        {
          user_input: text,
          overrides: {
            voice_mode: settings.voiceMode,
            image_enabled: settings.imageEnabled,
            suggestions_enabled: settings.suggestions.enabled,
            active_provider: settings.activeProvider,
          },
        },
        {
          "X-User-Id": settings.userId,
          "X-Session-Id": settings.sessionId,
          "X-Story-Id": storyId,
        }
      );
    },
    [isInputDisabled, regen, settings, storyId, startStream]
  );

  // ---- Regen 후보 선택 ----

  const selectRegenCandidate = useCallback(
    async (candidateId: number) => {
      try {
        await fetch("/scene/turn/regenerate/select", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-User-Id": settings.userId,
            "X-Session-Id": settings.sessionId,
            "X-Story-Id": storyId,
          },
          body: JSON.stringify({ candidate_id: candidateId }),
        });
        regen.clearCandidates();
      } catch (err) {
        console.warn("[Play] regenerate/select 실패:", err);
      }
    },
    [settings, storyId, regen]
  );

  // ---- Regenerate 시작 ----

  const startRegen = useCallback(() => {
    startStream(
      "/scene/turn/regenerate",
      {},
      {
        "X-User-Id": settings.userId,
        "X-Session-Id": settings.sessionId,
        "X-Story-Id": storyId,
      }
    );
  }, [settings, storyId, startStream]);

  // ---- textarea auto-grow ----

  const handleTextareaChange = (e: ChangeEvent<HTMLTextAreaElement>) => {
    setInputText(e.target.value);
    // auto-grow
    const el = e.target;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendTurn(inputText);
    }
  };

  // ---- 추천답변 선택 ----

  const handleSuggestionSelect = useCallback(
    (text: string) => {
      if (settings.suggestions.clickAutoSend) {
        sendTurn(text);
      } else {
        setInputText(text);
        textareaRef.current?.focus();
      }
    },
    [settings.suggestions.clickAutoSend, sendTurn]
  );

  // ---- 마지막 LLM 턴 식별 ----

  const llmTurns = turns.filter((t) => t.role !== "user");
  const lastLlmTurnId = llmTurns.length > 0 ? llmTurns[llmTurns.length - 1].turnId : null;

  // ---- 렌더 ----

  return (
    <div className="min-h-screen" style={{ backgroundColor: "var(--color-sky-canvas)" }}>
      {/* 상단 dawn-bg 페이드 (420px) */}
      <div className="dawn-bg absolute top-0 left-0 right-0 h-[420px] pointer-events-none" />

      {/* ===== Story Head Bar (UI_SPEC §5.3.3) ===== */}
      <div className="sticky top-0 z-50 px-6 pt-4">
        <div
          className="frost-card flex items-center justify-between p-3 pl-5 max-w-4xl mx-auto"
          style={{ borderRadius: 22 }}
        >
          {/* 좌측: 뒤로 가기 + 스토리 정보 */}
          <div className="flex items-center gap-3">
            <button
              onClick={() => void navigate({ to: "/" })}
              aria-label="뒤로 가기"
              className="h-9 w-9 rounded-full hover:bg-black/5 flex items-center justify-center
                         transition-colors shrink-0"
            >
              <ArrowLeft className="h-5 w-5 text-[#3e3e3e]" />
            </button>

            {/* 스토리 정보 */}
            <div>
              <p className="text-[13px] font-medium leading-tight text-[#000000]">
                {sessionMeta.title}
              </p>
              <p className="text-[11px] text-[#636363] leading-tight">
                턴 {sessionMeta.turnCount}
                {sessionMeta.timeOfDay ? ` · ${sessionMeta.timeOfDay}` : ""}
              </p>
            </div>
          </div>

          {/* 우측: 액션 칩들 */}
          <div className="flex items-center gap-2">
            {/* TTS 토글 */}
            <button
              onClick={() =>
                updateSettings({
                  voiceMode: settings.voiceMode === "full" ? "dialogue_only" : "full",
                })
              }
              className="chip"
              aria-label="TTS 토글"
            >
              {settings.voiceMode === "full" ? (
                <>
                  <Volume2 className="h-3 w-3 text-[#007aff]" />
                  <span>TTS 켜짐</span>
                </>
              ) : (
                <>
                  <VolumeX className="h-3 w-3 text-[#636363]" />
                  <span>TTS 꺼짐</span>
                </>
              )}
            </button>

            {/* 이미지 토글 */}
            <button
              onClick={() => updateSettings({ imageEnabled: !settings.imageEnabled })}
              className="chip"
              aria-label="장면 이미지 토글"
            >
              {settings.imageEnabled ? (
                <>
                  <ImageIcon className="h-3 w-3 text-[#007aff]" />
                  <span>장면 ON</span>
                </>
              ) : (
                <>
                  <ImageOff className="h-3 w-3 text-[#636363]" />
                  <span>장면 OFF</span>
                </>
              )}
            </button>

            {/* ⋯ 더보기 메뉴 */}
            <div className="relative">
              <button
                onClick={() => setHeadMenuOpen((v) => !v)}
                aria-label="더 보기"
                className="h-9 w-9 rounded-full hover:bg-black/5 flex items-center justify-center
                           transition-colors border border-black/5"
              >
                <MoreHorizontal className="h-4 w-4 text-[#636363]" />
              </button>

              {headMenuOpen && (
                <div
                  className="absolute right-0 top-full mt-1 z-50 frost-card rounded-[16px]
                             min-w-[180px] py-1 shadow-md"
                >
                  {[
                    "LLM 전환",
                    "메모리 편집",
                    "설정",
                    ...(settings.debug.enabled ? ["디버그 콘솔"] : []),
                    "에피소드 목록",
                    "이 세션 삭제",
                  ].map((label) => (
                    <button
                      key={label}
                      className="w-full text-left px-4 py-2 text-[13px] hover:bg-black/5
                                 transition-colors text-[#3e3e3e]"
                      onClick={() => {
                        setHeadMenuOpen(false);
                        showToast(`${label} — 9~11단계 구현 예정`);
                      }}
                    >
                      {label}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* ===== Transcript 영역 (UI_SPEC §5.3.4) ===== */}
      <div className="relative flex-1 px-6 py-10 mx-auto max-w-3xl space-y-6">
        {turns.map((turn, idx) => {
          const isLastLlm = turn.turnId === lastLlmTurnId && turn.role !== "user";

          return (
            <div key={`${turn.turnId}-${idx}`} className="group relative">
              {/* TurnMenu (hover 시 노출) */}
              <div className="absolute right-0 top-0 z-10">
                <TurnMenu
                  turnId={turn.turnId}
                  role={turn.role}
                  isLastLlmTurn={isLastLlm}
                  onRegenerate={isLastLlm ? startRegen : undefined}
                  onEdit={() => showToast("수정 기능은 9단계 구현 예정")}
                  onDelete={() => showToast("삭제 기능은 9단계 구현 예정")}
                  onBranch={() => showToast("분기 기능은 9단계 구현 예정")}
                />
              </div>

              {/* RegenCompareBar — 마지막 LLM 턴에 후보가 있으면 교체 표시 */}
              {isLastLlm && regen.regenState.candidates.length > 0 ? (
                <RegenCompareBar
                  candidates={regen.regenState.candidates}
                  activeIndex={regen.regenState.activeIndex}
                  isGenerating={regen.regenState.isGenerating}
                  onChangeIndex={regen.setActiveIndex}
                  onSelect={(candidateId) => void selectRegenCandidate(candidateId)}
                  onClose={() => {
                    // 첫 후보 강제 선택 처리
                    const first = regen.regenState.candidates[0];
                    if (first) void selectRegenCandidate(first.candidateId);
                    else regen.clearCandidates();
                  }}
                />
              ) : (
                <TurnBlock
                  turn={turn}
                  isLastLlm={isLastLlm}
                  audioPlaying={audioQueue.currentTurnId === turn.turnId && audioQueue.playing}
                  audioDuration={audioQueue.currentFragmentDuration ?? undefined}
                  onReplay={() => audioQueue.replayTurn(turn.turnId)}
                />
              )}
            </div>
          );
        })}

        {/* 스크롤 앵커 */}
        <div ref={endRef} />
      </div>

      {/* ===== Composer 영역 (UI_SPEC §5.3.5) ===== */}
      <div
        className="sticky bottom-0 px-6 pb-6 pt-2"
        style={{
          background:
            "linear-gradient(to top, var(--color-sky-canvas) 60%, rgba(247,247,247,0.9) 80%, transparent)",
        }}
      >
        <div className="mx-auto max-w-3xl">
          {/* 추천답변 바 */}
          <SuggestionsBar
            suggestions={currentSuggestions}
            autoSend={settings.suggestions.clickAutoSend}
            enabled={settings.suggestions.enabled}
            onSelect={handleSuggestionSelect}
          />

          {/* 입력창 */}
          <div
            className="bubble-card flex items-end gap-2 p-2 pl-5"
            style={{ borderRadius: 22 }}
          >
            <textarea
              ref={textareaRef}
              rows={1}
              value={inputText}
              onChange={handleTextareaChange}
              onKeyDown={handleKeyDown}
              disabled={isInputDisabled}
              placeholder="상황 설명이나 대사를 입력하세요…"
              className="flex-1 resize-none bg-transparent outline-none text-[15px] py-3
                         placeholder:text-[#636363] max-h-40 leading-relaxed"
              style={{ fontFamily: "var(--font-sans)" }}
            />

            {/* 다시 생성 버튼 */}
            <button
              onClick={startRegen}
              disabled={isInputDisabled || lastLlmTurnId === null}
              aria-label="다시 생성"
              className="h-11 w-11 rounded-full bg-white/70 border border-black/5
                         flex items-center justify-center hover:bg-white
                         disabled:opacity-30 transition-all"
            >
              <RefreshCw className="h-4 w-4 text-[#3e3e3e]" />
            </button>

            {/* 보내기 버튼 */}
            <button
              onClick={() => sendTurn(inputText)}
              disabled={isInputDisabled || !inputText.trim()}
              aria-label="보내기"
              className="h-11 w-11 rounded-full flex items-center justify-center
                         disabled:opacity-30 transition-all"
              style={{
                backgroundColor: "var(--color-portal-blue)",
                color: "#fff",
              }}
            >
              <Send className="h-4 w-4" />
            </button>
          </div>

          {/* 캡션 */}
          <p className="text-center text-[11px] text-[#636363] mt-3">
            AI가 상황과 대사를 이어 씁니다 · Shift+Enter 줄바꿈
          </p>
        </div>
      </div>

      {/* ===== Toast ===== */}
      {toast && (
        <div
          className="fixed bottom-28 left-1/2 -translate-x-1/2 z-50
                     frost-card px-4 py-2 rounded-[22px] text-[13px] text-[#3e3e3e]
                     shadow-md pointer-events-none"
        >
          {toast}
        </div>
      )}
    </div>
  );
}

// ---- TurnBlock 컴포넌트 ----

interface TurnBlockProps {
  turn: TurnEntry;
  isLastLlm: boolean;
  audioPlaying: boolean;
  audioDuration?: number;
  onReplay: () => void;
}

function TurnBlock({ turn, audioPlaying, audioDuration, onReplay }: TurnBlockProps) {
  if (turn.role === "user") {
    return (
      <div className="flex justify-end">
        <div
          className="bubble-card max-w-[78%] px-5 py-3"
          style={{ borderRadius: 22, background: "rgba(0,122,255,0.08)" }}
        >
          <p className="text-[15px] leading-relaxed text-[#000000]">{turn.text}</p>
        </div>
      </div>
    );
  }

  if (turn.role === "narration") {
    return (
      <div className="space-y-3">
        {/* 이미지 */}
        {turn.images.length > 0 && (
          <SceneRenderer
            images={turn.images.map((img) => ({
              url: img.url,
              placeholderIndex: img.placeholderIndex,
              arrivedAfterComplete: img.arrivedAfterComplete,
            }))}
          />
        )}
        {/* 나레이션 텍스트 */}
        <p className="text-[15px] leading-[1.8] text-[#3e3e3e] italic px-2">
          <TextStreamer
            text={turn.text}
            speaking={audioPlaying}
            audioDuration={audioDuration}
            immediate={!turn.isStreaming}
          />
        </p>
      </div>
    );
  }

  // character block
  return (
    <div className="flex gap-3 items-start">
      {/* 아바타 */}
      <div
        className="h-10 w-10 rounded-full bg-[#000000] text-white grid place-items-center
                   shrink-0 text-sm"
        style={{ fontFamily: "var(--font-display)" }}
      >
        L
      </div>

      {/* 카드 */}
      <div className="frost-card max-w-[82%] px-5 py-4" style={{ borderRadius: 22 }}>
        {/* 이름 행 */}
        <div className="flex items-center justify-between gap-3 mb-1.5">
          <span className="font-medium text-sm text-[#000000]">라나</span>
          <button
            onClick={onReplay}
            aria-label={audioPlaying ? "재생 중지" : "듣기"}
            className="flex items-center gap-1 text-[11px] text-[#636363] hover:text-[#007aff]
                       transition-colors"
          >
            <Volume2 className="h-3 w-3" />
            {audioPlaying ? "재생 중" : "듣기"}
          </button>
        </div>

        {/* 대사 */}
        <p className="text-[15px] leading-relaxed text-[#000000]">
          <TextStreamer
            text={turn.text}
            speaking={audioPlaying}
            audioDuration={audioDuration}
            immediate={!turn.isStreaming}
          />
        </p>

        {/* 파형 (재생 중) */}
        {audioPlaying && <WaveformBars />}
      </div>
    </div>
  );
}

// ---- Waveform 시각화 ----

function WaveformBars() {
  return (
    <div className="flex items-end gap-[3px] mt-2 h-5">
      {Array.from({ length: 7 }).map((_, i) => (
        <span
          key={i}
          className="waveform-bar"
          style={{ animationDelay: `${i * 80}ms` }}
        />
      ))}
    </div>
  );
}
