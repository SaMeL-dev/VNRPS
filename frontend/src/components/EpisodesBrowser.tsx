/**
 * EpisodesBrowser.tsx
 * UI_SPEC §6.13 — 작품·에피소드 카드 그리드 모아보기
 *
 * 진입 경로:
 *   - Story Head Bar ⋯ 메뉴 → "에피소드 모아보기"
 *   - SiteHeader nav → "내 작품" (Should-Have)
 *   - 라우터: /episodes
 *
 * API 매핑 (API_SPEC §5.18, §5.22):
 *   - 진입 시: GET /stories → 작품 카드 목록
 *   - 작품 카드 클릭: GET /sessions?story_id=X → 에피소드 카드 목록
 *   - + 새 에피소드: POST /sessions → 신규 세션 생성 + /play 이동
 *
 * SPEC S-17, S-18
 */

import { useState, useEffect, useCallback } from "react";
import { useRouter } from "@tanstack/react-router";
import { ChevronDown, ChevronUp, Plus, BookOpen } from "lucide-react";
import EpisodeCard from "./EpisodeCard";
import { useSettings } from "../contexts/SettingsContext";

// ---- 타입 정의 (API_SPEC §5.22.3, §5.18.3 기반) ----

export interface StoryMeta {
  story_id: string;
  title: string;
  description: string;
  cover_image_url: string;
  user_session_count: number;
  user_total_turns: number;
  last_played_at: string | null;
  created_by: string;
  tags: string[];
}

export interface SessionMeta {
  session_id: string;
  story_id: string;
  title: string;
  thumbnail_path: string | null;
  thumbnail_url: string;
  created_at: string;
  last_played_at: string;
  turn_count: number;
  current_day: number;
  current_time_of_day: string;
  parent_session_id: string | null;
  branched_from_turn_id: number | null;
}

// ---- 유틸 ----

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

// ---- 컴포넌트 ----

export default function EpisodesBrowser() {
  const { settings } = useSettings();
  const router = useRouter();

  // 작품 목록 상태
  const [stories, setStories] = useState<StoryMeta[]>([]);
  const [storiesLoading, setStoriesLoading] = useState(true);
  const [storiesError, setStoriesError] = useState<string | null>(null);

  // 펼쳐진 작품 story_id
  const [expandedStory, setExpandedStory] = useState<string | null>(null);

  // 에피소드 목록 (story_id → SessionMeta[])
  const [sessionsByStory, setSessionsByStory] = useState<Record<string, SessionMeta[]>>({});
  const [sessionsLoading, setSessionsLoading] = useState<Record<string, boolean>>({});
  const [sessionsError, setSessionsError] = useState<Record<string, string>>({});

  // 새 에피소드 생성 로딩
  const [creating, setCreating] = useState(false);

  // ---- GET /stories ----
  useEffect(() => {
    let cancelled = false;
    setStoriesLoading(true);

    fetch("/stories", {
      headers: {
        "X-User-Id": settings.userId,
      },
    })
      .then((res) => {
        if (!res.ok) throw new Error(`GET /stories 실패: ${res.status}`);
        return res.json() as Promise<{ total: number; stories: StoryMeta[] }>;
      })
      .then((data) => {
        if (!cancelled) {
          setStories(data.stories);
          setStoriesError(null);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          console.error("[EpisodesBrowser] GET /stories 오류:", err);
          setStoriesError("작품 목록을 불러올 수 없어요.");
        }
      })
      .finally(() => {
        if (!cancelled) setStoriesLoading(false);
      });

    return () => { cancelled = true; };
  }, [settings.userId]);

  // ---- GET /sessions?story_id=X ----
  const loadSessions = useCallback(
    (storyId: string) => {
      if (sessionsByStory[storyId] !== undefined) return; // 이미 로드됨
      setSessionsLoading((prev) => ({ ...prev, [storyId]: true }));

      fetch(`/sessions?story_id=${encodeURIComponent(storyId)}&sort=last_played`, {
        headers: {
          "X-User-Id": settings.userId,
        },
      })
        .then((res) => {
          if (!res.ok) throw new Error(`GET /sessions 실패: ${res.status}`);
          return res.json() as Promise<{ total: number; sessions: SessionMeta[] }>;
        })
        .then((data) => {
          setSessionsByStory((prev) => ({ ...prev, [storyId]: data.sessions }));
          setSessionsError((prev) => {
            const next = { ...prev };
            delete next[storyId];
            return next;
          });
        })
        .catch((err) => {
          console.error("[EpisodesBrowser] GET /sessions 오류:", err);
          setSessionsError((prev) => ({ ...prev, [storyId]: "에피소드 목록을 불러올 수 없어요." }));
        })
        .finally(() => {
          setSessionsLoading((prev) => ({ ...prev, [storyId]: false }));
        });
    },
    [sessionsByStory, settings.userId]
  );

  // ---- 작품 카드 클릭 (펼침/접힘 토글) ----
  const handleStoryToggle = (storyId: string) => {
    if (expandedStory === storyId) {
      setExpandedStory(null);
    } else {
      setExpandedStory(storyId);
      loadSessions(storyId);
    }
  };

  // ---- + 새 에피소드 (SPEC S-18, API_SPEC §5.19) ----
  const handleNewEpisode = async (storyId: string) => {
    if (creating) return;
    setCreating(true);

    try {
      const res = await fetch("/sessions", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-User-Id": settings.userId,
        },
        body: JSON.stringify({ story_id: storyId }),
      });

      if (!res.ok) {
        const errText = await res.text();
        console.error("[EpisodesBrowser] POST /sessions 실패:", res.status, errText);
        // 에러 토스트는 추후 sonner 연동 시 추가. 현재는 콘솔 경고
        return;
      }

      const data = await res.json() as { session_id: string; story_id: string };

      // 세션 캐시 무효화 → 다음 펼침 시 재로드
      setSessionsByStory((prev) => {
        const next = { ...prev };
        delete next[storyId];
        return next;
      });

      // /play/:storyId 이동 + 세션 전환
      // X-Session-Id는 SettingsContext.setSession 경유로 헤더에 자동 부착됨
      await router.navigate({
        to: "/play/$id",
        params: { id: data.story_id },
      });
    } catch (err) {
      console.error("[EpisodesBrowser] POST /sessions 네트워크 오류:", err);
    } finally {
      setCreating(false);
    }
  };

  // ---- 에피소드 삭제 후 목록 갱신 ----
  const handleSessionDeleted = (storyId: string, deletedSessionId: string) => {
    setSessionsByStory((prev) => {
      const list = prev[storyId] ?? [];
      return { ...prev, [storyId]: list.filter((s) => s.session_id !== deletedSessionId) };
    });
  };

  // ---- 에피소드 메타 갱신 후 카드 즉시 반영 ----
  const handleSessionUpdated = (storyId: string, updated: Partial<SessionMeta> & { session_id: string }) => {
    setSessionsByStory((prev) => {
      const list = prev[storyId] ?? [];
      return {
        ...prev,
        [storyId]: list.map((s) =>
          s.session_id === updated.session_id ? { ...s, ...updated } : s
        ),
      };
    });
  };

  // ---- 렌더 ----

  if (storiesLoading) {
    return (
      <div
        className="min-h-screen flex items-center justify-center"
        style={{ backgroundColor: "var(--color-sky-canvas)" }}
      >
        <p className="text-[14px]" style={{ color: "var(--color-ash)" }}>
          불러오는 중...
        </p>
      </div>
    );
  }

  if (storiesError) {
    return (
      <div
        className="min-h-screen flex items-center justify-center"
        style={{ backgroundColor: "var(--color-sky-canvas)" }}
      >
        <p className="text-[14px]" style={{ color: "var(--color-ash)" }}>
          {storiesError}
        </p>
      </div>
    );
  }

  return (
    <div
      className="min-h-screen px-6 py-8"
      style={{ backgroundColor: "var(--color-sky-canvas)" }}
    >
      {/* 페이지 헤더 */}
      <h1
        className="text-[22px] font-semibold mb-6"
        style={{ fontFamily: "var(--font-display)", color: "var(--color-ink)" }}
      >
        내 작품
      </h1>

      {/* 작품 카드 목록 */}
      {stories.length === 0 ? (
        <div className="flex flex-col items-center justify-center py-20 gap-4">
          <BookOpen className="h-10 w-10" style={{ color: "var(--color-ash)" }} />
          <p className="text-[14px]" style={{ color: "var(--color-ash)" }}>
            아직 시작한 작품이 없어요.
          </p>
        </div>
      ) : (
        <div className="space-y-4 max-w-4xl">
          {stories.map((story) => {
            const isExpanded = expandedStory === story.story_id;
            const sessions = sessionsByStory[story.story_id] ?? [];
            const loadingEps = sessionsLoading[story.story_id] ?? false;
            const errorEps = sessionsError[story.story_id];

            return (
              <div
                key={story.story_id}
                className="frost-card overflow-hidden"
                style={{ borderRadius: 22 }}
              >
                {/* 작품 카드 헤더 (클릭으로 펼침/접힘) */}
                <button
                  onClick={() => handleStoryToggle(story.story_id)}
                  className="w-full flex items-center gap-4 p-5 hover:bg-white/40 transition-colors text-left"
                  aria-expanded={isExpanded}
                  aria-label={`${story.title} 에피소드 ${isExpanded ? "접기" : "펼치기"}`}
                >
                  {/* 작품 커버 */}
                  <div
                    className="h-14 w-14 rounded-[14px] shrink-0 overflow-hidden"
                    style={{
                      backgroundImage: `url(${story.cover_image_url})`,
                      backgroundSize: "cover",
                      backgroundPosition: "center",
                      backgroundColor: "var(--color-portal-blue)",
                    }}
                  />

                  {/* 작품 정보 */}
                  <div className="flex-1 min-w-0">
                    <p
                      className="text-[16px] font-semibold truncate"
                      style={{ color: "var(--color-ink)", fontFamily: "var(--font-display)" }}
                    >
                      {story.title}
                    </p>
                    <p
                      className="text-[12px] mt-0.5 truncate"
                      style={{ color: "var(--color-ash)" }}
                    >
                      {story.user_session_count}개 에피소드 · {story.user_total_turns}턴
                      {story.last_played_at && ` · ${relativeTime(story.last_played_at)}`}
                    </p>
                    {story.tags.length > 0 && (
                      <div className="flex gap-1 mt-1 flex-wrap">
                        {story.tags.slice(0, 3).map((tag) => (
                          <span
                            key={tag}
                            className="text-[11px] px-2 py-0.5 rounded-full bg-black/5"
                            style={{ color: "var(--color-charcoal)" }}
                          >
                            {tag}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* 펼침 아이콘 */}
                  {isExpanded ? (
                    <ChevronUp className="h-5 w-5 shrink-0" style={{ color: "var(--color-ash)" }} />
                  ) : (
                    <ChevronDown className="h-5 w-5 shrink-0" style={{ color: "var(--color-ash)" }} />
                  )}
                </button>

                {/* 에피소드 카드 그리드 (펼침 시) */}
                {isExpanded && (
                  <div className="border-t border-black/5 p-5">
                    {loadingEps ? (
                      <p className="text-[13px] text-center py-6" style={{ color: "var(--color-ash)" }}>
                        불러오는 중...
                      </p>
                    ) : errorEps ? (
                      <p className="text-[13px] text-center py-6" style={{ color: "var(--color-ash)" }}>
                        {errorEps}
                      </p>
                    ) : (
                      /* 에피소드 그리드 (UI_SPEC §6.13 구조) */
                      <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-3">
                        {/* 에피소드 카드 목록 */}
                        {sessions.length === 0 ? (
                          /* 빈 상태 (UI_SPEC §8.4) */
                          <div className="col-span-full flex flex-col items-center py-8 gap-3">
                            <p className="text-[13px]" style={{ color: "var(--color-ash)" }}>
                              에피소드가 없어요.
                            </p>
                            <button
                              onClick={() => handleNewEpisode(story.story_id)}
                              disabled={creating}
                              className="pill-primary flex items-center gap-2 text-[13px] disabled:opacity-50"
                            >
                              <Plus className="h-3.5 w-3.5" />
                              새 에피소드 시작하기
                            </button>
                          </div>
                        ) : (
                          <>
                            {sessions.map((session) => (
                              <EpisodeCard
                                key={session.session_id}
                                session={session}
                                storyId={story.story_id}
                                coverFallback={story.cover_image_url}
                                userId={settings.userId}
                                activeSessionId={settings.sessionId}
                                onDeleted={() =>
                                  handleSessionDeleted(story.story_id, session.session_id)
                                }
                                onUpdated={(updated) =>
                                  handleSessionUpdated(story.story_id, updated)
                                }
                              />
                            ))}

                            {/* + 새 에피소드 카드 */}
                            <button
                              onClick={() => handleNewEpisode(story.story_id)}
                              disabled={creating}
                              className="flex flex-col items-center justify-center gap-2
                                         h-40 rounded-[18px] border-2 border-dashed border-black/10
                                         hover:border-[var(--color-portal-blue)] hover:bg-white/40
                                         transition-colors group disabled:opacity-50"
                              aria-label="새 에피소드 시작하기"
                            >
                              <Plus
                                className="h-6 w-6 group-hover:text-[var(--color-portal-blue)] transition-colors"
                                style={{ color: "var(--color-ash)" }}
                              />
                              <span
                                className="text-[12px] group-hover:text-[var(--color-portal-blue)] transition-colors"
                                style={{ color: "var(--color-ash)" }}
                              >
                                새 에피소드
                              </span>
                            </button>
                          </>
                        )}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
