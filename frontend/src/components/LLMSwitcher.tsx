/**
 * LLMSwitcher.tsx
 * Claude / Gemini 메인 LLM 수동 전환 다이얼로그 (UI_SPEC §6.12, v0.1.3)
 *
 * 진입 경로:
 *   1. SettingsPanel의 "AI 모델" 섹션 → "전환" 버튼
 *   2. SSE turn_paused (reason: refusal_max_retry) → 거부 감지 케이스 다이얼로그
 *
 * API: POST /llm/switch (API_SPEC §5.8)
 *   body: { target_provider: "claude" | "gemini", scope: "scene" | "permanent" }
 *
 * 변경 범위 Radio (UI_SPEC §6.12 v0.1.3 갱신):
 *   - "이 씬에 한정" (scope: "scene") — 5턴 임계 또는 [TIME_ADVANCE: day] 시 자동 복귀
 *   - "영구 변경" (scope: "permanent") — config.yaml 저장, 명시 재전환까지 유지
 */

import { useState } from "react";
import { X } from "lucide-react";
import type { ActiveProvider } from "../contexts/SettingsContext";

// ---- API 응답 타입 (API_SPEC §5.8.3) ----
interface LlmSwitchResponse {
  active_provider: "claude" | "gemini";
  scope: "scene" | "permanent";
  switched_at: string;
}

// ---- 일반 전환 다이얼로그 Props ----
export interface LLMSwitcherProps {
  isOpen: boolean;
  onClose: () => void;
  currentProvider: ActiveProvider;
  onSwitched: (newProvider: ActiveProvider) => void;
  /** 헤더 "X-Session-Id" 등 전달용 */
  sessionId?: string;
  storyId?: string;
  userId?: string;
}

// ---- 거부 감지 케이스 다이얼로그 Props ----
export interface RefusalDialogProps {
  isOpen: boolean;
  onRetry: () => void;
  onSwitchToGemini: () => void;
  onSkip: () => void;
  /** 재시도 횟수 (S-15 에러 케이스: 최대 3회까지만 자동) */
  retryCount?: number;
}

// ---- 일반 LLM 전환 다이얼로그 ----

export default function LLMSwitcher({
  isOpen,
  onClose,
  currentProvider,
  onSwitched,
  sessionId = "default",
  storyId = "lana_default",
  userId = "local",
}: LLMSwitcherProps) {
  const [selectedProvider, setSelectedProvider] = useState<ActiveProvider>(currentProvider);
  const [selectedScope, setSelectedScope] = useState<"scene" | "permanent">("scene");
  const [isLoading, setIsLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  if (!isOpen) return null;

  const handleSwitch = async () => {
    if (selectedProvider === currentProvider && selectedScope === "scene") {
      // 동일 provider 씬 한정 전환은 의미 없으나 사용자가 원하면 허용
    }
    setIsLoading(true);
    setErrorMsg(null);

    try {
      const res = await fetch("/llm/switch", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-User-Id": userId,
          "X-Session-Id": sessionId,
          "X-Story-Id": storyId,
        },
        body: JSON.stringify({
          target_provider: selectedProvider,
          scope: selectedScope,
        }),
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => ({ detail: res.statusText }));
        setErrorMsg(String(errData?.detail ?? "전환 실패"));
        return;
      }

      const data: LlmSwitchResponse = await res.json();
      onSwitched(data.active_provider);
      onClose();
    } catch {
      setErrorMsg("네트워크 오류가 발생했습니다.");
    } finally {
      setIsLoading(false);
    }
  };

  return (
    // 백드롭
    <div
      className="fixed inset-0 z-50 flex items-center justify-center"
      style={{ backgroundColor: "rgba(0,0,0,0.4)" }}
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      <div
        className="frost-card w-full max-w-md mx-4 rounded-[24px] p-6 space-y-5 shadow-xl"
      >
        {/* 헤더 */}
        <div className="flex items-center justify-between">
          <h2
            className="text-[17px] font-semibold text-[#000000]"
            style={{ fontFamily: "var(--font-display)" }}
          >
            AI 모델 전환
          </h2>
          <button
            onClick={onClose}
            aria-label="닫기"
            className="h-8 w-8 rounded-full hover:bg-black/5 flex items-center justify-center transition-colors"
          >
            <X className="h-4 w-4 text-[#636363]" />
          </button>
        </div>

        {/* LLM 선택 Radio 그룹 */}
        <div className="space-y-2">
          <p className="text-[12px] font-medium text-[#636363] uppercase tracking-wide">모델 선택</p>
          <RadioCard
            value="claude"
            selected={selectedProvider === "claude"}
            onChange={() => setSelectedProvider("claude")}
            title="Claude Opus 4.7 (메인)"
            description="라나 캐릭터 연기에 최적화"
          />
          <RadioCard
            value="gemini"
            selected={selectedProvider === "gemini"}
            onChange={() => setSelectedProvider("gemini")}
            title="Gemini 3.1 Pro (보조)"
            description="Safety 우회, NSFW 세부묘사 자유도 높음"
          />
        </div>

        {/* 변경 범위 Radio 그룹 (UI_SPEC §6.12 v0.1.3 갱신, API_SPEC §5.8.2) */}
        <div className="space-y-2">
          <p className="text-[12px] font-medium text-[#636363] uppercase tracking-wide">변경 범위</p>
          <RadioCard
            value="scene"
            selected={selectedScope === "scene"}
            onChange={() => setSelectedScope("scene")}
            title="이 씬에 한정"
            description="5턴 후 또는 다음날 시작 시 Claude로 자동 복귀"
          />
          <RadioCard
            value="permanent"
            selected={selectedScope === "permanent"}
            onChange={() => setSelectedScope("permanent")}
            title="영구 변경"
            description="config.yaml에 저장, 사용자 명시 재전환 시까지 유지"
          />
        </div>

        {/* 에러 메시지 */}
        {errorMsg && (
          <p className="text-[13px] text-red-500 bg-red-50 rounded-[12px] px-3 py-2">
            {errorMsg}
          </p>
        )}

        {/* 푸터 버튼 */}
        <div className="flex justify-end gap-2 pt-1">
          <button
            onClick={onClose}
            className="pill-ghost"
            disabled={isLoading}
          >
            취소
          </button>
          <button
            onClick={() => void handleSwitch()}
            className="pill-primary flex items-center gap-1.5"
            disabled={isLoading}
          >
            {isLoading ? (
              <span className="inline-block h-3.5 w-3.5 rounded-full border-2 border-white/50 border-t-white animate-spin" />
            ) : null}
            전환
          </button>
        </div>
      </div>
    </div>
  );
}

// ---- 거부 감지 케이스 다이얼로그 (UI_SPEC §6.12 / S-15) ----

export function RefusalDialog({
  isOpen,
  onRetry,
  onSwitchToGemini,
  onSkip,
  retryCount = 0,
}: RefusalDialogProps) {
  if (!isOpen) return null;

  // S-15 에러 케이스: 최대 3회까지만 재시도 허용
  const retryDisabled = retryCount >= 3;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center"
      style={{ backgroundColor: "rgba(0,0,0,0.4)" }}
    >
      <div className="frost-card w-full max-w-sm mx-4 rounded-[24px] p-6 space-y-4 shadow-xl">
        <h2
          className="text-[16px] font-semibold text-[#000000]"
          style={{ fontFamily: "var(--font-display)" }}
        >
          이 응답이 거부됐어요
        </h2>
        <p className="text-[14px] text-[#636363] leading-relaxed">
          AI가 이 응답을 생성하지 못했습니다. 어떻게 할까요?
        </p>

        {retryDisabled && (
          <p className="text-[12px] text-amber-600 bg-amber-50 rounded-[10px] px-3 py-2">
            재시도 횟수 초과 (최대 3회). 입력을 변경하거나 Gemini로 전환하세요.
          </p>
        )}

        <div className="flex flex-col gap-2 pt-1">
          <button
            onClick={onSwitchToGemini}
            className="pill-primary w-full justify-center"
          >
            Gemini로 전환
          </button>
          <button
            onClick={onRetry}
            disabled={retryDisabled}
            className="pill-ghost w-full justify-center disabled:opacity-40"
          >
            다시 시도
          </button>
          <button
            onClick={onSkip}
            className="pill-ghost w-full justify-center text-[#636363]"
          >
            응답 건너뛰기
          </button>
        </div>
      </div>
    </div>
  );
}

// ---- RadioCard 내부 컴포넌트 ----

interface RadioCardProps {
  value: string;
  selected: boolean;
  onChange: () => void;
  title: string;
  description: string;
}

function RadioCard({ value, selected, onChange, title, description }: RadioCardProps) {
  return (
    <button
      type="button"
      role="radio"
      aria-checked={selected}
      onClick={onChange}
      className={`w-full text-left rounded-[14px] px-4 py-3 border transition-all
                  flex items-start gap-3
                  ${selected
                    ? "border-[#007aff] bg-[#007aff]/5"
                    : "border-black/10 bg-white/60 hover:bg-white/80"
                  }`}
    >
      {/* Radio 인디케이터 */}
      <span
        className={`mt-0.5 h-4 w-4 rounded-full border-2 flex items-center justify-center shrink-0
                    ${selected ? "border-[#007aff]" : "border-[#c0c0c0]"}`}
      >
        {selected && (
          <span className="h-2 w-2 rounded-full" style={{ backgroundColor: "var(--color-portal-blue)" }} />
        )}
      </span>
      <span className="space-y-0.5">
        <span className="block text-[14px] font-medium text-[#000000]">{title}</span>
        <span className="block text-[12px] text-[#636363] leading-snug">{description}</span>
      </span>
      {/* 접근성: 숨김 value */}
      <input
        type="radio"
        className="sr-only"
        name={`radio-group-${value}`}
        value={value}
        checked={selected}
        onChange={onChange}
        readOnly
      />
    </button>
  );
}
