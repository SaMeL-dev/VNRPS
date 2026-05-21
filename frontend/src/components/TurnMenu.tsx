/**
 * TurnMenu.tsx
 * 각 TurnBlock의 ⋯ 메뉴 (UI_SPEC §6.7)
 *
 * 마지막 LLM 응답 턴: Regenerate / 수정 / 삭제 / 분기
 * 그 외 턴: 수정 / 삭제 / 분기
 */

import { useState, useRef, useEffect } from "react";
import { MoreHorizontal, RefreshCw, Pencil, Trash2, GitBranch } from "lucide-react";

interface TurnMenuProps {
  turnId: number;
  role: "narration" | "character" | "user";
  /** UI_SPEC §6.7: 마지막 LLM 턴에만 Regenerate 항목 노출 */
  isLastLlmTurn: boolean;
  /** UI_SPEC §6.7 props 명세 — 현재 isLastLlmTurn과 함께 전달되는 보조 플래그 */
  isLastTurn?: boolean;
  onRegenerate?: () => void;
  onEdit: () => void;
  onDelete: () => void;
  onBranch: () => void;
}

export default function TurnMenu({
  turnId: _turnId,
  role: _role,
  isLastLlmTurn,
  isLastTurn: _isLastTurn,
  onRegenerate,
  onEdit,
  onDelete,
  onBranch,
}: TurnMenuProps) {
  const [open, setOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  // 외부 클릭 시 닫기
  useEffect(() => {
    if (!open) return;

    const handleClickOutside = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };

    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, [open]);

  // ESC 키 닫기
  useEffect(() => {
    if (!open) return;
    const handleKey = (e: KeyboardEvent) => {
      if (e.code === "Escape") setOpen(false);
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [open]);

  return (
    <div className="relative" ref={menuRef}>
      {/* 트리거 버튼 */}
      <button
        onClick={() => setOpen((v) => !v)}
        aria-label="턴 메뉴"
        className="h-8 w-8 rounded-full bg-white/70 flex items-center justify-center
                   opacity-0 group-hover:opacity-100 focus:opacity-100
                   transition-opacity hover:bg-white border border-black/5"
      >
        <MoreHorizontal className="h-4 w-4 text-[#636363]" />
      </button>

      {/* 드롭다운 메뉴 */}
      {open && (
        <div
          className="absolute right-0 top-full mt-1 z-50 frost-card rounded-[16px]
                     min-w-[144px] py-1 shadow-md"
        >
          {isLastLlmTurn && onRegenerate && (
            <MenuButton
              icon={<RefreshCw className="h-4 w-4" />}
              label="답변 재생성"
              onClick={() => {
                onRegenerate();
                setOpen(false);
              }}
            />
          )}
          <MenuButton
            icon={<Pencil className="h-4 w-4" />}
            label="수정"
            onClick={() => {
              onEdit();
              setOpen(false);
            }}
          />
          <MenuButton
            icon={<Trash2 className="h-4 w-4 text-red-500" />}
            label="삭제"
            labelClass="text-red-500"
            onClick={() => {
              onDelete();
              setOpen(false);
            }}
          />
          <MenuButton
            icon={<GitBranch className="h-4 w-4" />}
            label="분기"
            onClick={() => {
              onBranch();
              setOpen(false);
            }}
          />
        </div>
      )}
    </div>
  );
}

// ---- 메뉴 아이템 컴포넌트 ----

function MenuButton({
  icon,
  label,
  labelClass = "",
  onClick,
}: {
  icon: React.ReactNode;
  label: string;
  labelClass?: string;
  onClick: () => void;
}) {
  return (
    <button
      onClick={onClick}
      className="w-full flex items-center gap-2 px-3 py-2 text-[13px] hover:bg-black/5
                 transition-colors text-left"
    >
      <span className="text-[#636363]">{icon}</span>
      <span className={labelClass || "text-[#3e3e3e]"}>{label}</span>
    </button>
  );
}
