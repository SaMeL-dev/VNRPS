/**
 * SessionSidebar.tsx
 * UI_SPEC §6.2 — 사용자의 진행 중인 RP 세션 목록. 좌측 고정, 접이식
 *
 * A안 접힘 모드 (Dispatch phase-9b 결정):
 *   - 접힘 시 사이드바 본체 전체 hidden (w-0 p-0)
 *   - center-edge 토글 버튼만 fixed 포지셔닝으로 잔존 (화면 공간 100% 회수)
 *   - collapsed 상태는 SidebarContext로 글로벌 공유 → __root.tsx 패딩 동기화
 *
 * 11단계-A API 결합:
 *   - mockSessions.ts → GET /sessions 실제 API 결합
 *   - sessions prop 제거, 내부에서 직접 fetch
 *   - + 새 세션 버튼 → POST /sessions + /play 이동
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

import { useEffect, useState, useCallback } from "react";
import { Link, useRouter, useRouterState } from "@tanstack/react-router";
import { PanelLeftOpen, PanelLeftClose, Plus, Compass, Heart } from "lucide-react";
import { useSidebar } from "../contexts/SidebarContext";
import { useSettings } from "../contexts/SettingsContext";
import { useGauge } from "../contexts/GaugeContext";
import GaugePanel from "./GaugePanel";
import type { SessionItem } from "../data/mockSessions";

// ---- SessionItem 변환 헬퍼 (API 응답 → SessionItem) ----

interface ApiSession {
  session_id: string;
  story_id: string;
  title: string;
  thumbnail_url: string;
  last_played_at: string;
  turn_count: number;
}

function relativeTime(isoStr: string | null): string {
  if (!isoStr) return "";
  const diff = Date.now() - new Date(isoStr).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "방금 전";
  if (mins < 60) return `${mins}분 전`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}시간 전`;
  const days = Math.floor(hours / 24);
  return `${days}일 전`;
}

function apiSessionToItem(api: ApiSession): SessionItem {
  return {
    id: api.session_id,
    storyId: api.story_id,
    title: api.title,
    subtitle: `턴 ${api.turn_count}`,
    cover: api.thumbnail_url || undefined,
    updatedAt: relativeTime(api.last_played_at),
  };
}

// ---- Props (UI_SPEC §6.2 SessionSidebarProps — sessions prop은 optional fallback) ----

export interface SessionSidebarProps {
  /** 더 이상 필수 아님. API 결합 후 내부 fetch. 하위 호환용 optional 유지 */
  sessions?: SessionItem[];
  defaultCollapsed?: boolean;
  storageKey?: string;          // 기본 "vnrps.sidebar.collapsed" (SidebarContext 내부 관리)
  onNewSession?: () => void;
}

// ---- 컴포넌트 ----

export default function SessionSidebar({ onNewSession }: SessionSidebarProps) {
  // collapsed 상태: SidebarContext에서 글로벌 공유 (A안)
  const { collapsed, toggle } = useSidebar();
  const { settings, setSession } = useSettings();
  const router = useRouter();

  // /play/:id 라우트 여부 판단 — GaugePanel 조건부 렌더 (UI_SPEC §6.15)
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const isPlayRoute = pathname.startsWith("/play/");

  // GaugePanel 초기 로드 (play 진입 시)
  const { loadFromRelations } = useGauge();

  // GaugePanel popover (접힘 모드에서 아이콘 클릭 시)
  const [gaugePopoverOpen, setGaugePopoverOpen] = useState(false);

  // 세션 목록 상태 (API 결합)
  const [sessions, setSessions] = useState<SessionItem[]>([]);
  const [loading, setLoading] = useState(true);

  // ---- GaugePanel 초기 로드: /play/:id 진입 시 관계 계층 gauge_state 조회 ----
  useEffect(() => {
    if (isPlayRoute) {
      void loadFromRelations(settings.sessionId, settings.storyId, settings.userId);
    }
  }, [isPlayRoute, settings.sessionId, settings.storyId, settings.userId, loadFromRelations]);

  // ---- GET /sessions ----
  // 의존성: settings.userId만 (settings.sessionId 제거 — 세션 전환 시 불필요한 re-fetch 방지)
  // 신규 세션 생성 후 refetch는 handleNewSession에서 명시적 fetchSessions() 직접 호출
  const fetchSessions = useCallback(() => {
    setLoading(true);
    fetch("/sessions?sort=last_played", {
      headers: { "X-User-Id": settings.userId },
    })
      .then((res) => {
        if (!res.ok) throw new Error(`GET /sessions 실패: ${res.status}`);
        return res.json() as Promise<{ total: number; sessions: ApiSession[] }>;
      })
      .then((data) => {
        setSessions(data.sessions.map(apiSessionToItem));
      })
      .catch((err) => {
        console.warn("[SessionSidebar] GET /sessions 실패:", err);
        // 에러 시 빈 목록 유지 (빈 상태 메시지 표시)
        setSessions([]);
      })
      .finally(() => setLoading(false));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settings.userId]);

  useEffect(() => {
    fetchSessions();
  }, [fetchSessions]);

  // ---- + 새 세션 클릭 (SPEC S-18, API_SPEC §5.19) ----
  const handleNewSession = useCallback(async () => {
    if (onNewSession) {
      onNewSession();
      return;
    }

    try {
      const res = await fetch("/sessions", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-User-Id": settings.userId,
        },
        body: JSON.stringify({ story_id: settings.storyId }),
      });

      if (!res.ok) {
        console.error("[SessionSidebar] POST /sessions 실패:", res.status);
        return;
      }

      const data = await res.json() as { session_id: string; story_id: string };

      // 세션 전환 (localStorage 영속화 포함 — SettingsContext.setSession 내부에서 처리)
      setSession(data.story_id, data.session_id, settings.userId);

      // sessions_index.json 갱신 완료를 기다린 후 목록 refetch (증상 3 수정)
      // POST /sessions 응답 직후 인덱스 갱신은 동기이므로 await 직후 바로 fetch 가능.
      // 단 네트워크 왕복 및 파일 atomic write 마진으로 100ms 대기.
      setTimeout(() => {
        fetchSessions();
      }, 100);

      await router.navigate({ to: "/play/$id", params: { id: data.story_id } });
    } catch (err) {
      console.error("[SessionSidebar] POST /sessions 네트워크 오류:", err);
    }
  }, [onNewSession, settings.userId, settings.storyId, setSession, fetchSessions, router]);

  // ---- 세션 아이템 클릭 → 세션 전환 ----
  const handleSessionClick = (s: SessionItem) => {
    setSession(s.storyId, s.id, settings.userId);
  };

  // ---- 접힘 시 A안: 토글 버튼 + (play 라우트면) GaugePanel 아이콘 fixed floating ----
  if (collapsed) {
    return (
      <>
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

        {/* 접힘 + play 라우트: GaugePanel 아이콘 + popover (UI_SPEC §6.15) */}
        {isPlayRoute && (
          <div className="fixed top-[calc(50%+40px)] left-0 z-50 hidden md:flex">
            <button
              onClick={() => setGaugePopoverOpen((v) => !v)}
              className="h-8 w-8 rounded-full bg-white shadow-md border border-black/5
                         flex items-center justify-center hover:bg-white/90 transition-colors"
              aria-label="게이지 패널 열기"
              aria-expanded={gaugePopoverOpen}
            >
              <Heart className="h-4 w-4" style={{ color: "var(--accent-affection)" }} />
            </button>

            {/* Popover 패널 */}
            {gaugePopoverOpen && (
              <>
                {/* 외부 클릭 닫기 오버레이 */}
                <div
                  className="fixed inset-0 z-40"
                  onClick={() => setGaugePopoverOpen(false)}
                  aria-hidden="true"
                />
                <div
                  className="absolute left-9 top-0 z-50 frost-card shadow-md min-w-[220px]"
                  style={{ borderRadius: 16 }}
                >
                  <GaugePanel collapsed={false} />
                </div>
              </>
            )}
          </div>
        )}
      </>
    );
  }

  // ---- 펼침 상태: 기존 사이드바 전체 렌더 ----
  return (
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
            onClick={() => void handleNewSession()}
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
          {loading ? (
            <p
              className="px-2 py-4 text-[13px] text-center"
              style={{ color: "var(--color-ash)" }}
            >
              불러오는 중...
            </p>
          ) : sessions.length === 0 ? (
            /* Empty state (UI_SPEC §6.2 §8.4) */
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
                onClick={() => handleSessionClick(s)}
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

        {/* ---- GaugePanel 하단 고정 슬롯 (/play/:id 라우트에서만 렌더, UI_SPEC §6.15) ---- */}
        {isPlayRoute && (
          <div className="shrink-0 border-t border-black/5">
            <GaugePanel collapsed={false} />
          </div>
        )}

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
            펼침 시: absolute top-1/2 -right-3 -translate-y-1/2 z-10 (frost-card 기준) */}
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
