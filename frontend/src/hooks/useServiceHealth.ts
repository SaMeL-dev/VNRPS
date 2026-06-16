/**
 * useServiceHealth.ts
 * API_SPEC §5.12 GET /health 폴링 + SSE error 이벤트 기반 외부 서비스 상태 추적
 *
 * SPEC §3.1 에러 케이스:
 *   "외부 서비스 미기동 시 → 진입 허용하되 SiteHeader에 경고 chip 표시"
 * SPEC §4.4 에러 케이스:
 *   "TTS 실패 / ComfyUI 큐 적체 → Toast + 경고 chip"
 *
 * 설계 원칙:
 *   - 신규 SSE 이벤트·엔드포인트 추가 X (Forbidden 9 / 설계 제1원칙 §6)
 *   - GET /health는 API_SPEC §5.12 정의 엔드포인트 (기존)
 *   - SSE error 이벤트는 API_SPEC §6.3.11 정의 (기존)
 *   - 부모 컴포넌트가 SSE error 페이로드를 notifySseError()로 주입
 */

import { useState, useEffect, useCallback, useRef } from "react";
import type { ErrorPayload } from "./useSceneStream";

// API_SPEC §5.12 서비스 상태값
type ServiceStatus = "ok" | "degraded" | "down" | "not_configured";

interface ServiceHealthEntry {
  status: ServiceStatus;
  latency_ms?: number;
  endpoint?: string;
}

interface HealthResponse {
  backend: string;
  services: {
    claude_api?: ServiceHealthEntry;
    gemini_api?: ServiceHealthEntry;
    tts?: ServiceHealthEntry;
    comfyui?: ServiceHealthEntry;
    ollama?: ServiceHealthEntry;
    chromadb?: ServiceHealthEntry;
  };
  checked_at: string;
}

// 경고 chip 하나를 나타내는 타입
export interface ServiceWarning {
  /** 고유 키 (서비스 식별자) */
  key: string;
  /** 표시 레이블 */
  label: string;
  /** 원인: "health_down" | "sse_error" */
  source: "health_down" | "sse_error";
}

export interface UseServiceHealthReturn {
  /** 활성 경고 목록 */
  warnings: ServiceWarning[];
  /** SSE error 이벤트 주입 — play.$id.tsx의 handleError에서 호출 */
  notifySseError: (payload: ErrorPayload) => void;
  /** 수동 재확인 트리거 */
  refresh: () => void;
}

// stage → 경고 레이블 매핑 (API_SPEC §6.3.11 stage enum)
const STAGE_LABEL: Record<string, string> = {
  tts_call: "TTS 연결 안 됨",
  image_call: "이미지 생성 안 됨",
  llm_call: "LLM 호출 실패",
  memory: "메모리 오류",
  internal: "내부 오류",
  validation: "입력 오류",
  branch: "분기 오류",
};

// fallback_applied 값 중 서비스 다운을 의미하는 것만 경고로 등록
const FATAL_FALLBACKS = new Set(["text_only", "no_image"]);

// 헬스체크 폴링 주기 (ms)
const POLL_INTERVAL_MS = 30_000;

export function useServiceHealth(): UseServiceHealthReturn {
  const [warnings, setWarnings] = useState<ServiceWarning[]>([]);
  const pollTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  // health 폴링 한 번 실행
  const fetchHealth = useCallback(async () => {
    try {
      const res = await fetch("/health");
      if (!res.ok) {
        // 백엔드 자체 다운 — 기존 경고 유지 (연결 실패는 별도 처리 안 함)
        return;
      }
      const data: HealthResponse = await res.json();

      // 서비스별 경고 계산
      const healthWarnings: ServiceWarning[] = [];

      const checkService = (
        key: string,
        entry: ServiceHealthEntry | undefined,
        label: string
      ) => {
        if (!entry) return;
        if (entry.status === "down" || entry.status === "degraded") {
          healthWarnings.push({ key, label, source: "health_down" });
        }
      };

      checkService("tts", data.services.tts, "TTS 연결 안 됨");
      checkService("comfyui", data.services.comfyui, "이미지 생성 안 됨");
      checkService("ollama", data.services.ollama, "요약 AI 오프라인");
      checkService("claude_api", data.services.claude_api, "Claude API 오류");
      checkService("chromadb", data.services.chromadb, "벡터 DB 오류");

      // health 기반 경고만 교체 (sse_error 기반은 유지)
      setWarnings((prev) => {
        const sseWarnings = prev.filter((w) => w.source === "sse_error");
        // health 경고 중 이미 동일 key로 sse_error가 있으면 중복 제거
        const dedupedHealth = healthWarnings.filter(
          (hw) => !sseWarnings.some((sw) => sw.key === hw.key)
        );
        return [...sseWarnings, ...dedupedHealth];
      });
    } catch {
      // 네트워크 오류 — 경고 상태 유지
    }
  }, []);

  // SSE error 이벤트 주입 (play.$id.tsx → 이 훅으로 전달)
  const notifySseError = useCallback((payload: ErrorPayload) => {
    // fatal: true 는 다이얼로그로 처리됨 — chip 제외
    if (payload.fatal) return;
    // fallback_applied가 서비스 다운을 의미하는 경우만 chip 등록
    if (!payload.fallback_applied || !FATAL_FALLBACKS.has(payload.fallback_applied)) return;

    const key = payload.stage;
    const label = STAGE_LABEL[payload.stage] ?? `${payload.stage} 오류`;

    setWarnings((prev) => {
      // 동일 key 중복 등록 방지
      if (prev.some((w) => w.key === key)) return prev;
      return [...prev, { key, label, source: "sse_error" }];
    });

    // 30초 후 sse_error 자동 해제 (일시적 오류 가정)
    setTimeout(() => {
      setWarnings((prev) => prev.filter((w) => !(w.key === key && w.source === "sse_error")));
    }, 30_000);
  }, []);

  // 수동 재확인
  const refresh = useCallback(() => {
    void fetchHealth();
  }, [fetchHealth]);

  // 마운트 시 즉시 1회 + 주기 폴링
  useEffect(() => {
    void fetchHealth();
    pollTimerRef.current = setInterval(() => void fetchHealth(), POLL_INTERVAL_MS);

    return () => {
      if (pollTimerRef.current !== null) {
        clearInterval(pollTimerRef.current);
        pollTimerRef.current = null;
      }
    };
  }, [fetchHealth]);

  return { warnings, notifySseError, refresh };
}
