/**
 * useSceneStream.ts
 * EventSource 기반 SSE 수신 훅 (API_SPEC §6 이벤트 18종)
 *
 * 지원 이벤트 18종 (API_SPEC §6.2 기준):
 *   정상 턴 (9종):
 *     1. turn_started   2. text_chunk      3. audio_fragment  4. scene_image
 *     5. refusal_detected  6. suggestions  7. memory_updated  8. token_usage
 *     9. turn_complete
 *   Regenerate (2종):
 *     10. regen_started  11. regen_completed
 *     (+ text_chunk / audio_fragment / scene_image / suggestions 재사용 — candidate_id 필드로 구분)
 *   Branch (3종):
 *     12. branch_started  13. branch_progress  14. branch_completed
 *   보조 (4종):
 *     15. turn_paused  16. branch_failed  17. error  18. debug_capture (v0.2.18 신규)
 */

import { useRef, useCallback, useState, useEffect } from "react";

// ---- 페이로드 타입 (API_SPEC §6.3) ----

export interface TurnStartedPayload {
  turn_id: number;
  input_received_at: string;
  active_provider: "claude" | "gemini";
}

export interface TextChunkPayload {
  text: string;
  index: number;
  is_first_visible: boolean;
  candidate_id: number | null;
}

export interface AudioFragmentPayload {
  audio_b64: string;
  index: number;
  sentence: string;
  format: string;
  sample_rate: number;
  duration_ms: number;
  candidate_id: number | null;
}

export interface SceneImagePayload {
  image_b64: string;
  image_url: string;
  prompt: string;
  format: string;
  width: number;
  height: number;
  placeholder_index: number;
  arrived_after_turn_complete: boolean;
  candidate_id: number | null;
}

export interface RefusalDetectedPayload {
  retry_count: number;
  detected_pattern: string;
  raw_excerpt: string;
  user_action_required: boolean;
  candidate_id: number | null;
}

export interface SuggestionsPayload {
  items: [string, string, string];
  tones: [string, string, string];
  candidate_id: number | null;
}

// gauge_state 페이로드 (API_SPEC §6.3.7, v0.2.15)
export interface GaugeStatePayload {
  affection: number;
  submission: number;
  stage: number;
  delta?: {
    affection?: number;
    submission?: number;
  };
}

export interface MemoryUpdatedPayload {
  tier: "working" | "short_term" | "long_term" | "relations" | "goals";
  entry_id: string;
  action: "added" | "updated" | "promoted" | "deleted";
  title: string;
  /** v0.2.15: gauge_changed trigger 추가 (API_SPEC §6.3.7) */
  trigger:
    | "turn_window_threshold"
    | "time_advance_day"
    | "slot_overflow"
    | "user_edit"
    | "turn_edit"
    | "turn_delete"
    | "gauge_changed";
  /** trigger="gauge_changed" 시에만 동봉 (API_SPEC §6.3.7) */
  gauge_state?: GaugeStatePayload;
}

export interface TokenUsagePayload {
  input_tokens: number;
  output_tokens: number;
  model: string;
  cost_usd: number;
  breakdown: {
    system_prompt: number;
    memory_context: number;
    user_input: number;
    response: number;
  };
  // v0.2.12 (11단계-B): Claude 프롬프트 캐싱 적중 통계. Gemini 호출 시 항상 0.
  cache_read_tokens?: number;
  cache_creation_tokens?: number;
}

export interface TurnCompletePayload {
  turn_id: number;
  duration_ms: number;
  completed_at: string;
  events_emitted: {
    text_chunk: number;
    audio_fragment: number;
    scene_image: number;
    suggestions: number;
    memory_updated: number;
  };
}

export interface TurnPausedPayload {
  turn_id: number;
  reason: string;
  options: string[];
  paused_at: string;
}

export interface ErrorPayload {
  stage: string;
  code: string;
  message: string;
  fatal: boolean;
  fallback_applied?: string;
}

// Regen 이벤트
export interface RegenStartedPayload {
  turn_id: number;
  candidate_id: number;
  started_at: string;
  active_provider: "claude" | "gemini";
}

export interface RegenCompletedPayload {
  turn_id: number;
  candidate_id: number;
  completed_at: string;
  duration_ms: number;
  total_candidates: number;
  events_emitted: Record<string, number>;
}

// Branch 이벤트
export interface BranchStartedPayload {
  new_session_id: string;
  from_turn_id: number;
  parent_session_id: string;
  started_at: string;
}

export interface BranchProgressPayload {
  stage: "copy_db" | "copy_chroma_db" | "copy_scene_cache" | "register_session";
  progress: number;
  message: string;
}

export interface BranchCompletedPayload {
  new_session_id: string;
  parent_session_id: string;
  branched_from_turn_id: number;
  completed_at: string;
  session_meta: {
    title: string;
    thumbnail_path: string | null;
    turn_count: number;
    current_turn_id: number;
    day: number;
    time_of_day: string;
  };
}

export interface BranchFailedPayload {
  new_session_id: string;
  failed_stage: string;
  code: string;
  message: string;
  rolled_back: boolean;
  failed_at: string;
}

// debug_capture 페이로드 (API_SPEC §6.3.18, v0.2.18 신규)
// turn_complete 직전, debug.enabled=true 시만 1회 발화. Regenerate 경로 미발화.
export interface DebugCapturePayload {
  turn_id: number;
  prompt_sections: Array<{ label: string; content: string; order: number }>;
  raw_response: string;
  parsed_meta_tags: Array<{ tag: string; content: string }>;
  final_text: string;
}

// ---- 이벤트 핸들러 인터페이스 ----

export interface SceneStreamHandlers {
  onTurnStarted?: (payload: TurnStartedPayload) => void;
  onTextChunk?: (payload: TextChunkPayload) => void;
  onAudioFragment?: (payload: AudioFragmentPayload) => void;
  onSceneImage?: (payload: SceneImagePayload) => void;
  onRefusalDetected?: (payload: RefusalDetectedPayload) => void;
  onSuggestions?: (payload: SuggestionsPayload) => void;
  onMemoryUpdated?: (payload: MemoryUpdatedPayload) => void;
  onTokenUsage?: (payload: TokenUsagePayload) => void;
  onTurnComplete?: (payload: TurnCompletePayload) => void;
  onTurnPaused?: (payload: TurnPausedPayload) => void;
  onError?: (payload: ErrorPayload) => void;
  // Regen
  onRegenStarted?: (payload: RegenStartedPayload) => void;
  onRegenCompleted?: (payload: RegenCompletedPayload) => void;
  // Branch
  onBranchStarted?: (payload: BranchStartedPayload) => void;
  onBranchProgress?: (payload: BranchProgressPayload) => void;
  onBranchCompleted?: (payload: BranchCompletedPayload) => void;
  onBranchFailed?: (payload: BranchFailedPayload) => void;
  // 디버그 (v0.2.18 신규)
  onDebugCapture?: (payload: DebugCapturePayload) => void;
}

export type StreamStatus = "idle" | "connecting" | "streaming" | "completed" | "error" | "paused";

export interface SceneStreamReturn {
  status: StreamStatus;
  lastError: string | null;
  /** SSE 스트림 시작: POST /scene/turn 또는 /scene/turn/regenerate 응답 연결 */
  startStream: (url: string, body: Record<string, unknown>, headers?: Record<string, string>) => void;
  /** 스트림 강제 종료 */
  stopStream: () => void;
}

// ---- 훅 본체 ----

export function useSceneStream(handlers: SceneStreamHandlers): SceneStreamReturn {
  const [status, setStatus] = useState<StreamStatus>("idle");
  const [lastError, setLastError] = useState<string | null>(null);

  // EventSource는 GET 전용이므로 fetch + ReadableStream 패턴 사용
  // (POST /scene/turn은 EventSource로 직접 연결 불가)
  const abortControllerRef = useRef<AbortController | null>(null);

  // handlers를 ref로 안정화 (안건 1 fix):
  // handlers 객체는 play.$id.tsx 매 render마다 새 참조로 생성됨.
  // gauge_changed SSE → setCharacters → re-render → handlers 새 참조 →
  // startStream 재생성 cascade가 오디오 fragment dequeue 타이밍에 영향을 줌.
  // ref를 통해 항상 최신 handlers를 참조하되, startStream 의존성에서 handlers를 제거.
  const handlersRef = useRef<SceneStreamHandlers>(handlers);
  useEffect(() => {
    handlersRef.current = handlers;
  });

  const stopStream = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    setStatus("idle");
  }, []);

  const startStream = useCallback(
    (url: string, body: Record<string, unknown>, headers: Record<string, string> = {}) => {
      // 이전 스트림 정리
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }

      const controller = new AbortController();
      abortControllerRef.current = controller;
      setStatus("connecting");
      setLastError(null);

      // SSE 스트림 fetch (POST)
      void (async () => {
        try {
          const response = await fetch(url, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              Accept: "text/event-stream",
              "X-User-Id": "local",
              "X-Session-Id": "default",
              "X-Story-Id": "lana_default",
              ...headers,
            },
            body: JSON.stringify(body),
            signal: controller.signal,
          });

          if (!response.ok) {
            throw new Error(`HTTP ${response.status}: ${response.statusText}`);
          }

          if (!response.body) {
            throw new Error("응답 body가 없습니다.");
          }

          setStatus("streaming");

          // SSE 파싱
          const reader = response.body.getReader();
          const decoder = new TextDecoder();
          let buffer = "";

          while (true) {
            const { done, value } = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, { stream: true });

            // SSE 이벤트 경계: 빈 줄(\n\n)
            const events = buffer.split("\n\n");
            buffer = events.pop() ?? "";

            for (const rawEvent of events) {
              if (!rawEvent.trim()) continue;
              // handlersRef.current 사용: SSE 파싱 루프가 항상 최신 handlers를 참조.
              // startStream 의존성에 handlers를 포함하지 않으므로 re-render 시 재생성 없음.
              parseAndDispatch(rawEvent, handlersRef.current, (nextStatus) => setStatus(nextStatus));
            }
          }

          // 스트림 완료
          if (!controller.signal.aborted) {
            setStatus("completed");
          }
        } catch (err) {
          if (controller.signal.aborted) return;

          const message = err instanceof Error ? err.message : "알 수 없는 오류";
          setLastError(message);
          setStatus("error");
          console.error("[useSceneStream] 오류:", message);
        }
      })();
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    []  // handlers는 handlersRef.current로 접근 — 의존성 불필요
  );

  return { status, lastError, startStream, stopStream };
}

// ---- SSE 이벤트 파싱 + 디스패치 ----

function parseAndDispatch(
  raw: string,
  handlers: SceneStreamHandlers,
  setStatus: (s: StreamStatus) => void
) {
  const lines = raw.split("\n");
  let eventType = "";
  let dataStr = "";

  for (const line of lines) {
    if (line.startsWith("event: ")) {
      eventType = line.slice(7).trim();
    } else if (line.startsWith("data: ")) {
      dataStr = line.slice(6).trim();
    }
  }

  if (!eventType || !dataStr) return;

  let payload: unknown;
  try {
    payload = JSON.parse(dataStr);
  } catch {
    console.warn("[useSceneStream] JSON 파싱 실패:", dataStr);
    return;
  }

  // 이벤트 디스패치 (API_SPEC §6.2 17종)
  switch (eventType) {
    case "turn_started":
      handlers.onTurnStarted?.(payload as TurnStartedPayload);
      break;
    case "text_chunk":
      handlers.onTextChunk?.(payload as TextChunkPayload);
      break;
    case "audio_fragment":
      handlers.onAudioFragment?.(payload as AudioFragmentPayload);
      break;
    case "scene_image":
      handlers.onSceneImage?.(payload as SceneImagePayload);
      break;
    case "refusal_detected":
      handlers.onRefusalDetected?.(payload as RefusalDetectedPayload);
      break;
    case "suggestions":
      handlers.onSuggestions?.(payload as SuggestionsPayload);
      break;
    case "memory_updated":
      handlers.onMemoryUpdated?.(payload as MemoryUpdatedPayload);
      break;
    case "token_usage":
      handlers.onTokenUsage?.(payload as TokenUsagePayload);
      break;
    case "turn_complete":
      handlers.onTurnComplete?.(payload as TurnCompletePayload);
      setStatus("completed");
      break;
    case "turn_paused":
      handlers.onTurnPaused?.(payload as TurnPausedPayload);
      setStatus("paused");
      break;
    case "error":
      handlers.onError?.(payload as ErrorPayload);
      break;
    // Regen 이벤트
    case "regen_started":
      handlers.onRegenStarted?.(payload as RegenStartedPayload);
      break;
    case "regen_completed":
      handlers.onRegenCompleted?.(payload as RegenCompletedPayload);
      setStatus("completed");
      break;
    // Branch 이벤트
    case "branch_started":
      handlers.onBranchStarted?.(payload as BranchStartedPayload);
      break;
    case "branch_progress":
      handlers.onBranchProgress?.(payload as BranchProgressPayload);
      break;
    case "branch_completed":
      handlers.onBranchCompleted?.(payload as BranchCompletedPayload);
      setStatus("completed");
      break;
    case "branch_failed":
      handlers.onBranchFailed?.(payload as BranchFailedPayload);
      setStatus("error");
      break;
    // 디버그 이벤트 (v0.2.18 신규) — turn_complete 직전 도착
    case "debug_capture":
      handlers.onDebugCapture?.(payload as DebugCapturePayload);
      break;
    default:
      console.debug("[useSceneStream] 알 수 없는 이벤트:", eventType);
  }
}
