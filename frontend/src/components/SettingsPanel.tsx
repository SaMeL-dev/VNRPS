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
         TerminalSquare } from "lucide-react";
import { useSettings } from "../contexts/SettingsContext";
import type { ActiveProvider, ClaudeModelId } from "../contexts/SettingsContext";
import LLMSwitcher from "./LLMSwitcher";

// ---- Props (UI_SPEC §6.10) ----
export interface SettingsPanelProps {
  isOpen: boolean;
  onClose: () => void;
  /** DebugConsole 열기 콜백 (SettingsPanel 내 "디버그 콘솔 열기" 버튼에서 호출) */
  onOpenDebugConsole?: () => void;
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
  const { settings, patch } = useSettings();

  // LLMSwitcher 다이얼로그 열림 여부
  const [llmSwitcherOpen, setLlmSwitcherOpen] = useState(false);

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
    (newProvider: ActiveProvider, newModel?: ClaudeModelId) => {
      // SettingsContext 낙관적 갱신 (API 호출은 LLMSwitcher 내부에서 완료)
      const delta: Parameters<typeof patch>[0] = { activeProvider: newProvider };
      // 백엔드가 active_model을 응답에 포함한 경우만 갱신
      if (newModel !== undefined) {
        delta.claudeModel = newModel;
      }
      void patch(delta);
    },
    [patch]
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

  // provider + model 조합 표기 (e.g. "Claude · Sonnet 4.6", "Gemini · 3.1 Pro")
  const claudeModelShortName: Record<string, string> = {
    "claude-opus-4-7": "Opus 4.7",
    "claude-sonnet-4-5": "Sonnet 4.5",
    "claude-sonnet-4-6": "Sonnet 4.6",
  };
  const providerLabel =
    settings.activeProvider === "claude"
      ? `Claude · ${claudeModelShortName[settings.claudeModel] ?? settings.claudeModel}`
      : "Gemini · 3.1 Pro";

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
