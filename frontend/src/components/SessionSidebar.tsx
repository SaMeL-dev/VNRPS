/**
 * SessionSidebar.tsx
 * UI_SPEC §6.2 — 사용자의 진행 중인 RP 세션 목록. 좌측 고정, 접이식
 *
 * 구조 (위에서 아래로):
 *   [+ 새 세션] pill-primary
 *   [최근 세션] 헤더 (접힘 시 hidden)
 *   세션 아이템 목록 (Link to /play/:storyId)
 *   [새 스토리 탐색] 푸터
 *   center-edge collapse toggle (우측 -3px floating, 사멜 변형)
 *
 * z-index: z-40
 * 모바일(<768px): hidden md:flex
 */

import { useState } from "react";
import { Link } from "@tanstack/react-router";
import { PanelLeftOpen, PanelLeftClose, Plus, Compass } from "lucide-react";
import type { SessionItem } from "../data/mockSessions";

// ---- Props ----

export interface SessionSidebarProps {
  sessions: SessionItem[];
  defaultCollapsed?: boolean;
  storageKey?: string;          // 기본 "vnrps.sidebar.collapsed"
  onNewSession?: () => void;
}

// ---- 컴포넌트 ----

export default function SessionSidebar({
  sessions,
  defaultCollapsed = false,
  storageKey = "vnrps.sidebar.collapsed",
  onNewSession,
}: SessionSidebarProps) {
  // collapsed 상태: localStorage에서 초기값 읽기 (UI_SPEC §6.2 center-edge collapse toggle)
  const [collapsed, setCollapsed] = useState<boolean>(() => {
    try {
      const stored = localStorage.getItem(storageKey);
      if (stored !== null) return stored === "true";
    } catch {
      // localStorage 접근 실패 시 기본값
    }
    return defaultCollapsed;
  });

  const toggleCollapsed = () => {
    const next = !collapsed;
    setCollapsed(next);
    try {
      localStorage.setItem(storageKey, String(next));
    } catch {
      // 무시
    }
  };

  // 펼침/접힘 width (UI_SPEC §6.2)
  const sidebarWidth = collapsed ? 64 : 288;

  return (
    // 컨테이너: fixed left-0 top-0 z-40 h-screen p-3 hidden md:flex flex-col (UI_SPEC §6.2)
    <div
      className="fixed left-0 top-0 z-40 h-screen p-3 hidden md:flex flex-col"
      style={{
        width: sidebarWidth,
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
          {collapsed ? (
            // 접힘: 아이콘만
            <button
              onClick={onNewSession}
              className="h-10 w-10 rounded-full flex items-center justify-center mx-auto
                         hover:bg-black/5 transition-colors"
              style={{ backgroundColor: "var(--color-portal-blue)", color: "#fff" }}
              aria-label="새 세션"
              title="새 세션"
            >
              <Plus className="h-4 w-4" />
            </button>
          ) : (
            // 펼침: 전체 폭 pill-primary 버튼
            <button
              onClick={onNewSession}
              className="pill-primary w-full flex items-center justify-center gap-2"
              style={{ fontFamily: "var(--font-sans)" }}
            >
              <Plus className="h-4 w-4" />
              <span>새 세션</span>
            </button>
          )}
        </div>

        {/* ---- [최근 세션] 헤더 (접힘 시 hidden) ---- */}
        {!collapsed && (
          <p
            className="px-4 pb-1 text-[11px] uppercase tracking-wider"
            style={{ color: "var(--color-ash)" }}
          >
            최근 세션
          </p>
        )}

        {/* ---- 세션 목록 ---- */}
        <nav className="flex-1 overflow-y-auto px-2 space-y-1">
          {sessions.length === 0 && !collapsed ? (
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
                title={collapsed ? s.title : undefined}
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

                {/* 라벨 (접힘 시 hidden) */}
                {!collapsed && (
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
                )}

                {/* unread dot (placeholder, MVP 미사용) */}
                {s.unread && !collapsed && (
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
            title={collapsed ? "새 스토리 탐색" : undefined}
          >
            <Compass
              className="h-4 w-4 shrink-0"
              style={{ color: "var(--color-portal-blue)" }}
            />
            {!collapsed && (
              <span
                className="text-[13px]"
                style={{ color: "var(--color-portal-blue)", fontFamily: "var(--font-sans)" }}
              >
                새 스토리 탐색
              </span>
            )}
          </Link>
        </div>

        {/* ---- Center-edge collapse toggle (사멜 변형, UI_SPEC §6.2) ----
            위치: absolute top-1/2 -right-3 -translate-y-1/2 z-10
            모양: h-8 w-8 rounded-full bg-white shadow-md border border-black/5 */}
        <button
          onClick={toggleCollapsed}
          className="absolute top-1/2 -right-3 -translate-y-1/2 z-10
                     h-8 w-8 rounded-full bg-white shadow-md border border-black/5
                     flex items-center justify-center hover:bg-white/90 transition-colors"
          aria-label={collapsed ? "사이드바 펼치기" : "사이드바 접기"}
        >
          {collapsed ? (
            <PanelLeftOpen className="h-4 w-4" style={{ color: "var(--color-charcoal)" }} />
          ) : (
            <PanelLeftClose className="h-4 w-4" style={{ color: "var(--color-charcoal)" }} />
          )}
        </button>
      </div>
    </div>
  );
}
