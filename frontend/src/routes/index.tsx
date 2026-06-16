/**
 * routes/index.tsx
 * UI_SPEC §5.1 — 메인 화면 (`/`)
 *
 * MVP 구현: Hero + Featured 카드 + 추천 그리드 (단일 스토리)
 */

import { createFileRoute, Link } from "@tanstack/react-router";
import { Play, Upload, MessageSquare, Volume2, Image as ImageIcon } from "lucide-react";
import { stories } from "../data/stories";

export const Route = createFileRoute("/")({
  component: HomePage,
});

const featured = stories.find((s) => s.isFeatured) ?? stories[0];

function HomePage() {
  return (
    <div
      className="min-h-screen"
      style={{ backgroundColor: "var(--color-sky-canvas)" }}
    >
      {/* ===== Hero 영역 (UI_SPEC §5.1.3) ===== */}
      <div className="relative overflow-hidden">
        <div className="dawn-bg absolute inset-0 h-[720px] pointer-events-none" />
        <div className="relative px-6 pt-24 pb-32 max-w-5xl mx-auto text-center">
          {/* 플랫폼 chip */}
          <span className="chip inline-flex mb-6">
            Generative AI Roleplaying Platform
          </span>

          {/* 메인 카피 */}
          <h1
            className="text-[56px] md:text-[80px] leading-[0.95] tracking-tight"
            style={{ fontFamily: "var(--font-display)", color: "var(--color-ink)" }}
          >
            당신이 쓴 세계가,
            <br />
            <span style={{ color: "var(--color-portal-blue)" }}>
              살아 움직입니다.
            </span>
          </h1>

          {/* 설명 */}
          <p
            className="text-[17px] max-w-xl mx-auto leading-relaxed mt-6"
            style={{ color: "var(--color-charcoal)" }}
          >
            AI가 캐릭터에 숨결을 불어넣고, 음성과 이미지로 장면을 완성합니다.
            당신의 선택이 이야기를 바꿉니다.
          </p>

          {/* CTA 버튼 행 */}
          <div className="flex justify-center gap-3 mt-8 flex-wrap">
            <Link
              to="/story/$id"
              params={{ id: "lana_default" }}
              className="pill-primary inline-flex items-center gap-2"
            >
              <Play className="h-4 w-4 fill-current" />
              지금 플레이
            </Link>
            <button
              className="pill-ghost inline-flex items-center gap-2"
              disabled
              title="준비 중"
            >
              <Upload className="h-4 w-4" />
              내 스토리 업로드
            </button>
          </div>

          {/* Feature pill row */}
          <div
            className="frost-card inline-flex items-center gap-0 p-2 mt-10"
            style={{ borderRadius: 9999 }}
          >
            <FeaturePill icon={<MessageSquare className="h-4 w-4" />} label="LLM 대화" />
            <div className="h-6 w-px bg-black/10" />
            <FeaturePill icon={<Volume2 className="h-4 w-4" />} label="음성 합성" />
            <div className="h-6 w-px bg-black/10" />
            <FeaturePill icon={<ImageIcon className="h-4 w-4" />} label="장면 이미지" />
          </div>
        </div>
      </div>

      {/* ===== Featured 섹션 (UI_SPEC §5.1.4) ===== */}
      <div className="px-6 pb-24 max-w-7xl mx-auto">
        <div className="mb-6">
          <p
            className="text-[13px] uppercase tracking-wider mb-1"
            style={{ color: "var(--color-ash)" }}
          >
            오늘의 스토리
          </p>
          <h2
            className="text-[36px] md:text-[44px] leading-tight tracking-tight"
            style={{ fontFamily: "var(--font-display)", color: "var(--color-ink)" }}
          >
            에디터의 선택
          </h2>
        </div>

        <Link
          to="/story/$id"
          params={{ id: featured.id }}
          className="bubble-card overflow-hidden p-3 group block"
          style={{ borderRadius: 22 }}
        >
          <div className="grid md:grid-cols-[1.1fr_1fr] gap-6">
            {/* 좌: 이미지 placeholder */}
            <div
              className="relative rounded-[22px] aspect-[4/3] overflow-hidden
                         transition-transform duration-300 group-hover:scale-[1.02]"
              style={{
                background: "linear-gradient(135deg, #667eea 0%, #764ba2 100%)",
              }}
            >
              <span
                className="absolute top-3 left-3 chip text-[11px]"
                style={{ background: "#000", color: "#fff" }}
              >
                FEATURED
              </span>
              <div className="absolute inset-0 flex items-center justify-center">
                <span
                  className="text-white/60 text-[72px]"
                  style={{ fontFamily: "var(--font-display)" }}
                >
                  L
                </span>
              </div>
            </div>

            {/* 우: 메타 */}
            <div className="flex flex-col justify-center py-4">
              <div className="flex gap-2 mb-3">
                {featured.tags.map((tag) => (
                  <span key={tag} className="chip text-[11px]">
                    {tag}
                  </span>
                ))}
              </div>
              <h3
                className="text-[32px] md:text-[40px] leading-tight tracking-tight mb-3"
                style={{ fontFamily: "var(--font-display)", color: "var(--color-ink)" }}
              >
                {featured.title}
              </h3>
              <p
                className="text-[15px] leading-relaxed mb-6"
                style={{ color: "var(--color-charcoal)" }}
              >
                {featured.description}
              </p>
              <div>
                <span className="pill-primary inline-flex items-center gap-2">
                  <Play className="h-4 w-4 fill-current" />
                  이어하기
                </span>
              </div>
            </div>
          </div>
        </Link>
      </div>

      {/* ===== 추천 그리드 (UI_SPEC §5.1.5) ===== */}
      <div className="px-6 pb-32 max-w-7xl mx-auto">
        <div className="flex items-center justify-between mb-6">
          <h2
            className="text-[28px] md:text-[36px] leading-tight tracking-tight"
            style={{ fontFamily: "var(--font-display)", color: "var(--color-ink)" }}
          >
            당신을 위한 추천
          </h2>
          <div className="flex gap-1">
            <span className="chip" style={{ background: "#000", color: "#fff" }}>
              추천
            </span>
            <button className="chip" disabled>신규</button>
            <button className="chip" disabled>로맨스</button>
            <button className="chip" disabled>판타지</button>
          </div>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-4 gap-5">
          {/* 라나 카드 */}
          <Link
            to="/story/$id"
            params={{ id: "lana_default" }}
            className="group"
          >
            <div
              className="aspect-[3/4] rounded-[22px] overflow-hidden relative"
              style={{
                background: "linear-gradient(135deg, #f093fb 0%, #f5576c 100%)",
              }}
            >
              <div className="absolute inset-0 flex items-center justify-center">
                <span
                  className="text-white/50 text-[80px] transition-transform duration-300
                             group-hover:scale-[1.04]"
                  style={{ fontFamily: "var(--font-display)" }}
                >
                  L
                </span>
              </div>
              <div
                className="absolute bottom-0 left-0 right-0 frost-card p-3"
                style={{ borderRadius: 18 }}
              >
                <p className="text-[11px]" style={{ color: "var(--color-ash)" }}>
                  로맨스 · 현대
                </p>
                <p
                  className="font-medium text-sm"
                  style={{ color: "var(--color-ink)" }}
                >
                  라나
                </p>
              </div>
            </div>
          </Link>

          {/* Coming soon 카드 */}
          {["준비 중 1", "준비 중 2", "준비 중 3"].map((label) => (
            <div key={label} className="opacity-40">
              <div
                className="aspect-[3/4] rounded-[22px] overflow-hidden relative"
                style={{ background: "var(--color-mist)" }}
              >
                <div className="absolute inset-0 flex items-center justify-center">
                  <span className="text-[13px]" style={{ color: "var(--color-ash)" }}>
                    Coming Soon
                  </span>
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* ===== Footer ===== */}
      <footer className="py-8 text-center">
        <p className="text-xs" style={{ color: "var(--color-ash)" }}>
          VNRPS — made with frosted dawn
        </p>
      </footer>
    </div>
  );
}

function FeaturePill({ icon, label }: { icon: React.ReactNode; label: string }) {
  return (
    <div className="flex items-center gap-2 px-4 py-1">
      <span style={{ color: "var(--color-portal-blue)" }}>{icon}</span>
      <span className="text-[13px] font-medium" style={{ color: "var(--color-ink)" }}>
        {label}
      </span>
    </div>
  );
}
