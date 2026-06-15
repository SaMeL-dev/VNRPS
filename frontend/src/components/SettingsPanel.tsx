/**
 * SettingsPanel.tsx
 * 사용자 설정 패널 — 섹션 7종 완전 구현 (UI_SPEC §6.10)
 *
 * 진입 경로: Story Head Bar ⋯ 메뉴 → "설정", 또는 Cmd/Ctrl + , (UI_SPEC §8.2)
 * 시각: 우측에서 슬라이드 인 (Sheet 형태, max-w-sm)
 *
 * 섹션:
 *   1. 음성 (TTS): voice_mode 라디오 (full/dialogue_only)
 *   2. 장면 이미지: image.enabled 스위치
 *   3. 추천답변: enabled + click_auto_send 토글
 *   4. AI 모델: 현재 LLM 표기 + "전환" 버튼 → LLMSwitcher
 *   5. 디버그: debug.enabled + 세부 토글 3종 + "디버그 콘솔 열기" 버튼
 *   6. UI: 사이드바 기본 상태 (localStorage), 글꼴 크기 Nice-to-Have 스켈레톤
 *   7. 세션·데이터: "이 세션 삭제" / "데이터 초기화" (위험)
 *
 * API 매핑:
 *   - 변경 시: PATCH /settings (debounce 500ms, SettingsContext.patch)
 *   - LLM 전환: POST /llm/switch (LLMSwitcher 컴포넌트 위임)
 */

import { useState, useEffect, useCallback } from "react";
import { X, Volume2, Image as ImageIcon, MessageSquare,
         Cpu, Bug, Monitor, Trash2, ChevronDown, ChevronRight,
         TerminalSquare, AlertTriangle, Key, CheckCircle2,
         Clock, Trash } from "lucide-react";
import { useSettings } from "../contexts/SettingsContext";
import type { ActiveProvider, ClaudeModelId, ClaudeAuthMode, ClaudeOAuthAccount } from "../contexts/SettingsContext";
import LLMSwitcher from "./LLMSwitcher";

// ---- Props (UI_SPEC §6.10) ----
export interface SettingsPanelProps {
  isOpen: boolean;
  onClose: () => void;
  /** DebugConsole 열기 콜백 (SettingsPanel 내 "디버그 콘솔 열기" 버튼에서 호출) */
  onOpenDebugConsole?: () => void;
}

/**
 * FastAPI 에러 응답에서 사용자 표시용 메시지 추출.
 * - 커스텀 400/404: detail = { error: { code, stage, message } } → message 반환
 * - pydantic 422: detail = [{ type, loc, msg, ... }] → 첫 항목의 loc/msg 조합 반환
 * - 그 외: detail이 문자열이면 그대로, 아니면 null (호출자가 fallback 처리)
 */
export function extractErrorMessage(err: unknown): string | null {
  if (err == null || typeof err !== "object") return null;
  const detail = (err as { detail?: unknown }).detail;
  if (detail == null) return null;
  if (typeof detail === "string") return detail;
  // pydantic 422 — 배열
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0] as { loc?: unknown[]; msg?: string };
    const field = Array.isArray(first.loc) ? first.loc.slice(1).join(".") : "";
    return field ? `${field}: ${first.msg ?? "검증 실패"}` : (first.msg ?? "검증 실패");
  }
  // 커스텀 400/404 — { error: { message } }
  const errorObj = (detail as { error?: { message?: string } }).error;
  if (errorObj && typeof errorObj.message === "string") return errorObj.message;
  return null;
}

// ---- 세션 삭제 확인 다이얼로그 ----
interface DangerConfirmProps {
  isOpen: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  onConfirm: () => void;
  onCancel: () => void;
}

function DangerConfirmDialog({
  isOpen, title, description, confirmLabel, onConfirm, onCancel,
}: DangerConfirmProps) {
  if (!isOpen) return null;
  return (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center"
      style={{ backgroundColor: "rgba(0,0,0,0.4)" }}
    >
      <div className="frost-card w-full max-w-sm mx-4 rounded-[24px] p-6 space-y-4 shadow-xl">
        <h3 className="text-[16px] font-semibold text-[#000000]"
            style={{ fontFamily: "var(--font-display)" }}>{title}</h3>
        <p className="text-[14px] text-[#636363] leading-relaxed">{description}</p>
        <div className="flex justify-end gap-2">
          <button onClick={onCancel} className="pill-ghost">취소</button>
          <button
            onClick={onConfirm}
            className="px-4 py-2 rounded-full text-[13px] font-medium bg-red-500 text-white
                       hover:bg-red-600 transition-colors"
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}

// ---- Toggle 스위치 컴포넌트 ----
interface ToggleProps {
  checked: boolean;
  onChange: (v: boolean) => void;
  disabled?: boolean;
  ariaLabel?: string;
}

function Toggle({ checked, onChange, disabled = false, ariaLabel }: ToggleProps) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={ariaLabel}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`relative inline-flex h-6 w-11 items-center rounded-full transition-colors
                  focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#007aff]
                  ${disabled ? "opacity-40 cursor-not-allowed" : "cursor-pointer"}
                  ${checked ? "bg-[#007aff]" : "bg-[#d0d0d0]"}`}
    >
      <span
        className={`inline-block h-5 w-5 rounded-full bg-white shadow-sm transform transition-transform
                    ${checked ? "translate-x-[22px]" : "translate-x-[2px]"}`}
      />
    </button>
  );
}

// ---- 섹션 헤더 컴포넌트 ----
interface SectionProps {
  icon: React.ReactNode;
  title: string;
  children: React.ReactNode;
}

function Section({ icon, title, children }: SectionProps) {
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2 text-[12px] font-semibold text-[#636363] uppercase tracking-wider">
        {icon}
        <span>{title}</span>
      </div>
      <div className="space-y-2">{children}</div>
    </div>
  );
}

// ---- SettingRow (라벨 + 우측 컨트롤) ----
interface SettingRowProps {
  label: string;
  sublabel?: string;
  control: React.ReactNode;
}

function SettingRow({ label, sublabel, control }: SettingRowProps) {
  return (
    <div className="flex items-center justify-between gap-4 py-1.5">
      <div>
        <p className="text-[14px] text-[#000000] leading-tight">{label}</p>
        {sublabel && <p className="text-[12px] text-[#636363] mt-0.5 leading-snug">{sublabel}</p>}
      </div>
      <div className="shrink-0">{control}</div>
    </div>
  );
}

// ---- 메인 컴포넌트 ----

export default function SettingsPanel({
  isOpen,
  onClose,
  onOpenDebugConsole,
}: SettingsPanelProps) {
  const { settings, patch, silentBillingRisk } = useSettings();

  // LLMSwitcher 다이얼로그 열림 여부
  const [llmSwitcherOpen, setLlmSwitcherOpen] = useState(false);

  // OAuth 계정 등록 폼 상태
  const [oauthFormOpen, setOauthFormOpen] = useState(false);
  const [oauthFormLabel, setOauthFormLabel] = useState("");
  const [oauthFormToken, setOauthFormToken] = useState("");
  const [oauthFormLoading, setOauthFormLoading] = useState(false);
  const [oauthFormError, setOauthFormError] = useState<string | null>(null);

  // OAuth 계정 삭제 확인 대상 ID
  const [oauthDeleteTargetId, setOauthDeleteTargetId] = useState<string | null>(null);

  // 위험 작업 확인 다이얼로그 상태
  const [dangerDialog, setDangerDialog] = useState<{
    open: boolean;
    title: string;
    description: string;
    confirmLabel: string;
    onConfirm: () => void;
  }>({
    open: false,
    title: "",
    description: "",
    confirmLabel: "확인",
    onConfirm: () => {},
  });

  // 디버그 세부 토글 펼침 상태 (debug.enabled 일 때 노출)
  const [debugExpanded, setDebugExpanded] = useState(false);

  // debug.enabled ON 시 자동 펼침
  useEffect(() => {
    if (settings.debug.enabled) setDebugExpanded(true);
  }, [settings.debug.enabled]);

  // 단축키 Cmd/Ctrl + , 는 부모(play.$id.tsx)가 전역으로 토글 (UI_SPEC §8.2, compliance #4)

  // ---- voice_mode 변경 ----
  const handleVoiceModeChange = useCallback(
    (mode: "full" | "dialogue_only") => {
      void patch({ voiceMode: mode });
    },
    [patch]
  );

  // ---- image.enabled 변경 ----
  const handleImageEnabledChange = useCallback(
    (enabled: boolean) => {
      void patch({ imageEnabled: enabled });
    },
    [patch]
  );

  // ---- suggestions 변경 ----
  const handleSuggestionsEnabledChange = useCallback(
    (enabled: boolean) => {
      void patch({
        suggestions: {
          enabled,
          clickAutoSend: enabled ? settings.suggestions.clickAutoSend : false,
        },
      });
    },
    [patch, settings.suggestions.clickAutoSend]
  );

  const handleSuggestionsAutoSendChange = useCallback(
    (clickAutoSend: boolean) => {
      void patch({ suggestions: { enabled: settings.suggestions.enabled, clickAutoSend } });
    },
    [patch, settings.suggestions.enabled]
  );

  // ---- debug 변경 ----
  const handleDebugEnabledChange = useCallback(
    (enabled: boolean) => {
      void patch({
        debug: {
          enabled,
          logPrompts: settings.debug.logPrompts,
          logTokenUsage: settings.debug.logTokenUsage,
          exposeMaxTokens: settings.debug.exposeMaxTokens,
        },
      });
    },
    [patch, settings.debug]
  );

  const handleDebugSubToggle = useCallback(
    (field: "logPrompts" | "logTokenUsage" | "exposeMaxTokens", value: boolean) => {
      void patch({
        debug: {
          ...settings.debug,
          [field]: value,
        },
      });
    },
    [patch, settings.debug]
  );

  // ---- LLM 전환 완료 ----
  const handleLlmSwitched = useCallback(
    (
      newProvider: ActiveProvider,
      newModel?: ClaudeModelId,
      newAuthMode?: ClaudeAuthMode,
      _newOAuthLabel?: string
    ) => {
      // SettingsContext 낙관적 갱신 (API 호출은 LLMSwitcher 내부에서 완료)
      const delta: Parameters<typeof patch>[0] = { activeProvider: newProvider };
      if (newModel !== undefined) delta.claudeModel = newModel;
      if (newAuthMode !== undefined) delta.claudeAuthMode = newAuthMode;
      void patch(delta);
    },
    [patch]
  );

  // ---- OAuth 계정 등록 (POST /llm/oauth/accounts) ----
  const handleOauthRegister = useCallback(async () => {
    if (!oauthFormLabel.trim() || !oauthFormToken.trim()) {
      setOauthFormError("라벨과 토큰을 모두 입력해주세요.");
      return;
    }
    setOauthFormLoading(true);
    setOauthFormError(null);
    try {
      const res = await fetch("/llm/oauth/accounts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          label: oauthFormLabel.trim(),
          access_token: oauthFormToken.trim(),
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: res.statusText }));
        setOauthFormError(extractErrorMessage(err) ?? "등록 실패");
        return;
      }
      const data: {
        account_id: string;
        label: string;
        issued_at: string;
        expires_at: string;
        active: boolean;
      } = await res.json();
      const newAccount: ClaudeOAuthAccount = {
        accountId: data.account_id,
        label: data.label,
        issuedAt: data.issued_at,
        expiresAt: data.expires_at,
        active: data.active,
      };
      // SettingsContext에 낙관적 추가
      void patch({
        claudeOAuthAccounts: [...settings.claudeOAuthAccounts, newAccount],
      });
      setOauthFormLabel("");
      setOauthFormToken("");
      setOauthFormOpen(false);
    } catch {
      setOauthFormError("네트워크 오류가 발생했습니다.");
    } finally {
      setOauthFormLoading(false);
    }
  }, [oauthFormLabel, oauthFormToken, patch, settings.claudeOAuthAccounts]);

  // ---- OAuth 계정 삭제 (DELETE /llm/oauth/accounts/{id}) ----
  const handleOauthDelete = useCallback(
    async (accountId: string) => {
      try {
        await fetch(`/llm/oauth/accounts/${accountId}`, { method: "DELETE" });
        // SettingsContext에서 낙관적 제거
        void patch({
          claudeOAuthAccounts: settings.claudeOAuthAccounts.filter(
            (a) => a.accountId !== accountId
          ),
          // 삭제된 계정이 활성이면 api_key로 폴백
          ...(settings.activeOAuthAccountId === accountId && {
            activeOAuthAccountId: null,
            claudeAuthMode: "api_key",
          }),
        });
      } catch {
        // 삭제 실패 시 조용히 무시 (UI 상태는 유지)
        console.warn("[SettingsPanel] OAuth 계정 삭제 실패:", accountId);
      } finally {
        setOauthDeleteTargetId(null);
      }
    },
    [patch, settings.claudeOAuthAccounts, settings.activeOAuthAccountId]
  );

  // ---- 사이드바 기본 상태 (localStorage) ----
  const sidebarDefault = localStorage.getItem("sidebar_default") ?? "expanded";
  const handleSidebarDefaultChange = useCallback((collapsed: boolean) => {
    localStorage.setItem("sidebar_default", collapsed ? "collapsed" : "expanded");
  }, []);

  // ---- 세션 삭제 / 데이터 초기화 ----
  const openDangerDialog = useCallback(
    (
      title: string,
      description: string,
      confirmLabel: string,
      onConfirm: () => void
    ) => {
      setDangerDialog({ open: true, title, description, confirmLabel, onConfirm });
    },
    []
  );

  const handleSessionDelete = useCallback(() => {
    openDangerDialog(
      "이 세션을 삭제하시겠어요?",
      "삭제하면 모든 대화 기록과 메모리가 영구적으로 사라집니다. 되돌릴 수 없습니다.",
      "삭제",
      async () => {
        try {
          await fetch(`/sessions/${settings.sessionId}`, {
            method: "DELETE",
            headers: {
              "X-User-Id": settings.userId,
              "X-Story-Id": settings.storyId,
            },
          });
        } catch {
          console.warn("[SettingsPanel] 세션 삭제 실패");
        }
        setDangerDialog((prev) => ({ ...prev, open: false }));
        onClose();
      }
    );
  }, [openDangerDialog, settings, onClose]);

  const handleDataReset = useCallback(() => {
    openDangerDialog(
      "모든 데이터를 초기화하시겠어요?",
      "이 작업은 세션 DB, 메모리, 이미지 캐시를 모두 지웁니다. 복구 불가능합니다.",
      "초기화",
      () => {
        // MVP: 단순 알림 (Should-Have — 실제 엔드포인트 구현 후 연결)
        setDangerDialog((prev) => ({ ...prev, open: false }));
        alert("데이터 초기화는 추후 구현 예정입니다.");
      }
    );
  }, [openDangerDialog]);

  // ---- 렌더 ----

  if (!isOpen) return null;

  // provider + model + 인증 조합 표기 (v0.2.16 — 인증/계정 라벨 병기)
  const claudeModelShortName: Record<string, string> = {
    "claude-opus-4-7": "Opus 4.7",
    "claude-sonnet-4-5": "Sonnet 4.5",
    "claude-sonnet-4-6": "Sonnet 4.6",
  };

  let providerLabel: string;
  if (settings.activeProvider === "claude") {
    const modelPart = claudeModelShortName[settings.claudeModel] ?? settings.claudeModel;
    if (settings.claudeAuthMode === "oauth") {
      const activeAccount = settings.claudeOAuthAccounts.find(
        (a) => a.accountId === settings.activeOAuthAccountId
      );
      const accountLabel = activeAccount?.label ?? "OAuth";
      providerLabel = `Claude · ${modelPart} (Pro · ${accountLabel})`;
    } else {
      providerLabel = `Claude · ${modelPart} (API)`;
    }
  } else {
    providerLabel = "Gemini · 3.1 Pro";
  }

  return (
    <>
      {/* 백드롭 */}
      <div
        className="fixed inset-0 z-40 bg-black/20"
        onClick={onClose}
      />

      {/* 패널 본체 — 우측 슬라이드 인 */}
      <div
        className="fixed right-0 top-0 bottom-0 z-50 w-full max-w-sm
                   flex flex-col bg-white/90 backdrop-blur-xl shadow-2xl overflow-y-auto"
        style={{ borderLeft: "1px solid rgba(0,0,0,0.06)" }}
        role="dialog"
        aria-label="설정"
      >
        {/* ===== 패널 헤더 ===== */}
        <div className="sticky top-0 z-10 flex items-center justify-between px-6 py-5
                        bg-white/80 backdrop-blur border-b border-black/5">
          <h2
            className="text-[18px] font-semibold text-[#000000]"
            style={{ fontFamily: "var(--font-display)" }}
          >
            설정
          </h2>
          <button
            onClick={onClose}
            aria-label="닫기"
            className="h-8 w-8 rounded-full hover:bg-black/5 flex items-center justify-center transition-colors"
          >
            <X className="h-4 w-4 text-[#636363]" />
          </button>
        </div>

        {/* ===== 패널 바디 ===== */}
        <div className="flex-1 px-6 py-6 space-y-7">

          {/* ---- silent_billing_risk 배너 (v0.2.16 — 패널 최상단) ---- */}
          {silentBillingRisk && (
            <div
              className="flex items-start gap-3 rounded-[14px] border border-amber-300
                          bg-amber-50 px-4 py-3"
            >
              <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0 mt-0.5" />
              <div>
                <p className="text-[13px] font-medium text-amber-800 leading-tight">
                  ANTHROPIC_API_KEY 환경변수 감지
                </p>
                <p className="text-[12px] text-amber-700 mt-0.5 leading-snug">
                  OAuth 모드에서도 API 키로 청구될 위험이 있습니다.
                  환경변수를 제거하거나 백엔드 설정을 확인하세요.
                </p>
              </div>
            </div>
          )}

          {/* ---- 1. 음성 (TTS) ---- */}
          <Section icon={<Volume2 className="h-3.5 w-3.5" />} title="음성 (TTS)">
            {/* voice_mode 라디오 */}
            <div className="space-y-1.5">
              {(
                [
                  { value: "full", label: "전체", sublabel: "나레이션·대사 모두 음성 출력" },
                  { value: "dialogue_only", label: "대사만", sublabel: "나레이션 제외, 대사(\"...\")만 음성" },
                ] as const
              ).map(({ value, label, sublabel }) => (
                <button
                  key={value}
                  type="button"
                  role="radio"
                  aria-checked={settings.voiceMode === value}
                  onClick={() => handleVoiceModeChange(value)}
                  className={`w-full text-left rounded-[12px] px-4 py-2.5 border transition-all flex items-center gap-3
                              ${settings.voiceMode === value
                                ? "border-[#007aff] bg-[#007aff]/5"
                                : "border-black/10 bg-white/60 hover:bg-white/80"}`}
                >
                  <span
                    className={`h-4 w-4 rounded-full border-2 flex items-center justify-center shrink-0
                                ${settings.voiceMode === value ? "border-[#007aff]" : "border-[#c0c0c0]"}`}
                  >
                    {settings.voiceMode === value && (
                      <span className="h-2 w-2 rounded-full bg-[#007aff]" />
                    )}
                  </span>
                  <span>
                    <span className="block text-[14px] font-medium text-[#000000]">{label}</span>
                    <span className="block text-[12px] text-[#636363]">{sublabel}</span>
                  </span>
                </button>
              ))}
            </div>

            {/* voice_speed Nice-to-Have 스켈레톤 */}
            <div
              className="rounded-[12px] border border-dashed border-black/15 px-4 py-3
                         text-[12px] text-[#c0c0c0]"
            >
              음성 속도 조절 (0.8x ~ 1.5x) — 추후 구현 예정
            </div>
          </Section>

          <Divider />

          {/* ---- 2. 장면 이미지 ---- */}
          <Section icon={<ImageIcon className="h-3.5 w-3.5" />} title="장면 이미지">
            <SettingRow
              label="매 턴 이미지 생성"
              sublabel="ComfyUI SDXL을 사용해 장면 이미지를 자동 생성합니다"
              control={
                <Toggle
                  checked={settings.imageEnabled}
                  onChange={handleImageEnabledChange}
                  ariaLabel="장면 이미지 토글"
                />
              }
            />
          </Section>

          <Divider />

          {/* ---- 3. 추천답변 ---- */}
          <Section icon={<MessageSquare className="h-3.5 w-3.5" />} title="추천답변">
            <SettingRow
              label="추천답변 표시"
              sublabel="능청·도발·진중 3종 추천 입력 표시"
              control={
                <Toggle
                  checked={settings.suggestions.enabled}
                  onChange={handleSuggestionsEnabledChange}
                  ariaLabel="추천답변 표시 토글"
                />
              }
            />
            <SettingRow
              label="클릭 시 자동 전송"
              sublabel="추천답변 클릭 시 즉시 전송 (토글 1 OFF 시 비활성)"
              control={
                <Toggle
                  checked={settings.suggestions.clickAutoSend}
                  onChange={handleSuggestionsAutoSendChange}
                  // 토글 1 OFF 시 종속 비활성 (UI_SPEC §6.10 섹션 3)
                  disabled={!settings.suggestions.enabled}
                  ariaLabel="추천답변 자동전송 토글"
                />
              }
            />
          </Section>

          <Divider />

          {/* ---- 4. AI 모델 ---- */}
          <Section icon={<Cpu className="h-3.5 w-3.5" />} title="AI 모델">
            <div className="flex items-center justify-between gap-4 py-1.5">
              <div>
                <p className="text-[14px] text-[#000000] leading-tight">현재 모델</p>
                <p className="text-[13px] font-medium text-[#007aff] mt-0.5">{providerLabel}</p>
              </div>
              <button
                onClick={() => setLlmSwitcherOpen(true)}
                className="pill-ghost text-[13px]"
              >
                전환
              </button>
            </div>
          </Section>

          {/* ---- 4-1. OAuth 계정 관리 (provider=claude 시 표시) ---- */}
          {settings.activeProvider === "claude" && (
            <>
              <Divider />
              <Section icon={<Key className="h-3.5 w-3.5" />} title="OAuth 계정 관리">

                {/* 인라인 안내 */}
                <div
                  className="rounded-[12px] border border-black/8 bg-black/2 px-4 py-3
                              text-[12px] text-[#636363] leading-relaxed space-y-1"
                >
                  <p className="font-medium text-[#3e3e3e]">OAuth 토큰 발급 방법</p>
                  <p>
                    터미널에서{" "}
                    <code
                      className="bg-black/8 rounded px-1 py-0.5 text-[11px] font-mono"
                    >
                      claude setup-token
                    </code>{" "}
                    실행 → 브라우저 인증 → 출력된 토큰을 아래 입력란에 붙여넣기
                  </p>
                </div>

                {/* 등록된 계정 카드 리스트 */}
                {settings.claudeOAuthAccounts.length > 0 && (
                  <div className="space-y-2">
                    {settings.claudeOAuthAccounts.map((acc) => {
                      const daysLeft = Math.ceil(
                        (new Date(acc.expiresAt).getTime() - Date.now()) / (1000 * 60 * 60 * 24)
                      );
                      const isExpired = daysLeft <= 0;
                      const isActive =
                        settings.claudeAuthMode === "oauth" &&
                        settings.activeOAuthAccountId === acc.accountId;
                      const showDeleteConfirm = oauthDeleteTargetId === acc.accountId;

                      return (
                        <div
                          key={acc.accountId}
                          className={`rounded-[14px] border px-4 py-3 space-y-2
                                      ${isActive
                                        ? "border-[#007aff]/40 bg-[#007aff]/5"
                                        : "border-black/10 bg-white/60"}`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-2 min-w-0">
                              {/* 활성 표시 */}
                              {isActive && (
                                <CheckCircle2 className="h-3.5 w-3.5 text-[#007aff] shrink-0" />
                              )}
                              <span className="text-[13px] font-medium text-[#000000] truncate">
                                {acc.label}
                              </span>
                              {isActive && (
                                <span
                                  className="shrink-0 text-[10px] font-medium text-[#007aff]
                                             bg-[#007aff]/10 rounded-full px-2 py-0.5"
                                >
                                  활성
                                </span>
                              )}
                            </div>

                            {/* 삭제 버튼 */}
                            {!showDeleteConfirm ? (
                              <button
                                onClick={() => setOauthDeleteTargetId(acc.accountId)}
                                aria-label="계정 삭제"
                                className="h-7 w-7 rounded-full hover:bg-red-50 flex items-center
                                           justify-center transition-colors shrink-0"
                              >
                                <Trash className="h-3.5 w-3.5 text-[#636363] hover:text-red-500" />
                              </button>
                            ) : (
                              <div className="flex items-center gap-1 shrink-0">
                                <button
                                  onClick={() => void handleOauthDelete(acc.accountId)}
                                  className="text-[11px] font-medium text-red-600
                                             hover:text-red-700 px-2 py-1 rounded-full
                                             hover:bg-red-50 transition-colors"
                                >
                                  삭제
                                </button>
                                <button
                                  onClick={() => setOauthDeleteTargetId(null)}
                                  className="text-[11px] text-[#636363] px-2 py-1 rounded-full
                                             hover:bg-black/5 transition-colors"
                                >
                                  취소
                                </button>
                              </div>
                            )}
                          </div>

                          {/* 만료 배지 */}
                          <div className="flex items-center gap-1.5">
                            <Clock className="h-3 w-3 text-[#636363] shrink-0" />
                            {isExpired ? (
                              <span
                                className="text-[11px] font-medium text-red-600
                                           bg-red-50 rounded-full px-2 py-0.5"
                              >
                                만료됨
                              </span>
                            ) : daysLeft <= 7 ? (
                              <span
                                className="text-[11px] font-medium text-red-600
                                           bg-red-50 rounded-full px-2 py-0.5"
                              >
                                D-{daysLeft}일 후 만료
                              </span>
                            ) : daysLeft <= 30 ? (
                              <span
                                className="text-[11px] font-medium text-amber-700
                                           bg-amber-50 rounded-full px-2 py-0.5"
                              >
                                D-{daysLeft}일 후 만료
                              </span>
                            ) : (
                              <span className="text-[11px] text-[#636363]">
                                D-{daysLeft}일 후 만료
                              </span>
                            )}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}

                {/* 계정 등록 폼 */}
                {oauthFormOpen ? (
                  <div
                    className="rounded-[14px] border border-[#007aff]/30 bg-[#007aff]/3
                                px-4 py-4 space-y-3"
                  >
                    <p className="text-[12px] font-medium text-[#3e3e3e]">새 OAuth 계정 등록</p>

                    <div className="space-y-2">
                      <input
                        type="text"
                        value={oauthFormLabel}
                        onChange={(e) => setOauthFormLabel(e.target.value)}
                        placeholder="계정 라벨 (예: pro-1, 개인계정)"
                        className="w-full rounded-[10px] border border-black/10 bg-white/80
                                   px-3 py-2 text-[13px] outline-none
                                   focus:border-[#007aff] transition-colors"
                      />
                      <input
                        type="password"
                        value={oauthFormToken}
                        onChange={(e) => setOauthFormToken(e.target.value)}
                        placeholder="OAuth 토큰 붙여넣기"
                        className="w-full rounded-[10px] border border-black/10 bg-white/80
                                   px-3 py-2 text-[13px] outline-none font-mono
                                   focus:border-[#007aff] transition-colors"
                      />
                    </div>

                    {oauthFormError && (
                      <p className="text-[12px] text-red-500">{oauthFormError}</p>
                    )}

                    <div className="flex justify-end gap-2">
                      <button
                        onClick={() => {
                          setOauthFormOpen(false);
                          setOauthFormLabel("");
                          setOauthFormToken("");
                          setOauthFormError(null);
                        }}
                        className="pill-ghost text-[13px]"
                        disabled={oauthFormLoading}
                      >
                        취소
                      </button>
                      <button
                        onClick={() => void handleOauthRegister()}
                        className="pill-primary flex items-center gap-1.5"
                        disabled={oauthFormLoading}
                      >
                        {oauthFormLoading && (
                          <span
                            className="inline-block h-3.5 w-3.5 rounded-full border-2
                                       border-white/50 border-t-white animate-spin"
                          />
                        )}
                        등록
                      </button>
                    </div>
                  </div>
                ) : (
                  <button
                    onClick={() => setOauthFormOpen(true)}
                    className="w-full flex items-center justify-center gap-2 rounded-[14px]
                               border border-dashed border-[#007aff]/40 px-4 py-3
                               text-[13px] font-medium text-[#007aff]
                               hover:bg-[#007aff]/5 transition-colors"
                  >
                    + OAuth 계정 추가
                  </button>
                )}

                {/* ToS 안내 */}
                <p className="text-[11px] text-[#636363] leading-relaxed">
                  OAuth 모드 사용 시 Anthropic 이용 약관 준수는 사용자 책임입니다.
                </p>
              </Section>
            </>
          )}

          <Divider />

          {/* ---- 5. 디버그 ---- */}
          <Section icon={<Bug className="h-3.5 w-3.5" />} title="디버그">
            {/* debug.enabled 마스터 토글 */}
            <SettingRow
              label="디버그 모드"
              sublabel="프롬프트·토큰·SSE 이벤트 가시화"
              control={
                <Toggle
                  checked={settings.debug.enabled}
                  onChange={handleDebugEnabledChange}
                  ariaLabel="디버그 모드 토글"
                />
              }
            />

            {/* 세부 토글 — debug.enabled ON 시 노출 */}
            {settings.debug.enabled && (
              <>
                <button
                  type="button"
                  onClick={() => setDebugExpanded((v) => !v)}
                  className="flex items-center gap-1.5 text-[12px] text-[#636363] hover:text-[#000000]
                             transition-colors mt-1"
                >
                  {debugExpanded
                    ? <ChevronDown className="h-3.5 w-3.5" />
                    : <ChevronRight className="h-3.5 w-3.5" />}
                  세부 옵션
                </button>

                {debugExpanded && (
                  <div
                    className="rounded-[14px] border border-black/8 bg-black/2 px-4 py-3 space-y-2"
                  >
                    <SettingRow
                      label="프롬프트 로깅"
                      sublabel="시스템·사용자 메시지 전체 캡처"
                      control={
                        <Toggle
                          checked={settings.debug.logPrompts}
                          onChange={(v) => handleDebugSubToggle("logPrompts", v)}
                          ariaLabel="프롬프트 로깅 토글"
                        />
                      }
                    />
                    <SettingRow
                      label="토큰 사용량 로깅"
                      sublabel="token_usage SSE 이벤트 수신 저장"
                      control={
                        <Toggle
                          checked={settings.debug.logTokenUsage}
                          onChange={(v) => handleDebugSubToggle("logTokenUsage", v)}
                          ariaLabel="토큰 로깅 토글"
                        />
                      }
                    />
                    <SettingRow
                      label="max_tokens 노출"
                      sublabel="LLM 요청 파라미터 표시"
                      control={
                        <Toggle
                          checked={settings.debug.exposeMaxTokens}
                          onChange={(v) => handleDebugSubToggle("exposeMaxTokens", v)}
                          ariaLabel="max_tokens 노출 토글"
                        />
                      }
                    />
                  </div>
                )}

                {/* 디버그 콘솔 열기 버튼 */}
                <button
                  onClick={() => {
                    onClose();
                    onOpenDebugConsole?.();
                  }}
                  className="w-full flex items-center justify-center gap-2 rounded-[14px]
                             border border-[#007aff]/40 bg-[#007aff]/5 px-4 py-3
                             text-[13px] font-medium text-[#007aff] hover:bg-[#007aff]/10
                             transition-colors"
                >
                  <TerminalSquare className="h-4 w-4" />
                  디버그 콘솔 열기
                </button>
              </>
            )}
          </Section>

          <Divider />

          {/* ---- 6. UI ---- */}
          <Section icon={<Monitor className="h-3.5 w-3.5" />} title="UI">
            {/* 사이드바 기본 상태 */}
            <SettingRow
              label="사이드바 기본 접힘"
              sublabel="앱 시작 시 사이드바 접힌 상태로 시작"
              control={
                <Toggle
                  checked={sidebarDefault === "collapsed"}
                  onChange={handleSidebarDefaultChange}
                  ariaLabel="사이드바 기본 상태"
                />
              }
            />

            {/* 글꼴 크기 Nice-to-Have 스켈레톤 */}
            <div
              className="rounded-[12px] border border-dashed border-black/15 px-4 py-3
                         text-[12px] text-[#c0c0c0]"
            >
              글꼴 크기 (small / medium / large) — 추후 구현 예정
            </div>
          </Section>

          <Divider />

          {/* ---- 7. 세션·데이터 ---- */}
          <Section icon={<Trash2 className="h-3.5 w-3.5" />} title="세션·데이터">
            {/* 데이터 내보내기 Should-Have 스켈레톤 */}
            <div
              className="rounded-[12px] border border-dashed border-black/15 px-4 py-3
                         text-[12px] text-[#c0c0c0]"
            >
              데이터 내보내기 (SQLite 백업) — 추후 구현 예정
            </div>

            {/* 이 세션 삭제 */}
            <button
              onClick={handleSessionDelete}
              className="w-full flex items-center justify-center gap-2 rounded-[14px]
                         border border-red-200 bg-red-50 px-4 py-3
                         text-[13px] font-medium text-red-600 hover:bg-red-100
                         transition-colors"
            >
              <Trash2 className="h-4 w-4" />
              이 세션 삭제
            </button>

            {/* 데이터 초기화 */}
            <button
              onClick={handleDataReset}
              className="w-full flex items-center justify-center gap-2 rounded-[14px]
                         border border-red-300 bg-red-100 px-4 py-3
                         text-[13px] font-medium text-red-700 hover:bg-red-200
                         transition-colors"
            >
              <Trash2 className="h-4 w-4" />
              데이터 초기화
            </button>
          </Section>

        </div>
        {/* ===== 패널 바디 끝 ===== */}
      </div>

      {/* LLMSwitcher 다이얼로그 */}
      <LLMSwitcher
        isOpen={llmSwitcherOpen}
        onClose={() => setLlmSwitcherOpen(false)}
        currentProvider={settings.activeProvider}
        currentClaudeModel={settings.claudeModel}
        currentAuthMode={settings.claudeAuthMode}
        currentOAuthAccountLabel={
          settings.claudeAuthMode === "oauth"
            ? (settings.claudeOAuthAccounts.find(
                (a) => a.accountId === settings.activeOAuthAccountId
              )?.label ?? undefined)
            : undefined
        }
        oauthAccounts={settings.claudeOAuthAccounts}
        onSwitched={handleLlmSwitched}
        sessionId={settings.sessionId}
        storyId={settings.storyId}
        userId={settings.userId}
      />

      {/* 위험 작업 확인 다이얼로그 */}
      <DangerConfirmDialog
        isOpen={dangerDialog.open}
        title={dangerDialog.title}
        description={dangerDialog.description}
        confirmLabel={dangerDialog.confirmLabel}
        onConfirm={dangerDialog.onConfirm}
        onCancel={() => setDangerDialog((prev) => ({ ...prev, open: false }))}
      />
    </>
  );
}

// ---- 구분선 ----
function Divider() {
  return <hr className="border-black/5" />;
}
