/**
 * routes/index.tsx
 * UI_SPEC §4.2 — `/` 라우트
 * 메인 화면 (UI_SPEC §5.1). 9단계 본격 구현 예정.
 *
 * 현재: placeholder (라나와 시작하기 CTA)
 */

import { createFileRoute, Link } from "@tanstack/react-router";

export const Route = createFileRoute("/")({
  component: HomePage,
});

function HomePage() {
  return (
    <div
      className="min-h-screen"
      style={{ backgroundColor: "var(--color-sky-canvas)" }}
    >
      {/* SiteHeader는 __root.tsx에 글로벌 마운트 (UI_SPEC §6.1) */}

      {/* Hero placeholder — 9단계에서 UI_SPEC §5.1 상세 구현 */}
      <div className="flex min-h-[calc(100vh-80px)] items-center justify-center px-6">
        <div className="text-center space-y-4">
          {/* 브랜드 아이콘 */}
          <div
            className="h-16 w-16 rounded-full flex items-center justify-center mx-auto text-2xl text-white"
            style={{
              backgroundColor: "var(--color-portal-blue)",
              fontFamily: "var(--font-display)",
            }}
          >
            V
          </div>

          {/* 타이틀 */}
          <h1
            className="text-2xl font-medium tracking-tight"
            style={{
              fontFamily: "var(--font-display)",
              color: "var(--color-ink)",
            }}
          >
            VNRPS
          </h1>

          <p className="text-sm" style={{ color: "var(--color-ash)" }}>
            메인 화면은 9단계에서 구현됩니다.
          </p>

          {/* CTA */}
          <Link
            to="/play/$id"
            params={{ id: "lana_default" }}
            className="pill-primary inline-flex"
            style={{ fontFamily: "var(--font-sans)" }}
          >
            라나와 시작하기
          </Link>
        </div>
      </div>
    </div>
  );
}
