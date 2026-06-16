/**
 * SiteHeader.tsx
 * UI_SPEC §6.1 — 모든 페이지 상단에 고정되는 글로벌 내비게이션 바
 *
 * 구조 (좌·중·우 3분할):
 *   좌: 브랜드 로고 + VNRPS 텍스트
 *   중: nav chip (홈/탐색/랭킹/내 작품) + 외부 서비스 경고 chip (SPEC §3.1)
 *   우: 검색·알림·프로필 버튼 (MVP placeholder)
 *
 * z-index: z-50 (SessionSidebar z-40보다 위)
 *
 * 경고 chip (SPEC §3.1 에러 케이스):
 *   GET /health (API_SPEC §5.12) 30s 폴링으로 TTS/ComfyUI 다운 감지
 *   → 설정값 표시(TTS 켜짐/꺼짐)와 구분되는 황색 chip 렌더
 */

import { Link } from "@tanstack/react-router";
import { Search, Bell, User } from "lucide-react";
import { useServiceHealth } from "../hooks/useServiceHealth";
import ServiceWarningChips from "./ServiceWarningChips";

export default function SiteHeader() {
  const { warnings } = useServiceHealth();

  return (
    // 컨테이너: sticky top-0 z-50 px-6 pt-4 (UI_SPEC §6.1)
    <div className="sticky top-0 z-50 px-6 pt-4">
      <div
        className="frost-card max-w-7xl mx-auto flex items-center justify-between gap-4 px-5 py-3"
        style={{ borderRadius: 22 }}
      >
        {/* 좌: 브랜드 */}
        <Link to="/" className="flex items-center gap-2 shrink-0">
          {/* 로고: h-8 w-8 rounded-full bg-portal-blue (UI_SPEC §6.1) */}
          <div
            className="h-8 w-8 rounded-full grid place-items-center text-white text-lg"
            style={{
              backgroundColor: "var(--color-portal-blue)",
              fontFamily: "var(--font-display)",
            }}
          >
            V
          </div>
          {/* 브랜드명 */}
          <span
            className="text-xl tracking-tight"
            style={{
              fontFamily: "var(--font-display)",
              color: "var(--color-ink)",
            }}
          >
            VNRPS
          </span>
        </Link>

        {/* 중: nav chip + 경고 chip — md 이상에서만 노출 (UI_SPEC §6.1) */}
        <div className="hidden md:flex items-center gap-2 flex-wrap flex-1 min-w-0 justify-center">
          <nav className="flex items-center gap-1 shrink-0">
            {/* 홈 */}
            <Link
              to="/"
              className="chip"
              activeProps={{ style: { background: "#000", color: "#fff" } }}
            >
              홈
            </Link>
            {/* 탐색 — MVP placeholder */}
            <button className="chip" disabled title="준비 중">
              탐색
            </button>
            {/* 랭킹 — MVP placeholder */}
            <button className="chip" disabled title="준비 중">
              랭킹
            </button>
            {/* 내 작품 — SPEC S-17 진입점 (11단계-A) */}
            <Link
              to="/episodes"
              className="chip"
              activeProps={{ style: { background: "#000", color: "#fff" } }}
            >
              내 작품
            </Link>
          </nav>

          {/* 외부 서비스 경고 chip (SPEC §3.1 에러 케이스) */}
          <ServiceWarningChips warnings={warnings} />
        </div>

        {/* 우: 액션 버튼 (UI_SPEC §6.1 MVP placeholder) */}
        <div className="flex items-center gap-2 shrink-0">
          {/* 검색 */}
          <button
            className="h-9 w-9 rounded-full bg-white/70 flex items-center justify-center
                       hover:bg-white transition-colors border border-black/5"
            aria-label="검색"
            title="검색 (준비 중)"
          >
            <Search className="h-4 w-4" style={{ color: "var(--color-charcoal)" }} />
          </button>

          {/* 알림 */}
          <button
            className="h-9 w-9 rounded-full bg-white/70 flex items-center justify-center
                       hover:bg-white transition-colors border border-black/5"
            aria-label="알림"
            title="알림 (준비 중)"
          >
            <Bell className="h-4 w-4" style={{ color: "var(--color-charcoal)" }} />
          </button>

          {/* 프로필: bg-ink text-white (UI_SPEC §6.1) */}
          <button
            className="h-9 w-9 rounded-full flex items-center justify-center
                       hover:opacity-80 transition-opacity"
            style={{ backgroundColor: "var(--color-ink)", color: "#fff" }}
            aria-label="프로필"
            title="설정 (준비 중)"
          >
            <User className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  );
}
