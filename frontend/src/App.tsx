/**
 * App.tsx
 * @tanstack/react-router 파일 기반 라우팅 진입점 (UI_SPEC §4.2)
 *
 * routeTree.gen.ts — vite 플러그인(tanstackRouterGenerator)이 자동 생성.
 * 수동 편집 금지.
 *
 * 라우트 구조 (UI_SPEC §4.2):
 *   __root.tsx  → SettingsProvider + SessionSidebar + Outlet
 *   index.tsx   → / (메인 화면, 9단계 구현 예정)
 *   story.$id.tsx → /story/:id (스토리 상세, 9단계)
 *   play.$id.tsx  → /play/:id (Play 화면, 8단계 구현 완료)
 *   * (404)     → __root.tsx notFoundComponent
 */

import { createRouter, RouterProvider } from "@tanstack/react-router";
import { routeTree } from "./routeTree.gen";

// 라우터 인스턴스 생성
const router = createRouter({ routeTree });

// TypeScript 타입 등록 (공식 권장 패턴)
declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}

// 앱 진입점
export default function App() {
  return <RouterProvider router={router} />;
}
