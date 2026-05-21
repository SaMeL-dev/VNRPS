/**
 * SessionSidebar.tsx
 * UI_SPEC §6.2 — 사용자의 진행 중인 RP 세션 목록. 좌측 고정, 접이식
 *
 * A안 접힘 모드 (Dispatch phase-9b 결정):
 *   - 접힘 시 사이드바 본체 전체 hidden (w-0 p-0)
 *   - center-edge 토글 버튼만 fixed 포지셔닝으로 잔존 (화면 공간 100% 회수)
 *   - collapsed 상태는 SidebarContext로 글로벌 공유 → __root.tsx 패딩 동기화
 *
 * 구조 (위에서 아래로):
 *   [+ 새 세션] pill-primary
 *   [최근 세션] 헤더 (접힘 시 hidden)
 *   세션 아이템 목록 (Link to /play/:storyId)
 *   [새 스토리 탐색] 푸터
 *   center-edge collapse toggle (펼침 시: absolute -right-3; 접힘 시: fixed 잔존)
 *
 * z-index: z-40 (사이드바 본체), z-50 (접힘 시 floating 토글 — SiteHeader와 동일 레이어)
 * 모바일(<768px): hidden md:flex
 */

import { Link } from "@tanstack/react-router";
import { PanelLeftOpen, PanelLeftClose, Plus, Compass } from "lucide-react";
import { useSidebar } from "../contexts/SidebarContext";
import type { SessionItem } from "../data/mockSessions";

// ---- Props ----

export interface SessionSidebarProps {
  sessions: SessionItem[];
  defaultCollapsed?: boolean;
  storageKey?: string;          // 기본 "vnrps.sidebar.collapsed" (SidebarContext 내부 관리)
  onNewSession?: () => void;
}

// ---- 컴포넌트 ----

export default function SessionSidebar({
  sessions,
  onNewSession,
}: SessionSidebarProps) {
  // collapsed 상태: SidebarContext에서 글로벌 공유 (A안)
  const { collapsed, toggle } = useSidebar();

  // ---- 접힘 시 A안: 토글 버튼 fixed floating ----
  // 사이드바 본체가 hidden 이므로 absolute로는 렌더 불가 → fixed로 전환
  // 위치: 화면 왼쪽 가장자리 세로 중앙 (top-1/2, left-0 이동)
  if (collapsed) {
    return (
      // 접힘 A안: 사이드바 본체 완전 hidden, 토글만 fixed floating
      <button
        onClick={toggle}
        className="fixed top-1/2 left-0 -translate-y-1/2 z-50 hidden md:flex
                   h-8 w-8 rounded-full bg-white shadow-md border border-black/5
                   items-center justify-center hover:bg-white/90 transition-colors"
        aria-label="사이드바 펼치기"
      >
        <PanelLeftOpen
          className="h-4 w-4"
          style={{ color: "var(--color-charcoal)" }}
        />
      </button>
    );
  }

  // ---- 펼침 상태: 기존 사이드바 전체 렌더 ----
  return (
    // 컨테이너: fixed left-0 top-0 z-40 h-screen p-3 hidden md:flex flex-col (UI_SPEC §6.2)
    <div
      className="fixed left-0 top-0 z-40 h-screen p-3 hidden md:flex flex-col"
      style={{
        width: 288,
        transition: "width 300ms ease-out",
      }}
    >
      {/* 본체: frost-card relative flex h-full flex-col (UI_SPEC §6.2 L697)
          NOTE: overflow-hidden 금지 — center-edge 토글(-right-3)이 frost-card 외부에 떠 있어야 함 */}
      <div
        className="frost-card relative flex h-full flex-col"
        style={{ borderRadius: 22 }}
      >
        {/* ---- [+ 새 세션] 버튼 ---- */}
        <div className="p-3 shrink-0">
          <button
            onClick={onNewSession}
            className="pill-primary w-full flex items-center justify-center gap-2"
            style={{ fontFamily: "var(--font-sans)" }}
          >
            <Plus className="h-4 w-4" />
            <span>새 세션</span>
          </button>
        </div>

        {/* ---- [최근 세션] 헤더 ---- */}
        <p
          className="px-4 pb-1 text-[11px] uppercase tracking-wider"
          style={{ color: "var(--color-ash)" }}
        >
          최근 세션
        </p>

        {/* ---- 세션 목록 ---- */}
        <nav className="flex-1 overflow-y-auto px-2 space-y-1">
          {sessions.length === 0 ? (
            // Empty state (UI_SPEC §6.2)
            <p
              className="px-2 py-4 text-[13px] text-center leading-relaxed"
              style={{ color: "var(--color-ash)" }}
            >
              아직 진행 중인 세션이 없어요.{" "}
              스토리를 골라 첫 모험을 시작해보세요.
            </p>
          ) : (
            sessions.map((s) => (
              <Link
                key={s.id}
                to="/play/$id"
                params={{ id: s.storyId }}
                className="flex items-center gap-3 px-3 py-2.5 rounded-[14px]
                           hover:bg-white/70 transition-colors group"
                activeProps={{ className: "bg-white/70" }}
              >
                {/* 썸네일 */}
                <div
                  className="h-9 w-9 rounded-full shrink-0 grid place-items-center
                             text-white text-sm font-medium"
                  style={{
                    backgroundColor: "var(--color-portal-blue)",
                    fontFamily: "var(--font-display)",
                    backgroundImage: s.cover ? `url(${s.cover})` : undefined,
                    backgroundSize: "cover",
                    backgroundPosition: "center",
                  }}
                >
                  {!s.cover && s.title.charAt(0)}
                </div>

                {/* 라벨 */}
                <div className="flex-1 min-w-0">
                  <p
                    className="text-[13px] font-medium truncate"
                    style={{ color: "var(--color-ink)" }}
                  >
                    {s.title}
                  </p>
                  <p
                    className="text-[11px] truncate"
                    style={{ color: "var(--color-ash)" }}
                  >
                    {s.subtitle ? `${s.subtitle} · ` : ""}{s.updatedAt}
                  </p>
                </div>

                {/* unread dot (placeholder, MVP 미사용) */}
                {s.unread && (
                  <div
                    className="h-2 w-2 rounded-full shrink-0"
                    style={{ backgroundColor: "var(--color-portal-blue)" }}
                  />
                )}
              </Link>
            ))
          )}
        </nav>

        {/* ---- 새 스토리 탐색 푸터 ---- */}
        <div className="p-3 shrink-0 border-t border-black/5">
          <Link
            to="/"
            className="flex items-center gap-3 px-3 py-2.5 rounded-[14px]
                       hover:bg-white/70 transition-colors"
          >
            <Compass
              className="h-4 w-4 shrink-0"
              style={{ color: "var(--color-portal-blue)" }}
            />
            <span
              className="text-[13px]"
              style={{ color: "var(--color-portal-blue)", fontFamily: "var(--font-sans)" }}
            >
              새 스토리 탐색
            </span>
          </Link>
        </div>

        {/* ---- Center-edge collapse toggle (사멜 변형, UI_SPEC §6.2) ----
            펼침 시: absolute top-1/2 -right-3 -translate-y-1/2 z-10 (frost-card 기준)
            위치: absolute top-1/2 -right-3 -translate-y-1/2 z-10
            모양: h-8 w-8 rounded-full bg-white shadow-md border border-black/5 */}
        <button
          onClick={toggle}
          className="absolute top-1/2 -right-3 -translate-y-1/2 z-10
                     h-8 w-8 rounded-full bg-white shadow-md border border-black/5
                     flex items-center justify-center hover:bg-white/90 transition-colors"
          aria-label="사이드바 접기"
        >
          <PanelLeftClose
            className="h-4 w-4"
            style={{ color: "var(--color-charcoal)" }}
          />
        </button>
      </div>
    </div>
  );
}
