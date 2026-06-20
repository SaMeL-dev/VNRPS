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
 *   턴 수정: POST /turn/edit
 *   턴 삭제: POST /turn/delete
 *   분기: POST /scene/branch (SSE)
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
import { toast } from "sonner";
import SettingsPanel from "../components/SettingsPanel";
import LLMSwitcher, { RefusalDialog } from "../components/LLMSwitcher";
import DebugConsole, { useDebugConsoleData } from "../components/DebugConsole";
import type { ActiveProvider, ClaudeModelId } from "../contexts/SettingsContext";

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
  Square,
  ImageOff,
  Image as ImageIcon,
  Check,
} from "lucide-react";

import { useSettings } from "../contexts/SettingsContext";
import { useGauge } from "../contexts/GaugeContext";
import { useSceneStream } from "../hooks/useSceneStream";
import { useAudioQueue } from "../hooks/useAudioQueue";
import { useRegenCandidates } from "../hooks/useRegenCandidates";
import { useServiceHealth } from "../hooks/useServiceHealth";

import SceneRenderer from "../components/SceneRenderer";
import TextStreamer, { formatNarration } from "../components/TextStreamer";
import SuggestionsBar from "../components/SuggestionsBar";
import TurnMenu from "../components/TurnMenu";
import RegenCompareBar from "../components/RegenCompareBar";
import ServiceWarningChips from "../components/ServiceWarningChips";
import {
  TurnDeleteDialog,
  BranchDialog,
  BranchFailedDialog,
  SimpleConfirmDialog,
} from "../components/ConfirmDialog";

import type {
  TurnStartedPayload,
  TextChunkPayload,
  AudioFragmentPayload,
  SceneImagePayload,
  RefusalDetectedPayload,
  SuggestionsPayload,
  MemoryUpdatedPayload,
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
} from "../hooks/useSceneStream";

// ---- 타입 ----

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
}

// 삭제 다이얼로그 상태
interface DeleteDialogState {
  open: boolean;
  turnId: number;
  isFirstTurn: boolean;
}

// 분기 다이얼로그 상태
interface BranchDialogState {
  open: boolean;
  fromTurnId: number;
}

// branch_failed 다이얼로그 상태
interface BranchFailedDialogState {
  open: boolean;
  errorMessage: string;
  rolledBack: boolean;
}

// fatal error 다이얼로그 상태
interface FatalErrorDialogState {
  open: boolean;
  message: string;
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

// ---- 전체 턴 히스토리 응답 타입 (GET /scene/turns — QA 4-2/4-3) ----

interface TurnsHistoryResponse {
  session_id: string;
  story_id: string;
  total: number;
  turns: Array<{
    turn_id: number;
    user_input: string;
    assistant_response: string;
    day: number;
    time_of_day: string;
    image_url: string | null;
    audio_url: string | null;
    suggestions: string[];
    edited_by_user: boolean;
  }>;
}

// ---- 메인 컴포넌트 ----

export default function Play() {
  // 파일 기반 라우팅: Route.useParams()로 타입 안전하게 파라미터 접근 (UI_SPEC §4.2)
  const { id: storyId } = Route.useParams();
  const navigate = useNavigate();
  const { settings, updateSettings, setSession, clearSession } = useSettings();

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

  // 세션별 입력창 드래프트 캐시 (QA 5라운드 UX 회귀):
  // 세션 A에서 작성하던 텍스트는 세션 B로 이동 시 사라져야 하고,
  // 다시 세션 A로 복귀 시 그대로 복구되어야 한다.
  // sessionId → 작성 중 텍스트 매핑. 컴포넌트 수명 동안만 유지(새로고침 시 자연 폐기).
  const inputDraftsRef = useRef<Map<string, string>>(new Map());
  const previousSessionIdRef = useRef<string | null>(null);

  // 추천답변
  const [currentSuggestions, setCurrentSuggestions] = useState<string[]>([]);

  // 분기 진행 Toast (branch_completed 전까지 지속 — Sonner dismiss용 ID)
  const branchToastIdRef = useRef<string | number | null>(null);

  // 이 세션 삭제 다이얼로그
  const [sessionDeleteDialogOpen, setSessionDeleteDialogOpen] = useState(false);

  // 헤더 메뉴 열림 여부
  const [headMenuOpen, setHeadMenuOpen] = useState(false);

  // SettingsPanel 열림 여부
  const [settingsPanelOpen, setSettingsPanelOpen] = useState(false);

  // LLMSwitcher 다이얼로그 (헤드 메뉴 진입)
  const [llmSwitcherOpen, setLlmSwitcherOpen] = useState(false);

  // 거부 감지 케이스 다이얼로그 (turn_paused → refusal_max_retry)
  const [refusalDialogOpen, setRefusalDialogOpen] = useState(false);
  const [refusalRetryCount, setRefusalRetryCount] = useState(0);
  // 거부 후 재시도용 마지막 입력 보존 ref
  const lastInputRef = useRef<string>("");

  // DebugConsole 열림 여부
  const [debugConsoleOpen, setDebugConsoleOpen] = useState(false);

  // DebugConsole 데이터 수집
  const debugData = useDebugConsoleData();

  // 인라인 편집 상태
  const [editingTurnId, setEditingTurnId] = useState<number | null>(null);
  const [editingText, setEditingText] = useState("");

  // 삭제 다이얼로그 상태
  const [deleteDialog, setDeleteDialog] = useState<DeleteDialogState>({
    open: false,
    turnId: 0,
    isFirstTurn: false,
  });

  // 분기 다이얼로그 상태
  const [branchDialog, setBranchDialog] = useState<BranchDialogState>({
    open: false,
    fromTurnId: 0,
  });

  // branch_failed 다이얼로그 상태
  const [branchFailedDialog, setBranchFailedDialog] = useState<BranchFailedDialogState>({
    open: false,
    errorMessage: "",
    rolledBack: false,
  });

  // fatal error 다이얼로그 상태
  const [fatalErrorDialog, setFatalErrorDialog] = useState<FatalErrorDialogState>({
    open: false,
    message: "",
  });

  // 스크롤 앵커
  const endRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  // 오디오 큐
  const audioQueue = useAudioQueue(settings.voiceMode);

  // Regen 후보
  const regen = useRegenCandidates();

  // GaugeContext — memory_updated(gauge_changed) 수신 시 GaugePanel 갱신
  const { updateFromSSE: updateGauge } = useGauge();

  // 외부 서비스 경고 chip (SPEC §3.1 에러 케이스 / SPEC §4.4)
  // GET /health 폴링 + SSE error 이벤트 결합
  const { warnings: serviceWarnings, notifySseError } = useServiceHealth();

  // 현재 스트리밍 중인 턴 ID ref (클로저 문제 방지)
  const streamingTurnIdRef = useRef<number | null>(null);

  // 분기 진행 중 새 세션 ID 보관 (branch_completed 전환 시 사용)
  const pendingBranchSessionIdRef = useRef<string | null>(null);

  // ---- Toast 표시 (Sonner) ----

  const showToast = useCallback((msg: string, durationMs = 3000) => {
    toast(msg, { duration: durationMs });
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
      },
    ]);
  }, []);

  const handleTextChunk = useCallback((payload: TextChunkPayload) => {
    // Regen 스트리밍 청크는 useRegenCandidates로 라우팅
    if (payload.candidate_id !== null) {
      regen.appendChunkToActive(payload.text);
      return;
    }

    const turnId = streamingTurnIdRef.current;
    if (turnId === null) return;

    setTurns((prev) =>
      prev.map((t) => {
        if (t.turnId !== turnId) return t;
        return { ...t, text: t.text + payload.text };
      })
    );
  }, [regen]);

  const handleAudioFragment = useCallback(
    (payload: AudioFragmentPayload) => {
      const turnId = streamingTurnIdRef.current;
      if (turnId === null) return;

      // Regen 컨텍스트 오디오는 선택 후 재호출 정책 (UI_SPEC §7.2)
      if (payload.candidate_id !== null) return;

      void audioQueue.enqueue({
        audio_b64: payload.audio_b64,
        index: payload.index,
        turnId,
        chunkType: "character",
        duration_ms: payload.duration_ms,
      });
    },
    [audioQueue]
  );

  const handleSceneImage = useCallback(
    (payload: SceneImagePayload) => {
      // image_enabled=false 면 이미지 처리 skip (S-08)
      if (!settings.imageEnabled) return;

      // Regen 후보 이미지는 useRegenCandidates로 라우팅
      if (payload.candidate_id !== null) {
        const byteCharsR = atob(payload.image_b64);
        const byteArrR = new Uint8Array(byteCharsR.length);
        for (let i = 0; i < byteCharsR.length; i++) byteArrR[i] = byteCharsR.charCodeAt(i);
        const blobR = new Blob([byteArrR], { type: "image/png" });
        regen.addImageToActive({ url: URL.createObjectURL(blobR), placeholderIndex: payload.placeholder_index });
        return;
      }

      const turnId = streamingTurnIdRef.current;
      if (turnId === null) return;

      const byteChars = atob(payload.image_b64);
      const byteArr = new Uint8Array(byteChars.length);
      for (let i = 0; i < byteChars.length; i++) byteArr[i] = byteChars.charCodeAt(i);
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
    },
    [settings.imageEnabled, regen]
  );

  const handleRefusalDetected = useCallback(
    (payload: RefusalDetectedPayload) => {
      if (payload.user_action_required) {
        showToast("응답이 거부되었습니다. LLM을 전환하거나 다시 시도해주세요.", 5000);
      } else {
        showToast("응답 재시도 중…");
      }
      setRefusalRetryCount(payload.retry_count);
      debugData.appendSseEvent("refusal_detected", payload);
      debugData.appendError(
        "refusal",
        `거부 감지 (retry ${payload.retry_count})`,
        payload.raw_excerpt
      );
    },
    [showToast, debugData]
  );

  const handleSuggestions = useCallback(
    (payload: SuggestionsPayload) => {
      // Regen 후보 suggestions는 useRegenCandidates로 라우팅
      if (payload.candidate_id !== null) {
        regen.setSuggestionsForActive([...payload.items]);
        return;
      }

      setCurrentSuggestions(payload.items);

      const turnId = streamingTurnIdRef.current;
      if (turnId === null) return;
      setTurns((prev) =>
        prev.map((t) =>
          t.turnId === turnId ? { ...t, suggestions: [...payload.items] } : t
        )
      );
    },
    [regen]
  );

  const handleTurnComplete = useCallback(
    (_payload: TurnCompletePayload) => {
      setIsInputDisabled(false);
      setTurns((prev) =>
        prev.map((t) =>
          t.turnId === streamingTurnIdRef.current ? { ...t, isStreaming: false } : t
        )
      );
      streamingTurnIdRef.current = null;

      setSessionMeta((prev) => ({ ...prev, turnCount: prev.turnCount + 1 }));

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

      // refusal_max_retry → RefusalDialog 활성 (S-15)
      if (payload.reason === "refusal_max_retry") {
        setRefusalDialogOpen(true);
        debugData.appendSseEvent("turn_paused", payload);
        debugData.appendError("refusal", "LLM 응답 거부 최대 재시도 초과", payload.reason);
      } else {
        showToast(`응답이 일시 중지되었습니다: ${payload.reason}`, 5000);
        debugData.appendSseEvent("turn_paused", payload);
      }
    },
    [showToast, debugData]
  );

  const handleError = useCallback(
    (payload: ErrorPayload) => {
      // DebugConsole Errors 탭 배선 (S16-07) — fatal 여부와 무관하게 항상 기록
      debugData.appendSseEvent("error", payload);
      debugData.appendError(
        payload.fatal ? "api_error" : "unknown",
        `[${payload.stage}] ${payload.code}: ${payload.message}`,
        payload.fallback_applied ? `fallback_applied: ${payload.fallback_applied}` : undefined
      );

      if (payload.fatal) {
        setIsInputDisabled(false);
        streamingTurnIdRef.current = null;
        // fatal error → ConfirmDialog (UI_SPEC §7.4)
        setFatalErrorDialog({ open: true, message: payload.message });
      } else {
        // fatal: false → Toast 경고 + 폴백 진행
        showToast(`오류: ${payload.message}`, 5000);
        // 서비스 다운 경고 chip 등록 (SPEC §3.1 / §4.4)
        // fallback_applied가 "text_only" / "no_image" 등인 경우만 chip 등록됨
        notifySseError(payload);
      }
    },
    [showToast, notifySseError, debugData]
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

  // Branch SSE 핸들러

  const handleBranchStarted = useCallback((payload: BranchStartedPayload) => {
    pendingBranchSessionIdRef.current = payload.new_session_id;
    // Sonner loading toast — id 보관하여 나중에 dismiss/update 가능
    branchToastIdRef.current = toast.loading("새 에피소드 생성 중…", { duration: Infinity });
    setIsInputDisabled(true);
  }, []);

  const handleBranchProgress = useCallback((payload: BranchProgressPayload) => {
    const stageLabel: Record<string, string> = {
      copy_db: "SQLite 복사 중",
      copy_chroma_db: "벡터 DB 복사 중",
      copy_scene_cache: "이미지 복사 중",
      register_session: "세션 등록 중",
    };
    const label = stageLabel[payload.stage] ?? payload.stage;
    const pct = Math.round(payload.progress * 100);
    // 기존 loading toast 업데이트
    if (branchToastIdRef.current !== null) {
      toast.loading(`${label}… (${pct}%)`, {
        id: branchToastIdRef.current,
        duration: Infinity,
      });
    }
  }, []);

  const handleBranchCompleted = useCallback(
    (payload: BranchCompletedPayload) => {
      // loading toast dismiss
      if (branchToastIdRef.current !== null) {
        toast.dismiss(branchToastIdRef.current);
        branchToastIdRef.current = null;
      }
      setIsInputDisabled(false);
      pendingBranchSessionIdRef.current = null;

      // 새 세션으로 자동 전환 (UI_SPEC §6.7 §7.3)
      setSession(storyId, payload.new_session_id);
      showToast(`새 에피소드 "${payload.session_meta.title}"로 이동합니다.`, 3000);

      // play 화면 재진입: 같은 경로에서 storyId 유지 + 새 세션 ID로 전환
      // sessionId는 SettingsContext에서 이미 갱신됨 → 다음 GET /scene/state에서 반영
      setTimeout(() => {
        // 트랜스크립트 초기화 후 재로드
        setTurns([]);
        setCurrentSuggestions([]);
        regen.clearCandidates();
        void navigate({ to: `/play/${storyId}` });
      }, 1500);
    },
    [storyId, setSession, showToast, navigate, regen]
  );

  const handleBranchFailed = useCallback(
    (payload: BranchFailedPayload) => {
      if (branchToastIdRef.current !== null) {
        toast.dismiss(branchToastIdRef.current);
        branchToastIdRef.current = null;
      }
      setIsInputDisabled(false);
      pendingBranchSessionIdRef.current = null;
      // branch_failed → ConfirmDialog (S-13, UI_SPEC §7.4)
      setBranchFailedDialog({
        open: true,
        errorMessage: payload.message,
        rolledBack: payload.rolled_back,
      });
    },
    []
  );

  // 디버그 캡처 핸들러 (API_SPEC §6.3.18, v0.2.18 신규) — DebugConsole Prompts/Responses 탭
  // turn_complete 직전 도착, debug.enabled=true 시만 1회 발화 (메인 턴 한정)
  const handleDebugCapture = useCallback(
    (payload: DebugCapturePayload) => {
      debugData.appendSseEvent("debug_capture", payload);
      debugData.appendPrompt(payload.turn_id, payload.prompt_sections);
      debugData.appendResponse(
        payload.turn_id,
        payload.raw_response,
        payload.parsed_meta_tags,
        payload.final_text
      );
    },
    [debugData]
  );

  // SSE 훅 (branch 핸들러 실구현)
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
    onBranchStarted: handleBranchStarted,
    onBranchProgress: handleBranchProgress,
    onBranchCompleted: handleBranchCompleted,
    onBranchFailed: handleBranchFailed,
    onDebugCapture: handleDebugCapture,
    onMemoryUpdated: (p: MemoryUpdatedPayload) => {
      console.debug("[memory_updated]", p);
      debugData.appendSseEvent("memory_updated", p);
      debugData.appendMemoryUpdated(p);

      if (p.trigger === "gauge_changed") {
        // gauge_changed → GaugePanel 실시간 갱신 (UI_SPEC §7.1, §6.15)
        // gauge_state 페이로드가 동봉된 경우만 처리 (API_SPEC §6.3.7)
        if (p.gauge_state) {
          // entry_id 규칙: rel_gauge_<character> (API_SPEC §11.6)
          const characterId = p.entry_id.replace("rel_gauge_", "");
          updateGauge({
            character_id: characterId,
            affection: p.gauge_state.affection,
            submission: p.gauge_state.submission,
            stage: p.gauge_state.stage,
            delta: p.gauge_state.delta,
          });
        }
        // gauge_changed는 MemoryEditor 새로고침 불필요 (관계 계층의 내부 JSON 갱신)
        return;
      }

      // 그 외 trigger → MemoryEditor 새로고침 흐름 유지 (회귀 방지)
      // turn_window_threshold / time_advance_day / slot_overflow /
      // user_edit / turn_edit / turn_delete
      // (현재 구현: MemoryEditor는 독립 컴포넌트로 열려있을 때 해당 tier 새로고침)
      // NOTE: MemoryEditor 자동 새로고침 연결은 MemoryEditor 내부 구현 시 처리
    },
    onTokenUsage: (p) => {
      console.debug("[token_usage]", p);
      const turnId = streamingTurnIdRef.current ?? 0;
      debugData.appendTokenUsage(turnId, p);
      debugData.appendSseEvent("token_usage", p);
    },
  });

  // ---- 단축키 (UI_SPEC §8.2) ----

  useEffect(() => {
    const handler = (e: globalThis.KeyboardEvent) => {
      // Cmd/Ctrl + , → SettingsPanel 토글
      if ((e.metaKey || e.ctrlKey) && e.key === ",") {
        e.preventDefault();
        setSettingsPanelOpen((v) => !v);
      }
      // Cmd/Ctrl + Shift + D → DebugConsole 토글 (debug.enabled 활성 시만)
      if ((e.metaKey || e.ctrlKey) && e.shiftKey && e.key === "D") {
        if (settings.debug.enabled) {
          e.preventDefault();
          setDebugConsoleOpen((v) => !v);
        }
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [settings.debug.enabled]);

  // ---- 진입 시 GET /scene/state (S-09 regen_state 복원 포함) ----

  useEffect(() => {
    // 입력창 드래프트 캐시 처리 (QA 5라운드):
    // 1) 이전 세션의 inputText를 Map에 저장
    // 2) 새 세션 진입 시 Map에서 복원(없으면 빈 문자열)
    const prevSession = previousSessionIdRef.current;
    if (prevSession && prevSession !== settings.sessionId) {
      inputDraftsRef.current.set(prevSession, inputText);
    }
    const restored = inputDraftsRef.current.get(settings.sessionId) ?? "";
    setInputText(restored);
    previousSessionIdRef.current = settings.sessionId;
    // textarea 높이는 다음 paint에서 자동 grow 핸들러가 처리
    if (textareaRef.current) {
      textareaRef.current.style.height = "auto";
      if (restored) {
        textareaRef.current.style.height = `${Math.min(textareaRef.current.scrollHeight, 160)}px`;
      }
    }

    void (async () => {
      try {
        // 세션 전환 시 이전 세션 잔상 제거 (QA 4-1: 같은 /play 경로 재진입 시 리마운트 없음)
        setTurns([]);
        setCurrentSuggestions([]);
        regen.clearCandidates();

        const res = await fetch(`/scene/state`, {
          headers: {
            "X-User-Id": settings.userId,
            "X-Session-Id": settings.sessionId,
            "X-Story-Id": storyId,
          },
        });

        if (!res.ok) return;

        const data: SceneStateResponse = await res.json();

        updateSettings({
          voiceMode: data.voice_mode,
          imageEnabled: data.image_enabled,
          activeProvider: data.active_provider,
        });

        setSessionMeta({
          title: data.session_meta.title,
          turnCount: data.session_meta.turn_count,
          timeOfDay: data.time_of_day,
        });

        // 전체 턴 히스토리 로드 (QA 4-2/4-3) — GET /scene/state는 마지막 턴만 주므로
        // 0턴부터 모두 복원하려면 별도 엔드포인트(GET /scene/turns)가 필요하다.
        try {
          const turnsRes = await fetch(`/scene/turns`, {
            headers: {
              "X-User-Id": settings.userId,
              "X-Session-Id": settings.sessionId,
              "X-Story-Id": storyId,
            },
          });
          if (turnsRes.ok) {
            const hist: TurnsHistoryResponse = await turnsRes.json();
            console.debug("[Play] /scene/turns 응답:", {
              session: settings.sessionId,
              total: hist.total,
              turn_ids: hist.turns.map((t) => t.turn_id),
            });
            const rebuilt: TurnEntry[] = [];
            for (const t of hist.turns) {
              // 한 row = (사용자 입력 + 라나 응답). user_input이 있으면 사용자 버블 분리.
              if (t.user_input && t.user_input.trim()) {
                rebuilt.push({
                  turnId: t.turn_id,
                  role: "user",
                  text: t.user_input,
                  images: [],
                  suggestions: [],
                  isStreaming: false,
                });
              }
              rebuilt.push({
                turnId: t.turn_id,
                role: "character",
                text: t.assistant_response,
                images: t.image_url
                  ? [{ url: t.image_url, placeholderIndex: 0, arrivedAfterComplete: false }]
                  : [],
                suggestions: t.suggestions ?? [],
                isStreaming: false,
              });
            }
            setTurns(rebuilt);

            // QA 5-6: 마지막 LLM 턴 suggestions를 Composer 영역에 복원
            const lastWithSuggestions = [...hist.turns]
              .reverse()
              .find((t) => (t.suggestions ?? []).length > 0);
            if (lastWithSuggestions) {
              setCurrentSuggestions(lastWithSuggestions.suggestions);
            }
          } else if (data.last_text) {
            // 폴백: 히스토리 엔드포인트 실패 시 마지막 턴만이라도 표시
            setTurns([
              {
                turnId: data.current_turn_id,
                role: "character",
                text: data.last_text,
                images: data.last_image_url
                  ? [{ url: data.last_image_url, placeholderIndex: 0, arrivedAfterComplete: false }]
                  : [],
                suggestions: [],
                isStreaming: false,
              },
            ]);
          }
        } catch (histErr) {
          console.warn("[Play] /scene/turns 실패:", histErr);
        }

        // Regen 후보 복원 (S-09)
        if (data.regen_state.has_candidates && data.regen_state.candidates.length > 0) {
          const candidates = data.regen_state.candidates.map((c) => ({
            candidateId: c.candidate_id,
            text: c.text,
            images: c.image_url ? [{ url: c.image_url, placeholderIndex: 0 }] : [],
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
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [storyId, settings.sessionId]);

  // ---- 0턴 opening 자산 도착 폴링 (QA 5라운드 3차 후속) ----
  //
  // POST /sessions·GET /scene/state는 opening_assets를 fire-and-forget으로 호출하므로
  // 첫 GET /scene/turns 시점에 ComfyUI 5–10s가 끝나지 않아 image_url=null로 도착.
  // SSE 흐름이 없는 새 세션 진입 직후 자동 보충을 위해 짧은 폴링으로 자산 도착 감지.
  //
  // 종료 조건: 0턴 character의 image·audio가 둘 다 도착하거나 max attempts 도달.
  // 세션 전환 시 cleanup.
  useEffect(() => {
    let attempts = 0;
    const maxAttempts = 12; // 약 60초 (5s * 12)
    let stopped = false;

    const interval = setInterval(async () => {
      attempts += 1;
      if (stopped || attempts > maxAttempts) {
        clearInterval(interval);
        return;
      }

      // 현재 state에 0턴 character가 있고 이미지·오디오 둘 다 채워졌으면 폴링 종료
      // (state 직접 참조 시 stale closure 위험 → 매 호출마다 setTurns 함수형으로 검사)
      let shouldFetch = false;
      setTurns((prev) => {
        const turn0 = prev.find((t) => t.turnId === 0 && t.role !== "user");
        // 0턴 자체가 없으면 폴링 대상 아님 — fetch 안 함
        if (!turn0) {
          shouldFetch = false;
          return prev;
        }
        const hasImage = turn0.images.length > 0;
        // audio 정보는 turn entry에 직접 없음 → 우선 image 기준으로만 종료 판정.
        // audio는 cache에 있으면 듣기 버튼이 자동 fetch 폴백.
        if (hasImage) {
          shouldFetch = false;
          stopped = true;
          return prev;
        }
        shouldFetch = true;
        return prev;
      });

      if (!shouldFetch) {
        if (stopped) clearInterval(interval);
        return;
      }

      try {
        const res = await fetch("/scene/turns", {
          headers: {
            "X-User-Id": settings.userId,
            "X-Session-Id": settings.sessionId,
            "X-Story-Id": storyId,
          },
        });
        // 세션이 삭제됐거나 존재하지 않는 경우 polling 즉시 종료 (dead session 방지)
        if (res.status === 404 || res.status === 410) {
          stopped = true;
          clearInterval(interval);
          return;
        }
        if (!res.ok) return;
        const hist: TurnsHistoryResponse = await res.json();
        const t0 = hist.turns.find((t) => t.turn_id === 0);
        // 회귀 차단 (Playwright 실측 — 옛 세션에서 폴링이 60초 동안 무한 호출됨):
        // (1) turn 0 자체가 없으면 폴링 의미 X
        // (2) turn 0의 user_input이 non-empty면 옛 세션 (opening 자리에 사용자 첫
        //     입력이 점유). opening 자산 도착할 일 없음 → 즉시 종료
        if (!t0) {
          stopped = true;
          clearInterval(interval);
          return;
        }
        if (t0.user_input && t0.user_input.trim()) {
          stopped = true;
          clearInterval(interval);
          return;
        }
        if (t0.image_url) {
          setTurns((prev) =>
            prev.map((entry) =>
              entry.turnId === 0 && entry.role !== "user"
                ? {
                    ...entry,
                    images:
                      entry.images.length > 0
                        ? entry.images
                        : [
                            {
                              url: t0.image_url as string,
                              placeholderIndex: 0,
                              arrivedAfterComplete: true,
                            },
                          ],
                  }
                : entry
            )
          );
          stopped = true;
          clearInterval(interval);
        }
      } catch (err) {
        console.debug("[Play] opening 자산 폴링 실패:", err);
      }
    }, 5000);

    return () => {
      stopped = true;
      clearInterval(interval);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [storyId, settings.sessionId]);

  // ---- Regen 후보 선택 (sendTurn이 참조하므로 먼저 정의) ----

  const selectRegenCandidate = useCallback(
    async (turnId: number, candidateId: number) => {
      try {
        await fetch("/scene/turn/regenerate/select", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-User-Id": settings.userId,
            "X-Session-Id": settings.sessionId,
            "X-Story-Id": storyId,
          },
          body: JSON.stringify({ turn_id: turnId, candidate_id: candidateId }),
        });
        regen.clearCandidates();
      } catch (err) {
        console.warn("[Play] regenerate/select 실패:", err);
      }
    },
    [settings, storyId, regen]
  );

  // ---- 턴 전송 ----

  const sendTurn = useCallback(
    (text: string) => {
      if (!text.trim() || isInputDisabled) return;
      // 거부 감지 재시도를 위해 최근 입력 보존 (S-15)
      lastInputRef.current = text;

      // Regen 후보가 있으면 활성 후보 자동 선택 (UI_SPEC §6.8 휘발성 정책)
      if (regen.regenState.candidates.length > 0 && regen.activeCandidate) {
        const lastLlmTurn = [...turns].reverse().find((t) => t.role !== "user");
        if (lastLlmTurn) {
          void selectRegenCandidate(lastLlmTurn.turnId, regen.activeCandidate.candidateId);
        }
      }

      const userTurnId = Date.now();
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
    [isInputDisabled, regen, settings, storyId, startStream, selectRegenCandidate, turns]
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

  // ---- 턴 인라인 편집 ----

  const startEdit = useCallback((turn: TurnEntry) => {
    setEditingTurnId(turn.turnId);
    setEditingText(turn.text);
  }, []);

  const cancelEdit = useCallback(() => {
    setEditingTurnId(null);
    setEditingText("");
  }, []);

  const submitEdit = useCallback(
    async (turnId: number) => {
      const turn = turns.find((t) => t.turnId === turnId);
      if (!turn) return;

      // 수정할 필드: user 턴 → user_input, LLM 턴 → assistant_response
      const patch =
        turn.role === "user"
          ? { user_input: editingText }
          : { assistant_response: editingText };

      try {
        const res = await fetch("/turn/edit", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-User-Id": settings.userId,
            "X-Session-Id": settings.sessionId,
            "X-Story-Id": storyId,
          },
          body: JSON.stringify({ turn_id: turnId, patch }),
        });

        if (res.ok) {
          // 로컬 상태 즉시 반영
          setTurns((prev) =>
            prev.map((t) => (t.turnId === turnId ? { ...t, text: editingText } : t))
          );
          showToast("수정됐습니다.");
          // 후속 턴 유지 안내 (UI_SPEC §6.7 "분기" 유도)
          showToast("후속 턴까지 바꾸려면 분기 기능을 사용하세요.", 4000);
        } else {
          const errData = await res.json().catch(() => ({ detail: res.statusText }));
          showToast(`수정 실패: ${String(errData?.detail ?? res.statusText)}`, 5000);
        }
      } catch (err) {
        console.warn("[Play] turn/edit 실패:", err);
        showToast("수정 요청 실패. 다시 시도해주세요.", 4000);
      } finally {
        cancelEdit();
      }
    },
    [turns, editingText, settings, storyId, showToast, cancelEdit]
  );

  // ---- 턴 삭제 ----

  const openDeleteDialog = useCallback(
    (turnId: number) => {
      const minTurnId = Math.min(...turns.map((t) => t.turnId));
      setDeleteDialog({
        open: true,
        turnId,
        isFirstTurn: turnId === minTurnId,
      });
    },
    [turns]
  );

  const handleDeleteConfirm = useCallback(
    async (mode: "single" | "cascade") => {
      const { turnId } = deleteDialog;
      setDeleteDialog((prev) => ({ ...prev, open: false }));

      try {
        const res = await fetch("/turn/delete", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-User-Id": settings.userId,
            "X-Session-Id": settings.sessionId,
            "X-Story-Id": storyId,
          },
          body: JSON.stringify({ turn_id: turnId, mode }),
        });

        if (res.ok) {
          if (mode === "single") {
            setTurns((prev) => prev.filter((t) => t.turnId !== turnId));
          } else {
            // cascade: 해당 턴부터 끝까지 제거
            setTurns((prev) => prev.filter((t) => t.turnId < turnId));
          }
          setSessionMeta((prev) => ({ ...prev, turnCount: Math.max(0, prev.turnCount - 1) }));
          showToast("삭제됐습니다.");
          regen.clearCandidates();
        } else {
          const errData = await res.json().catch(() => ({ detail: res.statusText }));
          showToast(`삭제 실패: ${String(errData?.detail ?? res.statusText)}`, 5000);
        }
      } catch (err) {
        console.warn("[Play] turn/delete 실패:", err);
        showToast("삭제 요청 실패. 다시 시도해주세요.", 4000);
      }
    },
    [deleteDialog, settings, storyId, showToast, regen]
  );

  // ---- 분기 ----

  const openBranchDialog = useCallback((turnId: number) => {
    setBranchDialog({ open: true, fromTurnId: turnId });
  }, []);

  const handleBranchConfirm = useCallback(
    (newSessionTitle: string) => {
      setBranchDialog((prev) => ({ ...prev, open: false }));

      startStream(
        "/scene/branch",
        {
          from_turn_id: branchDialog.fromTurnId,
          ...(newSessionTitle ? { new_session_title: newSessionTitle } : {}),
        },
        {
          "X-User-Id": settings.userId,
          "X-Session-Id": settings.sessionId,
          "X-Story-Id": storyId,
        }
      );
    },
    [branchDialog.fromTurnId, settings, storyId, startStream]
  );

  // ---- textarea auto-grow ----

  const handleTextareaChange = (e: ChangeEvent<HTMLTextAreaElement>) => {
    setInputText(e.target.value);
    const el = e.target;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter") {
      // Ctrl+Enter 또는 Shift+Enter → 줄바꿈 삽입 (기본 동작 허용)
      if (e.ctrlKey || e.metaKey || e.shiftKey) {
        // Ctrl+Enter: 브라우저 기본 동작(줄바꿈)이 작동하지 않는 경우를 위해 명시적 삽입
        if (e.ctrlKey || e.metaKey) {
          e.preventDefault();
          const el = e.currentTarget;
          const start = el.selectionStart;
          const end = el.selectionEnd;
          const newValue =
            inputText.substring(0, start) + "\n" + inputText.substring(end);
          setInputText(newValue);
          // 커서 위치를 줄바꿈 다음으로 이동 (React state 반영 후 처리)
          requestAnimationFrame(() => {
            el.selectionStart = start + 1;
            el.selectionEnd = start + 1;
            el.style.height = "auto";
            el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
          });
        }
        // Shift+Enter: 브라우저 기본 동작(줄바꿈) 그대로 허용
        return;
      }
      // Enter 단독 → 전송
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
          <div className="flex items-center gap-3">
            <button
              onClick={() => void navigate({ to: "/" })}
              aria-label="뒤로 가기"
              className="h-9 w-9 rounded-full hover:bg-black/5 flex items-center justify-center
                         transition-colors shrink-0"
            >
              <ArrowLeft className="h-5 w-5 text-[#3e3e3e]" />
            </button>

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

          <div className="flex items-center gap-2">
            {/* 외부 서비스 경고 chip (SPEC §3.1 / §4.4) — 설정값 chip과 황색으로 구분 */}
            <ServiceWarningChips warnings={serviceWarnings} />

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
                  {/* LLM 전환 */}
                  <button
                    className="w-full text-left px-4 py-2 text-[13px] hover:bg-black/5 transition-colors text-[#3e3e3e]"
                    onClick={() => { setHeadMenuOpen(false); setLlmSwitcherOpen(true); }}
                  >
                    LLM 전환
                  </button>
                  {/* 메모리 편집 */}
                  <button
                    className="w-full text-left px-4 py-2 text-[13px] hover:bg-black/5 transition-colors text-[#3e3e3e]"
                    onClick={() => { setHeadMenuOpen(false); showToast("메모리 편집 — 추후 구현 예정"); }}
                  >
                    메모리 편집
                  </button>
                  {/* 설정 */}
                  <button
                    className="w-full text-left px-4 py-2 text-[13px] hover:bg-black/5 transition-colors text-[#3e3e3e]"
                    onClick={() => { setHeadMenuOpen(false); setSettingsPanelOpen(true); }}
                  >
                    설정
                  </button>
                  {/* 디버그 콘솔 (debug.enabled 시만) */}
                  {settings.debug.enabled && (
                    <button
                      className="w-full text-left px-4 py-2 text-[13px] hover:bg-black/5 transition-colors text-[#3e3e3e]"
                      onClick={() => { setHeadMenuOpen(false); setDebugConsoleOpen(true); }}
                    >
                      디버그 콘솔
                    </button>
                  )}
                  {/* 에피소드 목록 */}
                  <button
                    className="w-full text-left px-4 py-2 text-[13px] hover:bg-black/5 transition-colors text-[#3e3e3e]"
                    onClick={() => { setHeadMenuOpen(false); showToast("에피소드 목록 — 추후 구현 예정"); }}
                  >
                    에피소드 목록
                  </button>
                  {/* 이 세션 삭제 */}
                  <button
                    className="w-full text-left px-4 py-2 text-[13px] hover:bg-black/5 transition-colors text-red-500"
                    onClick={() => { setHeadMenuOpen(false); setSessionDeleteDialogOpen(true); }}
                  >
                    이 세션 삭제
                  </button>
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
          const isLastTurn = idx === turns.length - 1;
          const isEditing = editingTurnId === turn.turnId;

          return (
            <div key={`${turn.turnId}-${idx}`} className="group relative">
              {/* TurnMenu (hover 시 노출) — 편집 중이 아닐 때만 표시 */}
              {!isEditing && (
                <div className="absolute right-0 top-0 z-10">
                  <TurnMenu
                    turnId={turn.turnId}
                    role={turn.role}
                    isLastLlmTurn={isLastLlm}
                    isLastTurn={isLastTurn}
                    onRegenerate={isLastLlm ? startRegen : undefined}
                    onEdit={() => startEdit(turn)}
                    onDelete={() => openDeleteDialog(turn.turnId)}
                    onBranch={() => openBranchDialog(turn.turnId)}
                  />
                </div>
              )}

              {/* 인라인 편집 모드 */}
              {isEditing ? (
                <InlineEditBlock
                  turn={turn}
                  value={editingText}
                  onChange={setEditingText}
                  onSave={() => void submitEdit(turn.turnId)}
                  onCancel={cancelEdit}
                />
              ) : isLastLlm && regen.regenState.candidates.length > 0 ? (
                /* RegenCompareBar — 마지막 LLM 턴에 후보 있으면 교체 표시 */
                <RegenCompareBar
                  candidates={regen.regenState.candidates}
                  activeIndex={regen.regenState.activeIndex}
                  isGenerating={regen.regenState.isGenerating}
                  onChangeIndex={regen.setActiveIndex}
                  onSelect={(candidateId) => void selectRegenCandidate(turn.turnId, candidateId)}
                  onClose={() => {
                    const active = regen.activeCandidate;
                    if (active) void selectRegenCandidate(turn.turnId, active.candidateId);
                    else regen.clearCandidates();
                  }}
                />
              ) : (
                <TurnBlock
                  turn={turn}
                  isLastLlm={isLastLlm}
                  audioPlaying={audioQueue.currentTurnId === turn.turnId && audioQueue.playing}
                  audioDuration={audioQueue.currentFragmentDuration ?? undefined}
                  onReplay={() =>
                    audioQueue.replayTurn(turn.turnId, {
                      storyId,
                      userId: settings.userId,
                      sessionId: settings.sessionId,
                    })
                  }
                  onStop={() => audioQueue.stop()}
                />
              )}
            </div>
          );
        })}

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
          <SuggestionsBar
            suggestions={currentSuggestions}
            autoSend={settings.suggestions.clickAutoSend}
            enabled={settings.suggestions.enabled}
            onSelect={handleSuggestionSelect}
          />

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

          <p className="text-center text-[11px] text-[#636363] mt-3">
            AI가 상황과 대사를 이어 씁니다 · Shift+Enter 줄바꿈
          </p>
        </div>
      </div>

      {/* Toast는 Sonner <Toaster /> (__root.tsx 글로벌 마운트) 사용 */}

      {/* ===== 다이얼로그들 ===== */}

      {/* 턴 삭제 다이얼로그 */}
      <TurnDeleteDialog
        open={deleteDialog.open}
        onClose={() => setDeleteDialog((prev) => ({ ...prev, open: false }))}
        turnId={deleteDialog.turnId}
        isFirstTurn={deleteDialog.isFirstTurn}
        onConfirm={(mode) => void handleDeleteConfirm(mode)}
      />

      {/* 분기 다이얼로그 */}
      <BranchDialog
        open={branchDialog.open}
        onClose={() => setBranchDialog((prev) => ({ ...prev, open: false }))}
        fromTurnId={branchDialog.fromTurnId}
        onConfirm={handleBranchConfirm}
      />

      {/* branch_failed 다이얼로그 */}
      <BranchFailedDialog
        open={branchFailedDialog.open}
        onClose={() => setBranchFailedDialog((prev) => ({ ...prev, open: false }))}
        errorMessage={branchFailedDialog.errorMessage}
        rolledBack={branchFailedDialog.rolledBack}
      />

      {/* fatal error 다이얼로그 */}
      <SimpleConfirmDialog
        open={fatalErrorDialog.open}
        onClose={() => setFatalErrorDialog((prev) => ({ ...prev, open: false }))}
        title="심각한 오류가 발생했습니다"
        description={fatalErrorDialog.message}
        confirmLabel="닫기"
        onConfirm={() => setFatalErrorDialog((prev) => ({ ...prev, open: false }))}
      />

      {/* 이 세션 삭제 다이얼로그 (UI_SPEC §5.3.3 ⋯ 메뉴 6번, D-2) */}
      <SimpleConfirmDialog
        open={sessionDeleteDialogOpen}
        onClose={() => setSessionDeleteDialogOpen(false)}
        title="이 세션을 삭제하시겠어요?"
        description={"삭제하면 모든 대화 기록과 메모리가 영구적으로 사라집니다.\n되돌릴 수 없습니다."}
        confirmLabel="삭제"
        destructive
        onConfirm={() => {
          setSessionDeleteDialogOpen(false);
          void fetch(`/sessions/${settings.sessionId}`, {
            method: "DELETE",
            headers: {
              "X-User-Id": settings.userId,
              "X-Story-Id": storyId,
            },
          })
            .then((res) => {
              if (!res.ok) {
                showToast("세션 삭제에 실패했습니다. 다시 시도해주세요.", 4000);
                return;
              }
              showToast("세션이 삭제됐습니다.", 2000);
              // localStorage.vnrps.active_session 정리 → 죽은 세션 ID polling 차단
              clearSession();
              setTimeout(() => void navigate({ to: "/" }), 1500);
            })
            .catch(() => {
              showToast("세션 삭제에 실패했습니다. 다시 시도해주세요.", 4000);
            });
        }}
      />

      {/* ===== SettingsPanel (UI_SPEC §6.10) ===== */}
      <SettingsPanel
        isOpen={settingsPanelOpen}
        onClose={() => setSettingsPanelOpen(false)}
        onOpenDebugConsole={() => {
          setSettingsPanelOpen(false);
          setDebugConsoleOpen(true);
        }}
      />

      {/* ===== LLMSwitcher — 헤드 메뉴 진입 (UI_SPEC §6.12) ===== */}
      <LLMSwitcher
        isOpen={llmSwitcherOpen}
        onClose={() => setLlmSwitcherOpen(false)}
        currentProvider={settings.activeProvider}
        currentClaudeModel={settings.claudeModel}
        onSwitched={(newProvider: ActiveProvider, newModel?: ClaudeModelId) => {
          const delta: Parameters<typeof updateSettings>[0] = { activeProvider: newProvider };
          if (newModel !== undefined) delta.claudeModel = newModel;
          updateSettings(delta);
          // 표시 레이블 생성
          const modelLabels: Record<string, string> = {
            "claude-opus-4-7": "Claude Opus 4.7",
            "claude-sonnet-4-5": "Claude Sonnet 4.5",
            "claude-sonnet-4-6": "Claude Sonnet 4.6",
          };
          const label =
            newProvider === "claude"
              ? (newModel ? (modelLabels[newModel] ?? newModel) : "Claude")
              : "Gemini 3.1 Pro";
          showToast(`LLM이 ${label}로 전환됐습니다.`, 3000);
        }}
        sessionId={settings.sessionId}
        storyId={storyId}
        userId={settings.userId}
      />

      {/* ===== 거부 감지 케이스 다이얼로그 (S-15) ===== */}
      <RefusalDialog
        isOpen={refusalDialogOpen}
        retryCount={refusalRetryCount}
        onRetry={() => {
          setRefusalDialogOpen(false);
          // 동일 입력으로 Claude 재호출 (lastInputRef에 보존된 입력)
          const retryInput = lastInputRef.current;
          if (retryInput) sendTurn(retryInput);
          else showToast("재시도할 입력이 없습니다. 직접 입력해주세요.", 3000);
        }}
        onSwitchToGemini={() => {
          setRefusalDialogOpen(false);
          // POST /llm/switch → scope: "scene" (S-15 흐름)
          void fetch("/llm/switch", {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "X-User-Id": settings.userId,
              "X-Session-Id": settings.sessionId,
              "X-Story-Id": storyId,
            },
            body: JSON.stringify({ target_provider: "gemini", scope: "scene" }),
          }).then(async (res) => {
            if (res.ok) {
              updateSettings({ activeProvider: "gemini" });
              showToast("Gemini 3.1 Pro로 전환됐습니다. 재시도합니다…", 3000);
              // Gemini로 자동 재호출
              const retryInput = lastInputRef.current;
              if (retryInput) sendTurn(retryInput);
            }
          }).catch(() => {
            showToast("LLM 전환 실패. 다시 시도해주세요.", 3000);
          });
        }}
        onSkip={() => {
          // 응답 건너뛰기: 이 턴 폐기, 다음 입력 대기
          setRefusalDialogOpen(false);
          setIsInputDisabled(false);
          showToast("응답이 건너뛰어졌습니다. 다음 입력을 해주세요.", 3000);
        }}
      />

      {/* ===== DebugConsole (UI_SPEC §6.11, S-16) ===== */}
      {settings.debug.enabled && (
        <DebugConsole
          isOpen={debugConsoleOpen}
          onClose={() => setDebugConsoleOpen(false)}
          tokenUsageLog={debugData.debugState.tokenUsageLog}
          sseEvents={debugData.debugState.sseEvents}
          prompts={debugData.debugState.prompts}
          responses={debugData.debugState.responses}
          errors={debugData.debugState.errors}
          memoryUpdatedEvents={debugData.debugState.memoryUpdatedEvents}
        />
      )}
    </div>
  );
}

// ---- 인라인 편집 블록 ----

interface InlineEditBlockProps {
  turn: TurnEntry;
  value: string;
  onChange: (v: string) => void;
  onSave: () => void;
  onCancel: () => void;
}

function InlineEditBlock({ turn, value, onChange, onSave, onCancel }: InlineEditBlockProps) {
  const label = turn.role === "user" ? "사용자 입력 수정" : "응답 수정";
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    textareaRef.current?.focus();
    // 커서를 끝으로 이동
    const el = textareaRef.current;
    if (el) {
      el.setSelectionRange(el.value.length, el.value.length);
      el.style.height = "auto";
      el.style.height = `${el.scrollHeight}px`;
    }
  }, []);

  return (
    <div className="frost-card rounded-[22px] p-4 space-y-3">
      <p className="text-[12px] text-[#636363] font-medium">{label}</p>
      <textarea
        ref={textareaRef}
        value={value}
        onChange={(e) => {
          onChange(e.target.value);
          e.target.style.height = "auto";
          e.target.style.height = `${e.target.scrollHeight}px`;
        }}
        onKeyDown={(e) => {
          if (e.key === "Escape") onCancel();
          // Ctrl+Enter 저장
          if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
            e.preventDefault();
            onSave();
          }
        }}
        rows={3}
        className="w-full resize-none rounded-[14px] border border-black/10 bg-white/80
                   px-4 py-3 text-[15px] leading-relaxed outline-none
                   focus:border-[#007aff] transition-colors"
        style={{ fontFamily: "var(--font-sans)" }}
      />
      <div className="flex justify-end gap-2">
        <button
          onClick={onCancel}
          className="px-4 py-2 rounded-full text-[13px] font-medium text-[#636363]
                     hover:bg-black/5 transition-colors border border-black/10"
        >
          취소
        </button>
        <button
          onClick={onSave}
          className="pill-primary flex items-center gap-1.5"
        >
          <Check className="h-3.5 w-3.5" />
          저장
        </button>
      </div>
      <p className="text-[11px] text-[#636363]">Ctrl+Enter 저장 · ESC 취소</p>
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
  onStop?: () => void;
}

function TurnBlock({ turn, audioPlaying, audioDuration, onReplay, onStop }: TurnBlockProps) {
  if (turn.role === "user") {
    return (
      <div className="flex justify-end">
        <div
          className="bubble-card max-w-[78%] px-5 py-3"
          style={{ borderRadius: 22, background: "rgba(0,122,255,0.08)" }}
        >
          <p className="text-[15px] leading-relaxed text-[#000000] whitespace-pre-wrap">{formatNarration(turn.text)}</p>
        </div>
      </div>
    );
  }

  if (turn.role === "narration") {
    return (
      <div className="space-y-3">
        {turn.images.length > 0 && (
          <SceneRenderer
            images={turn.images.map((img) => ({
              url: img.url,
              placeholderIndex: img.placeholderIndex,
              arrivedAfterComplete: img.arrivedAfterComplete,
            }))}
          />
        )}
        <p className="text-[15px] leading-[1.8] text-[#3e3e3e] italic px-2 whitespace-pre-line">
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
      <div
        className="h-10 w-10 rounded-full bg-[#000000] text-white grid place-items-center
                   shrink-0 text-sm"
        style={{ fontFamily: "var(--font-display)" }}
      >
        L
      </div>

      <div className="frost-card max-w-[82%] px-5 py-4" style={{ borderRadius: 22 }}>
        {turn.images.length > 0 && (
          <div className="mb-3 -mx-2 -mt-1">
            <SceneRenderer
              images={turn.images.map((img) => ({
                url: img.url,
                placeholderIndex: img.placeholderIndex,
                arrivedAfterComplete: img.arrivedAfterComplete,
              }))}
            />
          </div>
        )}
        <div className="flex items-center justify-between gap-3 mb-1.5">
          <span className="font-medium text-sm text-[#000000]">라나</span>
          <button
            onClick={audioPlaying ? () => onStop?.() : onReplay}
            aria-label={audioPlaying ? "재생 중지" : "듣기"}
            className="flex items-center gap-1 text-[11px] text-[#636363] hover:text-[#007aff]
                       transition-colors"
          >
            {audioPlaying ? (
              <Square className="h-3 w-3" />
            ) : (
              <Volume2 className="h-3 w-3" />
            )}
            {audioPlaying ? "중지" : "듣기"}
          </button>
        </div>

        <p className="text-[15px] leading-relaxed text-[#000000] whitespace-pre-line">
          <TextStreamer
            text={turn.text}
            speaking={audioPlaying}
            audioDuration={audioDuration}
            immediate={!turn.isStreaming}
          />
        </p>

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

