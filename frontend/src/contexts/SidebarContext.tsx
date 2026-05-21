/**
 * SidebarContext.tsx
 * SessionSidebar 접힘/펼침 상태를 글로벌 공유.
 * __root.tsx에서 SidebarProvider를 마운트하고, SessionSidebar + 컨텐츠 영역 패딩이 동기화.
 *
 * storageKey: "vnrps.sidebar.collapsed" (UI_SPEC §6.2 center-edge collapse toggle)
 */

import {
  createContext,
  useContext,
  useState,
  useCallback,
  type ReactNode,
} from "react";

// ---- 타입 ----

export interface SidebarContextValue {
  collapsed: boolean;
  toggle: () => void;
}

// ---- Context ----

export const SidebarContext = createContext<SidebarContextValue>({
  collapsed: false,
  toggle: () => {},
});

// ---- Provider ----

const STORAGE_KEY = "vnrps.sidebar.collapsed";

function readStoredCollapsed(defaultValue: boolean): boolean {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored !== null) return stored === "true";
  } catch {
    // localStorage 접근 실패 시 기본값 사용
  }
  return defaultValue;
}

interface SidebarProviderProps {
  children: ReactNode;
  defaultCollapsed?: boolean;
}

export function SidebarProvider({
  children,
  defaultCollapsed = false,
}: SidebarProviderProps) {
  const [collapsed, setCollapsed] = useState<boolean>(() =>
    readStoredCollapsed(defaultCollapsed)
  );

  const toggle = useCallback(() => {
    setCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem(STORAGE_KEY, String(next));
      } catch {
        // 무시
      }
      return next;
    });
  }, []);

  return (
    <SidebarContext.Provider value={{ collapsed, toggle }}>
      {children}
    </SidebarContext.Provider>
  );
}

// ---- 편의 훅 ----

export function useSidebar(): SidebarContextValue {
  return useContext(SidebarContext);
}
