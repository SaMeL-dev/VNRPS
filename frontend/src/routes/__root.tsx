/**
 * routes/__root.tsx
 * UI_SPEC §4.1·§4.2·§4.3·§6.1 — 모든 라우트의 공통 루트 컨테이너
 *
 * 역할:
 *   - SettingsProvider 글로벌 마운트
 *   - SidebarProvider 글로벌 마운트 (collapsed 상태 공유)
 *   - SessionSidebar 글로벌 마운트 (z-40, 2-column 레이아웃 좌측)
 *   - SiteHeader 글로벌 마운트 (z-50, Play 화면 제외 — UI_SPEC §6.1 "글로벌 내비게이션 바")
 *   - 404 NotFoundComponent 제공
 *
 * SiteHeader 조건부 hidden 처리:
 *   Play 화면(/play/*)은 자체 Story Head Bar 사용 (UI_SPEC §5.3.3) → SiteHeader hidden
 *   그 외 모든 라우트(/, /story/*, 404)에서 SiteHeader 노출
 *
 * 컨텐츠 좌측 여백 동기화 (phase-9b A안):
 *   펼침: paddingLeft 288px (사이드바 본체 288px)
 *   접힘: paddingLeft 0 (사이드바 본체 hidden, floating 토글만 잔존 — 공간 점유 없음)
 *   전환: transition-[padding] duration-300 ease-out (사이드바 expand/collapse 동일 duration)
 *   모바일(<768px): 패딩 항상 0 (SessionSidebar 자체가 hidden md:flex)
 */

import { createRootRoute, Outlet, useRouterState } from "@tanstack/react-router";
import { useEffect } from "react";
import { Toaster } from "sonner";
import { SettingsProvider, useSettings } from "../contexts/SettingsContext";
import { SidebarProvider, useSidebar } from "../contexts/SidebarContext";
import { GaugeProvider } from "../contexts/GaugeContext";
import SessionSidebar from "../components/SessionSidebar";
import SiteHeader from "../components/SiteHeader";

// ---- Root Route ----

export const Route = createRootRoute({
  component: RootComponent,
  notFoundComponent: NotFoundComponent,
});

// ---- 컨텐츠 영역: useSidebar()로 패딩 동기화 ----
// SidebarProvider 내부에 있어야 useSidebar() 호출 가능

function ContentArea({ hideSiteHeader }: { hideSiteHeader: boolean }) {
  const { collapsed } = useSidebar();

  return (
    /*
     * collapsed 상태에 따라 Tailwind 클래스 전환:
     *   펼침: md:pl-[288px] → 사이드바 288px 폭과 동기화
     *   접힘: md:pl-0 → 사이드바 본체 hidden이므로 패딩 불필요
     * 모바일(<768px): md: prefix 없는 기본값은 pl-0 (항상 0)
     * transition-[padding] duration-300 ease-out — 사이드바 width 전환과 동일 duration
     */
    <div
      className={`transition-[padding] duration-300 ease-out ${
        collapsed ? "md:pl-0" : "md:pl-[288px]"
      }`}
    >
      {/* SiteHeader 글로벌 마운트 (Play 화면 제외) — UI_SPEC §6.1 */}
      {!hideSiteHeader && <SiteHeader />}
      <Outlet />
    </div>
  );
}

// ---- Settings hydration — SettingsProvider 내부에서 호출 ----
function SettingsHydrator() {
  const { hydrate, hydrated } = useSettings();
  useEffect(() => {
    if (!hydrated) void hydrate();
  }, [hydrate, hydrated]);
  return null;
}

function RootComponent() {
  // 현재 라우트 pathname 추출 — Play 화면 SiteHeader hidden 판단용
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const hideSiteHeader = pathname.startsWith("/play/");

  return (
    <SettingsProvider>
      {/* GET /settings 초기 hydration (API_SPEC §5.10.1) */}
      <SettingsHydrator />
      {/* GaugeProvider: 게이지·단계 전역 상태 (UI_SPEC §6.15, v0.1.5) */}
      <GaugeProvider>
        <SidebarProvider>
          {/* 2-column 레이아웃: SessionSidebar(fixed, z-40) + 컨텐츠 영역 (UI_SPEC §4.1) */}
          {/* API 결합 완료 (11단계-A): sessions prop 제거, 내부 GET /sessions fetch */}
          <SessionSidebar />

          {/* 우측 컨텐츠 영역: SidebarProvider 내부에서 collapsed 상태 동기화 */}
          <ContentArea hideSiteHeader={hideSiteHeader} />
        </SidebarProvider>
      </GaugeProvider>

      {/* Sonner Toast 글로벌 마운트 (z-70, UI_SPEC §4.1 + §6.14 우측 하단 Sonner 기본) */}
      <Toaster
        position="bottom-right"
        richColors
        toastOptions={{
          style: { fontFamily: "var(--font-sans)" },
        }}
      />
    </SettingsProvider>
  );
}

function NotFoundComponent() {
  return (
    <div
      className="min-h-screen flex items-center justify-center"
      style={{ backgroundColor: "var(--color-sky-canvas)" }}
    >
      <div className="text-center space-y-3">
        <p
          className="text-[15px]"
          style={{ color: "var(--color-charcoal)" }}
        >
          페이지를 찾을 수 없습니다.
        </p>
        <a
          href="/"
          className="pill-primary inline-flex"
          style={{ fontFamily: "var(--font-sans)" }}
        >
          홈으로
        </a>
      </div>
    </div>
  );
}
