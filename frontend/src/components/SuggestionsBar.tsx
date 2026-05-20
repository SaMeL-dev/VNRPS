/**
 * SuggestionsBar.tsx
 * 추천답변 3개 chip + 토글 2개 (UI_SPEC §6.6)
 *
 * - suggestions.enabled=false → 전체 hidden
 * - 키보드 1/2/3 → 해당 후보 선택
 * - chip 클릭: autoSend=false → textarea prefill / true → 즉시 전송
 */

import { useEffect } from "react";
import { Sparkles } from "lucide-react";

interface SuggestionsBarProps {
  suggestions: string[];      // 3개 (또는 0개)
  autoSend: boolean;
  enabled: boolean;
  onSelect: (text: string) => void;
}

export default function SuggestionsBar({
  suggestions,
  autoSend: _autoSend,
  enabled,
  onSelect,
}: SuggestionsBarProps) {
  // 키보드 1/2/3 단축키
  useEffect(() => {
    if (!enabled || suggestions.length === 0) return;

    const handleKey = (e: KeyboardEvent) => {
      // 입력창 포커스 중이면 무시
      const target = e.target as HTMLElement;
      if (target.tagName === "TEXTAREA" || target.tagName === "INPUT") return;

      const index = parseInt(e.key, 10) - 1;
      if (index >= 0 && index < suggestions.length) {
        onSelect(suggestions[index]);
      }
    };

    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [enabled, suggestions, onSelect]);

  if (!enabled || suggestions.length === 0) return null;

  return (
    <div className="flex gap-2 mb-3 overflow-x-auto pb-1">
      {/* 라벨 chip */}
      <div className="chip pointer-events-none">
        <Sparkles className="h-3 w-3 text-[#007aff]" />
        <span>추천 답변</span>
      </div>

      {/* 추천답변 옵션 3개 */}
      {suggestions.map((text, i) => (
        <button
          key={i}
          className="chip whitespace-nowrap text-left"
          onClick={() => onSelect(text)}
          title={`단축키 ${i + 1}`}
          aria-label={`추천답변 ${i + 1}: ${text}`}
        >
          {/* 너무 길면 40자 절단 + ... */}
          {text.length > 40 ? `"${text.slice(0, 40)}…"` : text}
        </button>
      ))}
    </div>
  );
}
