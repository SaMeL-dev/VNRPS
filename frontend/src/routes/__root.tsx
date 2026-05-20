/**
 * routes/__root.tsx
 * UI_SPEC §4.1·§4.2·§4.3·§6.1 — 모든 라우트의 공통 루트 컨테이너
 *
 * 역할:
 *   - SettingsProvider 글로벌 마운트
 *   - SessionSidebar 글로벌 마운트 (z-40, 2-column 레이아웃 좌측)
 *   - SiteHeader 글로벌 마운트 (z-50, Play 화면 제외 — UI_SPEC §6.1 "글로벌 내비게이션 바")
 *   - 404 NotFoundComponent 제공
 *
 * SiteHeader 조건부 hidden 처리:
 *   Play 화면(/play/*)은 자체 Story Head Bar 사용 (UI_SPEC §5.3.3) → SiteHeader hidden
 *   그 외 모든 라우트(/, /story/*, 404)에서 SiteHeader 노출
 */

import { createRootRoute, Outlet, useRouterState } from "@tanstack/react-router";
import { SettingsProvider } from "../contexts/SettingsContext";
import SessionSidebar from "../components/SessionSidebar";
import SiteHeader from "../components/SiteHeader";
import { mockSessions } from "../data/mockSessions";

// ---- Root Route ----

export const Route = createRootRoute({
  component: RootComponent,
  notFoundComponent: NotFoundComponent,
});

function RootComponent() {
  // 현재 라우트 pathname 추출 — Play 화면 SiteHeader hidden 판단용
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const hideSiteHeader = pathname.startsWith("/play/");

  return (
    <SettingsProvider>
      {/* 2-column 레이아웃: SessionSidebar(fixed, z-40) + 컨텐츠 영역 (UI_SPEC §4.1) */}
      <SessionSidebar sessions={mockSessions} />

      {/* 우측 컨텐츠 영역: 사이드바 너비만큼 좌측 여백 (md 이상에서만) */}
      {/* 사이드바 기본 펼침 288px → md:pl-[288px], 접힘 시 md:pl-16 (9단계 동기화) */}
      <div className="md:pl-[288px] transition-[padding] duration-300 ease-out">
        {/* SiteHeader 글로벌 마운트 (Play 화면 제외) — UI_SPEC §6.1 */}
        {!hideSiteHeader && <SiteHeader />}
        <Outlet />
      </div>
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
