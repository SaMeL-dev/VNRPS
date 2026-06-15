/**
 * SettingsContext.tsx
 * 전역 설정 상태 관리 (UI_SPEC §6.10, API_SPEC §5.10)
 *
 * - GET /settings 로 초기 hydration (App 루트에서 호출)
 * - PATCH /settings 로 변경 전송 (debounce 500ms + optimistic update)
 * - useSettings() 훅으로 값 구독
 * - SettingsPanel만이 patch 권한 보유 (UI_SPEC §6.10)
 * - dual-auth (v0.2.16+): ClaudeAuthMode + ClaudeOAuthAccount 지원
 */

import {
  createContext,
  useContext,
  useState,
  useCallback,
  useRef,
  type ReactNode,
} from "react";

// ---- 타입 정의 ----

export type VoiceMode = "full" | "dialogue_only";
export type ActiveProvider = "claude" | "gemini";
/** Claude 모델 식별자 (v0.2.15+ — Sonnet 4.5/4.6 추가) */
export type ClaudeModelId =
  | "claude-opus-4-7"
  | "claude-sonnet-4-5"
  | "claude-sonnet-4-6";

/** Claude 인증 모드 (v0.2.16 dual-auth) */
export type ClaudeAuthMode = "api_key" | "oauth";

/**
 * OAuth 계정 UI 표현 (v0.2.16 dual-auth)
 * access_token은 UI에 노출 X — 등록 시 폼에서만 입력
 */
export interface ClaudeOAuthAccount {
  accountId: string;
  label: string;
  issuedAt: string;   // ISO datetime
  expiresAt: string;  // ISO datetime
  active: boolean;
}

export interface SuggestionsSettings {
  enabled: boolean;
  clickAutoSend: boolean;
}

export interface DebugSettings {
  enabled: boolean;
  logPrompts: boolean;
  logTokenUsage: boolean;
  exposeMaxTokens: boolean;
}

export interface AppSettings {
  voiceMode: VoiceMode;
  imageEnabled: boolean;
  suggestions: SuggestionsSettings;
  activeProvider: ActiveProvider;
  /** 활성 Claude 모델. provider=gemini 시에도 유지 (다음 Claude 전환 시 복원 기준) */
  claudeModel: ClaudeModelId;
  /** Claude 인증 모드 (v0.2.16 dual-auth) */
  claudeAuthMode: ClaudeAuthMode;
  /** 등록된 OAuth 계정 목록 (v0.2.16 dual-auth) */
  claudeOAuthAccounts: ClaudeOAuthAccount[];
  /** 현재 활성 OAuth 계정 ID. api_key 모드이거나 등록 계정 없으면 null */
  activeOAuthAccountId: string | null;
  debug: DebugSettings;
  // 헤더 표시 식별자
  storyId: string;
  sessionId: string;
  userId: string;
}

/**
 * API_SPEC §5.10.1 GET /settings 응답 구조 (필요 필드만)
 * 중첩 구조를 AppSettings로 매핑할 때 참조
 */
interface ApiSettingsResponse {
  llm: {
    active_provider: "claude" | "gemini";
    /** claude 서브 설정. model + auth 필드 포함 (v0.2.15+, v0.2.16+) */
    claude?: {
      model?: ClaudeModelId;
      /** v0.2.16 dual-auth */
      auth_mode?: ClaudeAuthMode;
      active_oauth_account_id?: string | null;
      oauth_accounts?: Array<{
        account_id: string;
        label: string;
        issued_at: string;
        expires_at: string;
        active: boolean;
      }>;
    };
  };
  /** v0.2.16: silent billing risk 경고 (ANTHROPIC_API_KEY 환경변수 감지) */
  _warnings?: {
    silent_billing_risk?: boolean;
  };
  tts: {
    voice_mode: "full" | "dialogue_only";
  };
  image: {
    enabled: boolean;
  };
  suggestions: {
    enabled: boolean;
    click_auto_send: boolean;
  };
  debug: {
    enabled: boolean;
    log_prompts: boolean;
    log_token_usage: boolean;
    expose_max_tokens: boolean;
  };
}

/**
 * PATCH /settings 요청 페이로드 (API_SPEC §5.10.2)
 * 부분 갱신, 중첩 객체 머지 형태
 */
interface ApiSettingsPatch {
  tts?: { voice_mode?: string };
  image?: { enabled?: boolean };
  suggestions?: { enabled?: boolean; click_auto_send?: boolean };
  debug?: { enabled?: boolean; log_prompts?: boolean; log_token_usage?: boolean; expose_max_tokens?: boolean };
}

export interface SettingsContextValue {
  settings: AppSettings;
  /** 낙관적 갱신 + PATCH /settings debounce 500ms (UI_SPEC §6.10) */
  patch: (delta: Partial<AppSettings>) => Promise<void>;
  updateSettings: (patch: Partial<AppSettings>) => void;
  /** 세션 식별자 업데이트 (Play 화면 진입 시 호출) */
  setSession: (storyId: string, sessionId: string, userId?: string) => void;
  /** GET /settings 로 초기 hydration */
  hydrate: () => Promise<void>;
  /** hydration 완료 여부 */
  hydrated: boolean;
  /**
   * v0.2.16 silent billing risk 경고.
   * GET /settings 응답의 _warnings.silent_billing_risk가 true일 때 활성.
   * 백엔드 미구현 시 항상 false (조건부 렌더 — 배너 미노출).
   */
  silentBillingRisk: boolean;
}

// ---- 기본값 ----

const DEFAULT_SETTINGS: AppSettings = {
  voiceMode: "dialogue_only",
  imageEnabled: true,
  suggestions: {
    enabled: true,
    clickAutoSend: false,
  },
  activeProvider: "claude",
  claudeModel: "claude-opus-4-7",
  claudeAuthMode: "api_key",
  claudeOAuthAccounts: [],
  activeOAuthAccountId: null,
  debug: {
    enabled: false,
    logPrompts: false,
    logTokenUsage: false,
    exposeMaxTokens: false,
  },
  storyId: "lana_default",
  sessionId: "default",
  userId: "local",
};

// ---- API 응답 → AppSettings 매핑 ----

function mapApiToSettings(api: ApiSettingsResponse): Partial<AppSettings> {
  // OAuth 계정 목록 변환 (api snake_case → camelCase)
  const oauthAccounts: ClaudeOAuthAccount[] =
    api.llm.claude?.oauth_accounts?.map((a) => ({
      accountId: a.account_id,
      label: a.label,
      issuedAt: a.issued_at,
      expiresAt: a.expires_at,
      active: a.active,
    })) ?? [];

  return {
    activeProvider: api.llm.active_provider,
    // claude.model 필드가 백엔드 응답에 포함된 경우만 매핑 (optional)
    ...(api.llm.claude?.model !== undefined && {
      claudeModel: api.llm.claude.model,
    }),
    // v0.2.16 dual-auth 필드 (백엔드 미구현 시 undefined → 기본값 유지)
    ...(api.llm.claude?.auth_mode !== undefined && {
      claudeAuthMode: api.llm.claude.auth_mode,
    }),
    ...(api.llm.claude?.active_oauth_account_id !== undefined && {
      activeOAuthAccountId: api.llm.claude.active_oauth_account_id,
    }),
    ...(api.llm.claude?.oauth_accounts !== undefined && {
      claudeOAuthAccounts: oauthAccounts,
    }),
    voiceMode: api.tts.voice_mode,
    imageEnabled: api.image.enabled,
    suggestions: {
      enabled: api.suggestions.enabled,
      clickAutoSend: api.suggestions.click_auto_send,
    },
    debug: {
      enabled: api.debug.enabled,
      logPrompts: api.debug.log_prompts,
      logTokenUsage: api.debug.log_token_usage,
      exposeMaxTokens: api.debug.expose_max_tokens,
    },
  };
}

// ---- AppSettings → PATCH 페이로드 매핑 ----

function mapSettingsToPatch(delta: Partial<AppSettings>): ApiSettingsPatch {
  const patch: ApiSettingsPatch = {};
  if (delta.voiceMode !== undefined) {
    patch.tts = { voice_mode: delta.voiceMode };
  }
  if (delta.imageEnabled !== undefined) {
    patch.image = { enabled: delta.imageEnabled };
  }
  if (delta.suggestions !== undefined) {
    patch.suggestions = {
      enabled: delta.suggestions.enabled,
      click_auto_send: delta.suggestions.clickAutoSend,
    };
  }
  if (delta.debug !== undefined) {
    patch.debug = {
      enabled: delta.debug.enabled,
      log_prompts: delta.debug.logPrompts,
      log_token_usage: delta.debug.logTokenUsage,
      expose_max_tokens: delta.debug.exposeMaxTokens,
    };
  }
  return patch;
}

// ---- Context ----

export const SettingsContext = createContext<SettingsContextValue>({
  settings: DEFAULT_SETTINGS,
  patch: async () => {},
  updateSettings: () => {},
  setSession: () => {},
  hydrate: async () => {},
  hydrated: false,
  silentBillingRisk: false,
});

export function SettingsProvider({ children }: { children: ReactNode }) {
  const [settings, setSettings] = useState<AppSettings>(DEFAULT_SETTINGS);
  const [hydrated, setHydrated] = useState(false);
  const [silentBillingRisk, setSilentBillingRisk] = useState(false);

  // debounce 타이머 ref
  const debounceTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  // 누적된 patch delta (debounce 기간 동안 병합)
  const pendingPatchRef = useRef<ApiSettingsPatch>({});

  // ---- 낙관적 갱신 + debounce PATCH (UI_SPEC §6.10) ----
  const patch = useCallback(async (delta: Partial<AppSettings>): Promise<void> => {
    // 낙관적 갱신 (즉시 UI 반영)
    setSettings((prev) => {
      const next = { ...prev };
      if (delta.voiceMode !== undefined) next.voiceMode = delta.voiceMode;
      if (delta.imageEnabled !== undefined) next.imageEnabled = delta.imageEnabled;
      if (delta.suggestions !== undefined) next.suggestions = { ...prev.suggestions, ...delta.suggestions };
      if (delta.debug !== undefined) next.debug = { ...prev.debug, ...delta.debug };
      if (delta.activeProvider !== undefined) next.activeProvider = delta.activeProvider;
      if (delta.claudeModel !== undefined) next.claudeModel = delta.claudeModel;
      if (delta.claudeAuthMode !== undefined) next.claudeAuthMode = delta.claudeAuthMode;
      if (delta.claudeOAuthAccounts !== undefined) next.claudeOAuthAccounts = delta.claudeOAuthAccounts;
      if (delta.activeOAuthAccountId !== undefined) next.activeOAuthAccountId = delta.activeOAuthAccountId;
      return next;
    });

    // API 페이로드 병합 (debounce 기간 동안)
    const apiPatch = mapSettingsToPatch(delta);
    pendingPatchRef.current = {
      ...pendingPatchRef.current,
      ...apiPatch,
      // 중첩 필드 병합
      tts: { ...pendingPatchRef.current.tts, ...apiPatch.tts },
      image: { ...pendingPatchRef.current.image, ...apiPatch.image },
      suggestions: { ...pendingPatchRef.current.suggestions, ...apiPatch.suggestions },
      debug: { ...pendingPatchRef.current.debug, ...apiPatch.debug },
    };

    // debounce 500ms
    if (debounceTimerRef.current) {
      clearTimeout(debounceTimerRef.current);
    }

    await new Promise<void>((resolve) => {
      debounceTimerRef.current = setTimeout(async () => {
        const body = pendingPatchRef.current;
        pendingPatchRef.current = {};

        try {
          const res = await fetch("/settings", {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          });
          if (!res.ok) {
            console.warn("[SettingsContext] PATCH /settings 실패:", res.status);
          }
        } catch (err) {
          console.warn("[SettingsContext] PATCH /settings 네트워크 오류:", err);
        }
        resolve();
      }, 500);
    });
  }, []);

  // ---- 직접 갱신 (낙관적, API 호출 없음) — Play.tsx 등에서 사용 ----
  const updateSettings = useCallback((delta: Partial<AppSettings>) => {
    setSettings((prev) => {
      const next = { ...prev };
      if (delta.voiceMode !== undefined) next.voiceMode = delta.voiceMode;
      if (delta.imageEnabled !== undefined) next.imageEnabled = delta.imageEnabled;
      if (delta.suggestions !== undefined) next.suggestions = { ...prev.suggestions, ...delta.suggestions };
      if (delta.debug !== undefined) next.debug = { ...prev.debug, ...delta.debug };
      if (delta.activeProvider !== undefined) next.activeProvider = delta.activeProvider;
      if (delta.claudeModel !== undefined) next.claudeModel = delta.claudeModel;
      if (delta.claudeAuthMode !== undefined) next.claudeAuthMode = delta.claudeAuthMode;
      if (delta.claudeOAuthAccounts !== undefined) next.claudeOAuthAccounts = delta.claudeOAuthAccounts;
      if (delta.activeOAuthAccountId !== undefined) next.activeOAuthAccountId = delta.activeOAuthAccountId;
      if (delta.storyId !== undefined) next.storyId = delta.storyId;
      if (delta.sessionId !== undefined) next.sessionId = delta.sessionId;
      if (delta.userId !== undefined) next.userId = delta.userId;
      return next;
    });
  }, []);

  const setSession = useCallback(
    (storyId: string, sessionId: string, userId = "local") => {
      setSettings((prev) => ({ ...prev, storyId, sessionId, userId }));
    },
    []
  );

  // ---- GET /settings 초기 hydration (API_SPEC §5.10.1) ----
  const hydrate = useCallback(async () => {
    try {
      const res = await fetch("/settings");
      if (!res.ok) {
        console.warn("[SettingsContext] GET /settings 실패:", res.status);
        setHydrated(true);
        return;
      }
      const data: ApiSettingsResponse = await res.json();
      const mapped = mapApiToSettings(data);
      setSettings((prev) => ({
        ...prev,
        ...mapped,
        // suggestions는 중첩 병합
        suggestions: mapped.suggestions ?? prev.suggestions,
        debug: mapped.debug ?? prev.debug,
      }));
      // v0.2.16 silent billing risk 경고
      setSilentBillingRisk(data._warnings?.silent_billing_risk === true);
    } catch (err) {
      console.warn("[SettingsContext] GET /settings 네트워크 오류:", err);
    } finally {
      setHydrated(true);
    }
  }, []);

  return (
    <SettingsContext.Provider
      value={{ settings, patch, updateSettings, setSession, hydrate, hydrated, silentBillingRisk }}
    >
      {children}
    </SettingsContext.Provider>
  );
}

// ---- 편의 훅 ----
export function useSettings() {
  return useContext(SettingsContext);
}
