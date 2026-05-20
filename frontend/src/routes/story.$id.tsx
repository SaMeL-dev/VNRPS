/**
 * routes/story.$id.tsx
 * UI_SPEC §4.2·§5.2 — `/story/:id` 라우트
 * 스토리 상세 화면. 9단계 본격 구현 예정.
 *
 * 현재: placeholder (스토리 ID 표시 + 플레이 진입 CTA)
 */

import { createFileRoute, Link } from "@tanstack/react-router";
import { getStoryById } from "../data/stories";

export const Route = createFileRoute("/story/$id")({
  component: StoryDetail,
});

function StoryDetail() {
  const { id } = Route.useParams();
  const story = getStoryById(id);

  return (
    <div
      className="min-h-screen"
      style={{ backgroundColor: "var(--color-sky-canvas)" }}
    >
      {/* SiteHeader는 __root.tsx에 글로벌 마운트 (UI_SPEC §6.1) */}

      {/* 상세 placeholder — 9단계에서 UI_SPEC §5.2 상세 구현 */}
      <div className="flex min-h-[calc(100vh-80px)] items-center justify-center px-6">
        <div className="text-center space-y-4">
          <h1
            className="text-2xl font-medium tracking-tight"
            style={{
              fontFamily: "var(--font-display)",
              color: "var(--color-ink)",
            }}
          >
            {story?.title ?? id}
          </h1>

          {story?.description && (
            <p className="text-sm max-w-md" style={{ color: "var(--color-ash)" }}>
              {story.description}
            </p>
          )}

          <p className="text-xs" style={{ color: "var(--color-ash)" }}>
            스토리 상세 화면은 9단계에서 구현됩니다.
          </p>

          <div className="flex gap-3 justify-center">
            <Link
              to="/"
              className="chip"
              style={{ fontFamily: "var(--font-sans)" }}
            >
              홈으로
            </Link>
            <Link
              to="/play/$id"
              params={{ id }}
              className="pill-primary inline-flex"
              style={{ fontFamily: "var(--font-sans)" }}
            >
              지금 플레이
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
