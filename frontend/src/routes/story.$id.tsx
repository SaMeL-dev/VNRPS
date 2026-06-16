/**
 * routes/story.$id.tsx
 * UI_SPEC §5.2 — `/story/:id` 스토리 상세 화면
 *
 * 구성:
 *   § 5.2.3 Hero Card (bubble-card, 2열 그리드)
 *   § 5.2.4 본문 그리드 좌측 — 프롤로그 미리보기 (frost-card)
 *   § 5.2.5 본문 그리드 우측 — 대화 프로필·시작 설정·업데이트 정보·AI 설정 카드
 *   § 5.2.6 인터랙션 — "← 홈으로" / [새로 시작] / [이어하기] / [팔로우]
 *
 * MVP: stories.ts 정적 mock 사용 (API_SPEC §5.22 GET /stories는 Phase 1 후반 교체)
 * SPEC §3.1 흐름: 메인 카드 클릭 → /story/:id → [시작하기] 클릭 → /play/:id
 *
 * v0.2.x 수정:
 *   [새로 시작] POST /sessions → setSession → navigate (SessionSidebar.handleNewSession 패턴)
 *   [이어하기]  GET /sessions?story_id=&sort=last_played → 최신 세션 복원 또는 POST /sessions 폴백
 *   UI_SPEC §5.2.3 케이스 A 적용:
 *     "이어하기: 활성 세션이 있으면 /play/:id로 이동 + 활성 session_id 사용. 없으면 새 시작과 동일"
 *     "활성 세션 조회: GET /sessions 응답 중 해당 story_id의 가장 최근 last_played_at" (§5.2.7)
 */

import { useState } from "react";
import { createFileRoute, Link, useRouter } from "@tanstack/react-router";
import {
  ArrowLeft,
  Play,
  Heart,
  MessageCircle,
  Sparkles,
  ChevronRight,
  Users,
  Clock,
  BarChart3,
} from "lucide-react";
import { getStoryById } from "../data/stories";
import { useSettings } from "../contexts/SettingsContext";

export const Route = createFileRoute("/story/$id")({
  component: StoryDetail,
});

// MVP 정적 메타 (Phase 1 후반 API 교체 대상)
const MOCK_META: Record<
  string,
  {
    author: string;
    subtitle: string;
    plays: number;
    likes: number;
    version: string;
    updatedAt: string;
    changelog: string;
    prologue: string[];
    ai: { llm: string; tts: string; imageGen: string };
  }
> = {
  lana_default: {
    author: "사멜",
    subtitle: "AI 롤플레이 파트너",
    plays: 1284,
    likes: 327,
    version: "V13 · 2026.05.13",
    updatedAt: "2026.05.13",
    changelog: "분기 추가, TTS 음성 톤 조정",
    prologue: [
      "봄이 막 끝나가던 어느 오후, 당신은 오랫동안 비워두었던 원룸에 짐을 들여놓고 있었습니다. 박스 더미 사이로 낯선 목소리가 들려왔습니다.",
      "\"저기… 혹시 이사 오셨어요?\"",
      "문 앞에는 짧은 머리를 한 여자가 서 있었습니다. 손에는 이웃 환영 과자 봉투가 들려 있었고, 눈빛에는 살짝 긴장한 기색이 역력했습니다.",
      "그게 라나와의 첫 만남이었습니다.",
    ],
    ai: {
      llm: "Claude Opus 4.7",
      tts: "자동 음색 (GPT-SoVITS)",
      imageGen: "SDXL Anime (ComfyUI)",
    },
  },
};

// ---- API 응답 타입 (API_SPEC §5.19.3 + §5.18.3) ----
interface PostSessionsResponse {
  session_id: string;
  story_id: string;
  user_id: string;
  title: string;
  created_at: string;
  current_turn_id: number;
  "session.db_path": string;
}

interface GetSessionItem {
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

interface GetSessionsResponse {
  user_id: string;
  total: number;
  sessions: GetSessionItem[];
}

function StoryDetail() {
  const { id } = Route.useParams();
  const story = getStoryById(id);
  const meta = MOCK_META[id];
  const { settings, setSession } = useSettings();
  const router = useRouter();

  // 로딩 상태 (중복 클릭 방지)
  const [isStarting, setIsStarting] = useState(false);
  const [isResuming, setIsResuming] = useState(false);

  // ---- [새로 시작] — POST /sessions → setSession → navigate ----
  // SessionSidebar.handleNewSession 패턴 (SessionSidebar.tsx:137~174) 그대로 적용
  const handleNewStart = async () => {
    if (isStarting || isResuming) return;
    setIsStarting(true);
    try {
      const res = await fetch("/sessions", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-User-Id": settings.userId,
        },
        body: JSON.stringify({ story_id: id }),
      });

      if (!res.ok) {
        console.error("[StoryDetail] POST /sessions 실패:", res.status);
        return;
      }

      const data = await res.json() as PostSessionsResponse;
      // sessions_index.json 갱신 + localStorage 영속화
      setSession(data.story_id, data.session_id, settings.userId);
      await router.navigate({ to: "/play/$id", params: { id: data.story_id } });
    } catch (err) {
      console.error("[StoryDetail] POST /sessions 네트워크 오류:", err);
    } finally {
      setIsStarting(false);
    }
  };

  // ---- [이어하기] — GET /sessions → 최근 세션 복원 또는 폴백 ----
  // UI_SPEC §5.2.3 케이스 A:
  //   "활성 세션 조회: GET /sessions 응답 중 해당 story_id의 가장 최근 last_played_at" (§5.2.7)
  //   "없으면 새 시작과 동일" (새 세션 POST)
  const handleResume = async () => {
    if (isStarting || isResuming) return;
    setIsResuming(true);
    try {
      const res = await fetch(
        `/sessions?story_id=${encodeURIComponent(id)}&sort=last_played`,
        {
          headers: { "X-User-Id": settings.userId },
        }
      );

      if (res.ok) {
        const data = await res.json() as GetSessionsResponse;
        // sort=last_played 이므로 첫 번째 항목이 가장 최근 세션
        const found = data.sessions.find((s) => s.story_id === id);
        if (found) {
          setSession(found.story_id, found.session_id, settings.userId);
          await router.navigate({ to: "/play/$id", params: { id: found.story_id } });
          return;
        }
      }

      // 세션이 없거나 GET 실패 → 새로 시작 폴백 (UI_SPEC §5.2.3 "없으면 새 시작과 동일")
      const createRes = await fetch("/sessions", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-User-Id": settings.userId,
        },
        body: JSON.stringify({ story_id: id }),
      });

      if (!createRes.ok) {
        console.error("[StoryDetail] 이어하기 폴백 POST /sessions 실패:", createRes.status);
        return;
      }

      const created = await createRes.json() as PostSessionsResponse;
      setSession(created.story_id, created.session_id, settings.userId);
      await router.navigate({ to: "/play/$id", params: { id: created.story_id } });
    } catch (err) {
      console.error("[StoryDetail] 이어하기 네트워크 오류:", err);
    } finally {
      setIsResuming(false);
    }
  };

  // 스토리 없을 때 fallback
  if (!story) {
    return (
      <div
        className="min-h-screen flex items-center justify-center"
        style={{ backgroundColor: "var(--color-sky-canvas)" }}
      >
        <div className="text-center space-y-4">
          <p style={{ color: "var(--color-charcoal)" }}>
            스토리를 찾을 수 없습니다.
          </p>
          <Link to="/" className="pill-primary inline-flex">
            홈으로
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div
      className="min-h-screen"
      style={{ backgroundColor: "var(--color-sky-canvas)" }}
    >
      {/* dawn-bg 페이드 (상단 600px) */}
      <div className="dawn-bg absolute top-0 left-0 right-0 h-[600px] pointer-events-none" />

      <div className="relative px-6 pt-8 pb-24 max-w-5xl mx-auto">
        {/* ← 홈으로 (UI_SPEC §5.2.6) */}
        <Link
          to="/"
          className="inline-flex items-center gap-1.5 text-[13px] mb-8
                     transition-opacity hover:opacity-70"
          style={{ color: "var(--color-charcoal)" }}
        >
          <ArrowLeft className="h-4 w-4" />
          홈으로
        </Link>

        {/* ===== Hero Card (UI_SPEC §5.2.3) ===== */}
        <div className="bubble-card p-4 md:p-6 mb-6" style={{ borderRadius: 22 }}>
          <div className="grid md:grid-cols-[280px_1fr] gap-6 md:gap-8">
            {/* 좌: 커버 이미지 */}
            <div
              className="rounded-[22px] aspect-[3/4] shrink-0 overflow-hidden relative"
              style={{
                background: "linear-gradient(135deg, #f093fb 0%, #f5576c 100%)",
              }}
            >
              <div className="absolute inset-0 flex items-center justify-center">
                <span
                  className="text-white/50 text-[100px]"
                  style={{ fontFamily: "var(--font-display)" }}
                >
                  L
                </span>
              </div>
            </div>

            {/* 우: 메타 영역 */}
            <div className="flex flex-col">
              {/* 상단 행: 메타·제목·chip + ⋯ 버튼 */}
              <div className="flex items-start justify-between gap-4 mb-3">
                <div className="flex-1 min-w-0">
                  {/* 작가 · 부제 */}
                  <p
                    className="text-[13px] mb-1"
                    style={{ color: "var(--color-ash)" }}
                  >
                    {meta?.author ?? "작가 미상"} · {meta?.subtitle ?? ""}
                  </p>

                  {/* 제목 */}
                  <h1
                    className="text-[40px] md:text-[48px] leading-tight tracking-tight mb-3"
                    style={{
                      fontFamily: "var(--font-display)",
                      color: "var(--color-ink)",
                    }}
                  >
                    {story.title}
                  </h1>

                  {/* chip 행 (태그) */}
                  <div className="flex gap-2 flex-wrap">
                    {story.tags.map((tag) => (
                      <span key={tag} className="chip text-[11px]">
                        {tag}
                      </span>
                    ))}
                  </div>
                </div>

                {/* ⋯ 버튼 (MVP placeholder) */}
                <button
                  className="h-10 w-10 rounded-full bg-white/70 flex items-center justify-center
                             hover:bg-white transition-colors border border-black/5 shrink-0"
                  aria-label="더 보기"
                  title="더 보기 (준비 중)"
                >
                  <span className="text-[18px] leading-none" style={{ color: "var(--color-charcoal)" }}>
                    ···
                  </span>
                </button>
              </div>

              {/* 본문 설명 */}
              <p
                className="text-[15px] leading-relaxed mb-6"
                style={{ color: "var(--color-charcoal)" }}
              >
                {story.description}
              </p>

              {/* 메타 정보 (plays · likes · 댓글) */}
              <div
                className="flex gap-5 text-sm mb-6"
                style={{ color: "var(--color-ash)" }}
              >
                <span className="flex items-center gap-1.5">
                  <BarChart3 className="h-3.5 w-3.5" />
                  <span style={{ color: "var(--color-ink)" }} className="font-medium">
                    {(meta?.plays ?? 0).toLocaleString()}
                  </span>{" "}
                  plays
                </span>
                <span className="flex items-center gap-1.5">
                  <Heart className="h-3.5 w-3.5" />
                  <span style={{ color: "var(--color-ink)" }} className="font-medium">
                    {(meta?.likes ?? 0).toLocaleString()}
                  </span>{" "}
                  likes
                </span>
                <span className="flex items-center gap-1.5">
                  <MessageCircle className="h-3.5 w-3.5" />
                  <span style={{ color: "var(--color-ink)" }} className="font-medium">
                    71
                  </span>
                </span>
              </div>

              {/* pill 행: [새로 시작] / [이어하기] / [팔로우] (UI_SPEC §5.2.3) */}
              <div className="mt-auto flex gap-3 flex-wrap">
                {/* 새로 시작 → POST /sessions → setSession → navigate (API_SPEC §5.19) */}
                <button
                  className="pill-primary inline-flex items-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed"
                  onClick={handleNewStart}
                  disabled={isStarting || isResuming}
                  aria-label="새 세션 생성 후 플레이 시작"
                >
                  <Play className="h-4 w-4 fill-current" />
                  {isStarting ? "시작 중…" : "새로 시작"}
                </button>

                {/* 이어하기 — GET /sessions → 최근 세션 복원 또는 POST 폴백 (UI_SPEC §5.2.3, §5.2.7) */}
                <button
                  className="pill-ghost inline-flex items-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed"
                  onClick={handleResume}
                  disabled={isStarting || isResuming}
                  aria-label="가장 최근 세션 이어서 플레이"
                >
                  {isResuming ? "불러오는 중…" : "이어하기"}
                </button>

                {/* 팔로우 — MVP placeholder (UI_SPEC §5.2.3) */}
                <button
                  className="pill-ghost inline-flex items-center gap-2"
                  disabled
                  title="팔로우 기능은 곧 추가될 예정입니다"
                  onClick={() => {}}
                >
                  <Heart className="h-4 w-4" />
                  팔로우
                </button>
              </div>
            </div>
          </div>
        </div>

        {/* ===== 본문 그리드 (2/3 + 1/3) ===== */}
        <div className="grid md:grid-cols-3 gap-5">
          {/* 좌측 2열: 프롤로그 미리보기 (UI_SPEC §5.2.4) */}
          <div className="md:col-span-2">
            <div className="frost-card p-7" style={{ borderRadius: 22 }}>
              <h2
                className="text-2xl mb-4"
                style={{
                  fontFamily: "var(--font-display)",
                  color: "var(--color-ink)",
                }}
              >
                프롤로그 미리보기
              </h2>
              <p
                className="text-sm mb-3"
                style={{ color: "var(--color-ash)" }}
              >
                [턴 1]
              </p>
              <div className="space-y-4">
                {(meta?.prologue ?? [story.description]).map((para, i) => (
                  <p
                    key={i}
                    className="leading-[1.7]"
                    style={{ color: "var(--color-charcoal)" }}
                  >
                    {para}
                  </p>
                ))}
              </div>
            </div>
          </div>

          {/* 우측 1열: 4개 frost-card (UI_SPEC §5.2.5) */}
          <div className="space-y-5">
            {/* 1. 대화 프로필 카드 */}
            <div className="frost-card p-6" style={{ borderRadius: 22 }}>
              <h3
                className="text-sm font-semibold mb-3"
                style={{ color: "var(--color-ink)" }}
              >
                대화 프로필
              </h3>
              <button
                className="bubble-card w-full flex items-center justify-between px-4 py-3
                           hover:bg-white/50 transition-colors"
                style={{ borderRadius: 14 }}
                disabled
                title="대화 프로필 선택 (준비 중)"
              >
                <div className="flex items-center gap-2">
                  <Users className="h-4 w-4" style={{ color: "var(--color-ash)" }} />
                  <span className="text-[13px]" style={{ color: "var(--color-ink)" }}>
                    승준 (남주)
                  </span>
                </div>
                <ChevronRight className="h-4 w-4" style={{ color: "var(--color-ash)" }} />
              </button>
            </div>

            {/* 2. 시작 설정 카드 */}
            <div className="frost-card p-6" style={{ borderRadius: 22 }}>
              <h3
                className="text-sm font-semibold mb-3"
                style={{ color: "var(--color-ink)" }}
              >
                시작 설정
              </h3>
              <button
                className="bubble-card w-full flex items-center justify-between px-4 py-3
                           hover:bg-white/50 transition-colors"
                style={{ borderRadius: 14 }}
                disabled
                title="시작 시점 선택 (준비 중)"
              >
                <div className="flex items-center gap-2">
                  <Clock className="h-4 w-4" style={{ color: "var(--color-ash)" }} />
                  <span className="text-[13px]" style={{ color: "var(--color-ink)" }}>
                    기본 설정
                  </span>
                </div>
                <ChevronRight className="h-4 w-4" style={{ color: "var(--color-ash)" }} />
              </button>
            </div>

            {/* 3. 업데이트 정보 카드 */}
            <div className="frost-card p-6" style={{ borderRadius: 22 }}>
              <h3
                className="text-sm font-semibold mb-3"
                style={{ color: "var(--color-ink)" }}
              >
                업데이트 정보
              </h3>
              <p
                className="text-[13px] font-medium mb-1"
                style={{ color: "var(--color-ink)" }}
              >
                {meta?.version ?? "V1"}
              </p>
              <p className="text-[12px]" style={{ color: "var(--color-ash)" }}>
                {meta?.changelog ?? "최초 출시"}
              </p>
            </div>

            {/* 4. AI 설정 카드 (UI_SPEC §5.2.5) */}
            <div className="frost-card p-6" style={{ borderRadius: 22 }}>
              <h3
                className="text-sm font-semibold mb-3 flex items-center gap-2"
                style={{ color: "var(--color-ink)" }}
              >
                <Sparkles
                  className="h-4 w-4"
                  style={{ color: "var(--color-portal-blue)" }}
                />
                AI 설정
              </h3>
              <dl className="space-y-2">
                {[
                  { label: "LLM", value: meta?.ai.llm ?? "Claude Opus 4.7" },
                  { label: "TTS", value: meta?.ai.tts ?? "자동 음색" },
                  { label: "장면 이미지", value: meta?.ai.imageGen ?? "켜짐" },
                ].map(({ label, value }) => (
                  <div key={label} className="flex justify-between items-baseline gap-2">
                    <dt
                      className="text-[12px] shrink-0"
                      style={{ color: "var(--color-ash)" }}
                    >
                      {label}
                    </dt>
                    <dd
                      className="text-[12px] text-right"
                      style={{ color: "var(--color-charcoal)" }}
                    >
                      {value}
                    </dd>
                  </div>
                ))}
              </dl>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
