/**
 * RegenCompareBar.tsx
 * Regenerate 후보 풀 캐러셀 UI (UI_SPEC §6.8)
 *
 * - ◀ ▶ 화살표로 후보 전환
 * - 키보드 ←/→ 전환, Enter 선택, ESC 닫기
 * - "이 답변 선택" 클릭 → POST /scene/turn/regenerate/select
 */

import { useEffect } from "react";
import { ChevronLeft, ChevronRight, Check, X } from "lucide-react";
import type { RegenCandidate } from "../hooks/useRegenCandidates";

interface RegenCompareBarProps {
  candidates: RegenCandidate[];
  activeIndex: number;
  isGenerating: boolean;
  onChangeIndex: (i: number) => void;
  onSelect: (candidateId: number) => void;
  onClose: () => void;
}

export default function RegenCompareBar({
  candidates,
  activeIndex,
  isGenerating,
  onChangeIndex,
  onSelect,
  onClose,
}: RegenCompareBarProps) {
  const total = candidates.length;
  const active = candidates[activeIndex] ?? null;

  // 키보드 단축키
  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      if (e.code === "ArrowLeft") {
        e.preventDefault();
        onChangeIndex(Math.max(0, activeIndex - 1));
      } else if (e.code === "ArrowRight") {
        e.preventDefault();
        onChangeIndex(Math.min(total - 1, activeIndex + 1));
      } else if (e.code === "Enter" && active) {
        e.preventDefault();
        onSelect(active.candidateId);
      } else if (e.code === "Escape") {
        e.preventDefault();
        onClose();
      }
    };

    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [activeIndex, total, active, onChangeIndex, onSelect, onClose]);

  if (total === 0 && !isGenerating) return null;

  return (
    <div className="frost-card rounded-[22px] overflow-hidden">
      {/* 헤더 행 */}
      <div className="flex items-center justify-between px-5 py-3 border-b border-black/5">
        <span className="text-[13px] font-medium text-[#3e3e3e]">
          답변 비교{" "}
          <span className="text-[#007aff]">
            {activeIndex + 1} / {total || "…"}
          </span>
          {isGenerating && (
            <span className="ml-2 text-[11px] text-[#636363] animate-pulse">
              생성 중…
            </span>
          )}
        </span>
        <button
          onClick={onClose}
          aria-label="닫기"
          className="h-7 w-7 rounded-full hover:bg-black/5 flex items-center justify-center
                     transition-colors"
        >
          <X className="h-4 w-4 text-[#636363]" />
        </button>
      </div>

      {/* 본문 (캐러셀) */}
      <div className="relative px-5 py-4 min-h-[120px]">
        {/* 이전 버튼 */}
        {total > 1 && (
          <button
            onClick={() => onChangeIndex(Math.max(0, activeIndex - 1))}
            disabled={activeIndex === 0}
            aria-label="이전 후보"
            className="absolute left-2 top-1/2 -translate-y-1/2 h-8 w-8 rounded-full
                       bg-white/80 border border-black/5 flex items-center justify-center
                       disabled:opacity-30 hover:bg-white transition-all"
          >
            <ChevronLeft className="h-4 w-4 text-[#3e3e3e]" />
          </button>
        )}

        {/* 후보 본문 */}
        <div className="mx-8">
          {active ? (
            <>
              {/* 이미지 */}
              {active.images.length > 0 && (
                <div className="mb-3 space-y-2">
                  {active.images.map((img) => (
                    <div
                      key={img.placeholderIndex}
                      className="rounded-[16px] overflow-hidden"
                    >
                      <img
                        src={img.url}
                        alt={`후보 이미지 ${img.placeholderIndex}`}
                        className="w-full object-cover aspect-video"
                      />
                    </div>
                  ))}
                </div>
              )}

              {/* 텍스트 */}
              <p className="text-[15px] leading-[1.8] text-[#3e3e3e] whitespace-pre-wrap">
                {active.text || (isGenerating ? "…" : "")}
              </p>
            </>
          ) : (
            <div className="flex items-center justify-center h-20">
              <span className="text-[13px] text-[#636363] animate-pulse">생성 중…</span>
            </div>
          )}
        </div>

        {/* 다음 버튼 */}
        {total > 1 && (
          <button
            onClick={() => onChangeIndex(Math.min(total - 1, activeIndex + 1))}
            disabled={activeIndex === total - 1}
            aria-label="다음 후보"
            className="absolute right-2 top-1/2 -translate-y-1/2 h-8 w-8 rounded-full
                       bg-white/80 border border-black/5 flex items-center justify-center
                       disabled:opacity-30 hover:bg-white transition-all"
          >
            <ChevronRight className="h-4 w-4 text-[#3e3e3e]" />
          </button>
        )}
      </div>

      {/* 푸터 — 선택 버튼 */}
      <div className="px-5 pb-4 flex justify-center">
        <button
          onClick={() => active && onSelect(active.candidateId)}
          disabled={!active || isGenerating}
          className="pill-primary flex items-center gap-2"
        >
          <Check className="h-4 w-4" />
          이 답변 선택
        </button>
      </div>
    </div>
  );
}
