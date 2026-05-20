/**
 * App.tsx
 * @tanstack/react-router 코드 기반 라우팅 + 전역 Provider 래핑
 *
 * 라우트 구조 (UI_SPEC §4.2):
 *   __root  → SettingsProvider 래핑 + Outlet
 *   /       → Home (메인 화면, 9단계 구현 예정)
 *   /play/$id → Play 화면 (8단계 구현)
 *   *       → NotFound → 홈으로 redirect
 */

import {
  createRootRoute,
  createRoute,
  createRouter,
  RouterProvider,
  Outlet,
  redirect,
} from "@tanstack/react-router";
import { SettingsProvider } from "./contexts/SettingsContext";
import Play from "./routes/play.$id";

// ---- Root Route ----
// 모든 라우트의 공통 컨테이너. SettingsProvider를 여기서 마운트.

const rootRoute = createRootRoute({
  component: function Root() {
    return (
      <SettingsProvider>
        <Outlet />
      </SettingsProvider>
    );
  },
  // 404 처리: 홈으로 리다이렉트
  notFoundComponent: function NotFound() {
    return (
      <div
        className="min-h-screen flex items-center justify-center"
        style={{ backgroundColor: "var(--color-sky-canvas)" }}
      >
        <div className="text-center space-y-3">
          <p className="text-[15px]" style={{ color: "var(--color-charcoal)" }}>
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
  },
});

// ---- Home Route (/): 메인 화면 placeholder (9단계 구현 예정) ----

const homeRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  component: function Home() {
    return (
      <div
        className="min-h-screen flex items-center justify-center"
        style={{ backgroundColor: "var(--color-sky-canvas)" }}
      >
        <div className="text-center space-y-4">
          <div
            className="h-16 w-16 rounded-full flex items-center justify-center mx-auto text-2xl text-white"
            style={{
              backgroundColor: "var(--color-portal-blue)",
              fontFamily: "var(--font-display)",
            }}
          >
            V
          </div>
          <h1
            className="text-2xl font-medium tracking-tight"
            style={{ fontFamily: "var(--font-display)", color: "var(--color-ink)" }}
          >
            VNRPS
          </h1>
          <p className="text-sm" style={{ color: "var(--color-ash)" }}>
            메인 화면은 9단계에서 구현됩니다.
          </p>
          <a
            href="/play/lana_default"
            className="pill-primary inline-flex"
            style={{ fontFamily: "var(--font-sans)" }}
          >
            라나와 시작하기
          </a>
        </div>
      </div>
    );
  },
});

// ---- Play Route (/play/$id) ----

const playRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/play/$id",
  component: Play,
});

// ---- Catch-all Route (*) → 홈으로 redirect ----

const catchAllRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "*",
  beforeLoad: () => {
    throw redirect({ to: "/" });
  },
  component: () => null,
});

// ---- 라우터 조립 ----

const routeTree = rootRoute.addChildren([homeRoute, playRoute, catchAllRoute]);

const router = createRouter({ routeTree });

// TypeScript 타입 등록 (공식 권장 패턴)
declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}

// ---- 앱 진입점 ----

export default function App() {
  return <RouterProvider router={router} />;
}
