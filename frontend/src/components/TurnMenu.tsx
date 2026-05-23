/**
 * TurnMenu.tsx
 * 각 TurnBlock의 ⋯ 메뉴 (UI_SPEC §6.7)
 *
 * Radix DropdownMenu (@radix-ui/react-dropdown-menu ^2.1.16) 기반.
 * 외부 클릭 감지·ESC 닫기·포커스 관리는 Radix 기본 동작 사용.
 *
 * 마지막 LLM 응답 턴: Regenerate / 수정 / 삭제 / 분기
 * 그 외 턴: 수정 / 삭제 / 분기
 */

import * as DropdownMenu from "@radix-ui/react-dropdown-menu";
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
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger asChild>
        <button
          aria-label="턴 메뉴"
          className="h-8 w-8 rounded-full bg-white/70 flex items-center justify-center
                     opacity-0 group-hover:opacity-100 focus:opacity-100
                     transition-opacity hover:bg-white border border-black/5
                     data-[state=open]:opacity-100"
        >
          <MoreHorizontal className="h-4 w-4 text-[#636363]" />
        </button>
      </DropdownMenu.Trigger>

      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="end"
          sideOffset={4}
          className="z-50 frost-card rounded-[16px] min-w-[144px] py-1 shadow-md
                     data-[state=open]:animate-in data-[state=closed]:animate-out
                     data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0
                     data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95
                     data-[side=bottom]:slide-in-from-top-2 data-[side=top]:slide-in-from-bottom-2"
        >
          {isLastLlmTurn && onRegenerate && (
            <DropdownMenu.Item
              onSelect={onRegenerate}
              className="flex items-center gap-2 px-3 py-2 text-[13px] cursor-pointer
                         text-[#3e3e3e] hover:bg-black/5 transition-colors outline-none
                         data-[highlighted]:bg-black/5"
            >
              <RefreshCw className="h-4 w-4 text-[#636363]" />
              답변 재생성
            </DropdownMenu.Item>
          )}

          <DropdownMenu.Item
            onSelect={onEdit}
            className="flex items-center gap-2 px-3 py-2 text-[13px] cursor-pointer
                       text-[#3e3e3e] hover:bg-black/5 transition-colors outline-none
                       data-[highlighted]:bg-black/5"
          >
            <Pencil className="h-4 w-4 text-[#636363]" />
            수정
          </DropdownMenu.Item>

          <DropdownMenu.Item
            onSelect={onDelete}
            className="flex items-center gap-2 px-3 py-2 text-[13px] cursor-pointer
                       text-red-500 hover:bg-black/5 transition-colors outline-none
                       data-[highlighted]:bg-black/5"
          >
            <Trash2 className="h-4 w-4 text-red-500" />
            삭제
          </DropdownMenu.Item>

          <DropdownMenu.Item
            onSelect={onBranch}
            className="flex items-center gap-2 px-3 py-2 text-[13px] cursor-pointer
                       text-[#3e3e3e] hover:bg-black/5 transition-colors outline-none
                       data-[highlighted]:bg-black/5"
          >
            <GitBranch className="h-4 w-4 text-[#636363]" />
            분기
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}
