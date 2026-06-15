/**
 * LLMSwitcher.tsx
 * Claude / Gemini 메인 LLM 수동 전환 다이얼로그 (UI_SPEC §6.12, v0.1.3)
 *
 * 진입 경로:
 *   1. SettingsPanel의 "AI 모델" 섹션 → "전환" 버튼
 *   2. SSE turn_paused (reason: refusal_max_retry) → 거부 감지 케이스 다이얼로그
 *
 * API: POST /llm/switch (API_SPEC §5.8)
 *   body: {
 *     target_provider: "claude" | "gemini",
 *     target_model?: ClaudeModelId | null,           (v0.2.15+ 신규 optional)
 *     target_auth_mode?: "api_key" | "oauth",        (v0.2.16 dual-auth)
 *     target_oauth_account_id?: string | null,       (v0.2.16 dual-auth)
 *     scope: "scene" | "permanent"
 *   }
 *
 * 변경 범위 Radio (UI_SPEC §6.12 v0.1.3 갱신):
 *   - "이 씬에 한정" (scope: "scene") — 5턴 임계 또는 [TIME_ADVANCE: day] 시 자동 복귀
 *   - "영구 변경" (scope: "permanent") — config.yaml 저장, 명시 재전환까지 유지
 *
 * scope 토글 규칙 (v0.2.15+):
 *   - provider만 변경 → scope 토글 활성 (기존 동작)
 *   - model 변경 (provider=claude 유지) → scope 토글 disabled + "영구 적용" 강제
 *   - provider + model 동시 변경 → model 우선, permanent 강제
 *   - auth_mode 변경 → model 변경과 동일하게 permanent 강제 (v0.2.16)
 */

import { useState } from "react";
import { X, CheckCircle2 } from "lucide-react";
import type { ActiveProvider, ClaudeModelId, ClaudeAuthMode, ClaudeOAuthAccount } from "../contexts/SettingsContext";
import { extractErrorMessage } from "./SettingsPanel";

// ---- Claude 모델 메타 정보 ----
interface ClaudeModelMeta {
  id: ClaudeModelId;
  title: string;
  description: string;
}

const CLAUDE_MODELS: ClaudeModelMeta[] = [
  {
    id: "claude-opus-4-7",
    title: "Claude Opus 4.7",
    description: "최고 품질, 비용 높음. 라나 캐릭터 연기에 최적화",
  },
  {
    id: "claude-sonnet-4-5",
    title: "Claude Sonnet 4.5",
    description: "균형형, 비용 낮음. QA·탐색 단계 권장",
  },
  {
    id: "claude-sonnet-4-6",
    title: "Claude Sonnet 4.6",
    description: "균형형 최신, 비용 낮음. Sonnet 중 최신 버전",
  },
];

// ---- API 응답 타입 (API_SPEC §5.8.3 + v0.2.15/v0.2.16 확장) ----
interface LlmSwitchResponse {
  active_provider: "claude" | "gemini";
  scope: "scene" | "permanent";
  switched_at: string;
  /** v0.2.15+: 활성 Claude 모델. active_provider="gemini"인 경우에도 반환 가능 */
  active_model?: ClaudeModelId;
  /** v0.2.16 dual-auth: 활성 인증 모드 */
  active_auth_mode?: ClaudeAuthMode;
  /** v0.2.16 dual-auth: 활성 OAuth 계정 라벨 */
  active_oauth_account_label?: string;
}

// ---- 일반 전환 다이얼로그 Props ----
export interface LLMSwitcherProps {
  isOpen: boolean;
  onClose: () => void;
  currentProvider: ActiveProvider;
  /** 현재 활성 Claude 모델 (v0.2.15+) */
  currentClaudeModel?: ClaudeModelId;
  /** 현재 Claude 인증 모드 (v0.2.16 dual-auth) */
  currentAuthMode?: ClaudeAuthMode;
  /** 현재 활성 OAuth 계정 라벨 표시용 (v0.2.16) */
  currentOAuthAccountLabel?: string;
  /** 등록된 OAuth 계정 목록 (v0.2.16) */
  oauthAccounts?: ClaudeOAuthAccount[];
  onSwitched: (
    newProvider: ActiveProvider,
    newModel?: ClaudeModelId,
    newAuthMode?: ClaudeAuthMode,
    newOAuthAccountLabel?: string
  ) => void;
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
  currentClaudeModel = "claude-opus-4-7",
  currentAuthMode = "api_key",
  currentOAuthAccountLabel,
  oauthAccounts = [],
  onSwitched,
  sessionId = "default",
  storyId = "lana_default",
  userId = "local",
}: LLMSwitcherProps) {
  const [selectedProvider, setSelectedProvider] = useState<ActiveProvider>(currentProvider);
  const [selectedModel, setSelectedModel] = useState<ClaudeModelId>(currentClaudeModel);
  const [selectedAuthMode, setSelectedAuthMode] = useState<ClaudeAuthMode>(currentAuthMode);
  // 선택된 OAuth 계정 ID (oauth 모드에서만 유효)
  const [selectedOAuthAccountId, setSelectedOAuthAccountId] = useState<string | null>(
    oauthAccounts.find((a) => a.active)?.accountId ?? oauthAccounts[0]?.accountId ?? null
  );
  const [selectedScope, setSelectedScope] = useState<"scene" | "permanent">("scene");
  const [isLoading, setIsLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  if (!isOpen) return null;

  // ---- scope 토글 비활성 판단 ----
  // model이 변경된 경우 (provider=claude 유지 + model 변경, 또는 동시 변경) → permanent 강제
  const isModelChanged =
    selectedProvider === "claude" && selectedModel !== currentClaudeModel;
  const isProviderAndModelChanged =
    selectedProvider !== currentProvider && isModelChanged;
  // auth_mode 변경 시에도 permanent 강제 (v0.2.16)
  const isAuthModeChanged =
    selectedProvider === "claude" && selectedAuthMode !== currentAuthMode;
  // model 변경 또는 auth_mode 변경이 있으면 scope 토글 비활성 + permanent 강제
  const scopeForced = isModelChanged || isProviderAndModelChanged || isAuthModeChanged;

  // 실제 전송 scope (강제 시 permanent)
  const effectiveScope = scopeForced ? "permanent" : selectedScope;

  const handleSwitch = async () => {
    setIsLoading(true);
    setErrorMsg(null);

    try {
      // target_model: 현재 모델과 다를 때만 전송 (백엔드 머지 정책 활용)
      const modelChanged = selectedProvider === "claude" && selectedModel !== currentClaudeModel;
      const authModeChanged = selectedProvider === "claude" && selectedAuthMode !== currentAuthMode;

      const payload: {
        target_provider: string;
        scope: string;
        target_model?: ClaudeModelId;
        target_auth_mode?: ClaudeAuthMode;
        target_oauth_account_id?: string | null;
      } = {
        target_provider: selectedProvider,
        scope: effectiveScope,
      };
      if (modelChanged) {
        payload.target_model = selectedModel;
      }
      // auth_mode 변경값만 전송 (변경값 없으면 생략)
      if (authModeChanged) {
        payload.target_auth_mode = selectedAuthMode;
        if (selectedAuthMode === "oauth") {
          payload.target_oauth_account_id = selectedOAuthAccountId;
        }
      }

      const res = await fetch("/llm/switch", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-User-Id": userId,
          "X-Session-Id": sessionId,
          "X-Story-Id": storyId,
        },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => ({ detail: res.statusText }));
        setErrorMsg(extractErrorMessage(errData) ?? "전환 실패");
        return;
      }

      const data: LlmSwitchResponse = await res.json();
      // 응답 필드를 콜백으로 전달
      onSwitched(
        data.active_provider,
        data.active_model,
        data.active_auth_mode,
        data.active_oauth_account_label
      );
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
          <p className="text-[12px] font-medium text-[#636363] uppercase tracking-wide">엔진 선택</p>
          <RadioCard
            value="claude"
            selected={selectedProvider === "claude"}
            onChange={() => setSelectedProvider("claude")}
            title="Claude (Anthropic)"
            description="라나 캐릭터 연기 최적화. 아래에서 모델 선택 가능"
          />
          <RadioCard
            value="gemini"
            selected={selectedProvider === "gemini"}
            onChange={() => setSelectedProvider("gemini")}
            title="Gemini 3.1 Pro (Google)"
            description="Safety 우회, NSFW 세부묘사 자유도 높음"
          />
        </div>

        {/* Claude 모델 선택 — provider=claude 시만 표시 */}
        {selectedProvider === "claude" && (
          <div className="space-y-2">
            <p className="text-[12px] font-medium text-[#636363] uppercase tracking-wide">Claude 모델</p>
            {CLAUDE_MODELS.map((m) => (
              <RadioCard
                key={m.id}
                value={m.id}
                selected={selectedModel === m.id}
                onChange={() => setSelectedModel(m.id)}
                title={m.title}
                description={m.description}
              />
            ))}
          </div>
        )}

        {/* 인증 모드 선택 — provider=claude 시만 표시 (v0.2.16 dual-auth) */}
        {selectedProvider === "claude" && (
          <div className="space-y-2">
            <p className="text-[12px] font-medium text-[#636363] uppercase tracking-wide">인증 방식</p>
            <RadioCard
              value="api_key"
              selected={selectedAuthMode === "api_key"}
              onChange={() => setSelectedAuthMode("api_key")}
              title="API 키"
              description="정량제 결제 — 사용량에 따라 청구"
            />
            {oauthAccounts.length > 0 ? (
              oauthAccounts.map((acc) => {
                // 만료까지 남은 일수 계산
                const daysLeft = Math.ceil(
                  (new Date(acc.expiresAt).getTime() - Date.now()) / (1000 * 60 * 60 * 24)
                );
                const isExpired = daysLeft <= 0;
                const desc = isExpired
                  ? "만료됨 — 갱신 필요"
                  : `Pro 구독 풀에서 차감 · D-${daysLeft}일 후 만료`;

                return (
                  <RadioCard
                    key={acc.accountId}
                    value={`oauth-${acc.accountId}`}
                    selected={selectedAuthMode === "oauth" && selectedOAuthAccountId === acc.accountId}
                    onChange={() => {
                      if (!isExpired) {
                        setSelectedAuthMode("oauth");
                        setSelectedOAuthAccountId(acc.accountId);
                      }
                    }}
                    title={`OAuth · ${acc.label}`}
                    description={desc}
                    disabled={isExpired}
                  />
                );
              })
            ) : (
              /* OAuth 계정 미등록 시 안내 */
              <div
                className="rounded-[14px] border border-dashed border-black/15 px-4 py-3
                            text-[12px] text-[#636363]"
              >
                OAuth 계정 미등록 — 설정 패널에서 "OAuth 계정 관리"로 추가하세요
              </div>
            )}
          </div>
        )}

        {/* 현재 인증 상태 표시 (변경 없을 때) */}
        {selectedProvider === "claude" &&
          !isAuthModeChanged &&
          currentAuthMode === "oauth" &&
          currentOAuthAccountLabel && (
            <div
              className="flex items-center gap-2 rounded-[12px] bg-green-50 border border-green-200
                          px-3 py-2"
            >
              <CheckCircle2 className="h-3.5 w-3.5 text-green-600 shrink-0" />
              <span className="text-[12px] text-green-700">
                OAuth 활성: {currentOAuthAccountLabel}
              </span>
            </div>
          )}

        {/* 변경 범위 Radio 그룹 (UI_SPEC §6.12 v0.1.3 갱신, API_SPEC §5.8.2) */}
        <div className="space-y-2">
          <div className="flex items-center gap-2">
            <p className="text-[12px] font-medium text-[#636363] uppercase tracking-wide">변경 범위</p>
            {/* model/auth_mode 변경 시 scope 토글 비활성 안내 */}
            {scopeForced && (
              <span className="text-[11px] font-medium text-[#007aff] bg-[#007aff]/8 rounded-full px-2 py-0.5">
                {isAuthModeChanged ? "인증 변경 시 영구 적용" : "모델 변경 시 영구 적용"}
              </span>
            )}
          </div>
          <RadioCard
            value="scene"
            selected={!scopeForced && selectedScope === "scene"}
            onChange={() => !scopeForced && setSelectedScope("scene")}
            title="이 씬에 한정"
            description="5턴 후 또는 다음날 시작 시 Claude로 자동 복귀"
            disabled={scopeForced}
          />
          <RadioCard
            value="permanent"
            selected={scopeForced || selectedScope === "permanent"}
            onChange={() => !scopeForced && setSelectedScope("permanent")}
            title="영구 변경"
            description="config.yaml에 저장, 사용자 명시 재전환 시까지 유지"
            disabled={scopeForced}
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
  disabled?: boolean;
}

function RadioCard({ value, selected, onChange, title, description, disabled = false }: RadioCardProps) {
  return (
    <button
      type="button"
      role="radio"
      aria-checked={selected}
      disabled={disabled}
      onClick={onChange}
      className={`w-full text-left rounded-[14px] px-4 py-3 border transition-all
                  flex items-start gap-3
                  ${disabled
                    ? "opacity-50 cursor-not-allowed border-black/8 bg-white/40"
                    : selected
                      ? "border-[#007aff] bg-[#007aff]/5"
                      : "border-black/10 bg-white/60 hover:bg-white/80"
                  }`}
    >
      {/* Radio 인디케이터 */}
      <span
        className={`mt-0.5 h-4 w-4 rounded-full border-2 flex items-center justify-center shrink-0
                    ${selected && !disabled ? "border-[#007aff]" : "border-[#c0c0c0]"}`}
      >
        {selected && !disabled && (
          <span className="h-2 w-2 rounded-full" style={{ backgroundColor: "var(--color-portal-blue)" }} />
        )}
        {selected && disabled && (
          <span className="h-2 w-2 rounded-full bg-[#007aff]" />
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
