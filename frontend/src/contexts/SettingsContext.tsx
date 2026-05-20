/**
 * SettingsContext.tsx
 * 전역 설정 상태 관리 (UI_SPEC §6.10, API_SPEC §5.x /settings)
 */

import {
  createContext,
  useContext,
  useState,
  useCallback,
  type ReactNode,
} from "react";

// ---- 타입 정의 ----

export type VoiceMode = "full" | "dialogue_only";
export type ActiveProvider = "claude" | "gemini";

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
  debug: DebugSettings;
  // 헤더 표시 식별자
  storyId: string;
  sessionId: string;
  userId: string;
}

export interface SettingsContextValue {
  settings: AppSettings;
  updateSettings: (patch: Partial<AppSettings>) => void;
  // 세션 식별자 업데이트 (Play 화면 진입 시 호출)
  setSession: (storyId: string, sessionId: string, userId?: string) => void;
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

// ---- Context ----

export const SettingsContext = createContext<SettingsContextValue>({
  settings: DEFAULT_SETTINGS,
  updateSettings: () => {},
  setSession: () => {},
});

export function SettingsProvider({ children }: { children: ReactNode }) {
  const [settings, setSettings] = useState<AppSettings>(DEFAULT_SETTINGS);

  const updateSettings = useCallback((patch: Partial<AppSettings>) => {
    setSettings((prev) => ({ ...prev, ...patch }));
  }, []);

  const setSession = useCallback(
    (storyId: string, sessionId: string, userId = "local") => {
      setSettings((prev) => ({ ...prev, storyId, sessionId, userId }));
    },
    []
  );

  return (
    <SettingsContext.Provider value={{ settings, updateSettings, setSession }}>
      {children}
    </SettingsContext.Provider>
  );
}

// 편의 훅
export function useSettings() {
  return useContext(SettingsContext);
}
