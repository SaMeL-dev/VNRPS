/**
 * ConfirmDialog.tsx
 * 삭제/분기/단순 확인 다이얼로그 (UI_SPEC §6.14)
 *
 * Radix AlertDialog (@radix-ui/react-alert-dialog ^1.1.15) 기반.
 * 키보드·ARIA·focus trap은 Radix 기본 동작 사용.
 *
 * 사용처:
 *   - 턴 삭제: single / cascade 선택 → 확인
 *   - 분기: 제목 입력 + 확인
 *   - 단순 확인: destructive 또는 일반 (세션 삭제, fatal error 등)
 *
 * z-index: Radix AlertDialog 기본 Overlay z-50, Content z-50.
 * UI_SPEC §4.1 "Modal·Dialog: z-60" 기준에 맞게 CSS 변수 override 적용.
 */

import { useState, useEffect } from "react";
import * as AlertDialog from "@radix-ui/react-alert-dialog";
import * as RadixDialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";

// ---- 스타일 상수 ----

const OVERLAY_CLASS =
  "fixed inset-0 z-[60] bg-black/30 backdrop-blur-sm data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0";

const CONTENT_CLASS =
  "fixed left-1/2 top-1/2 z-[60] -translate-x-1/2 -translate-y-1/2 " +
  "frost-card w-full max-w-sm mx-6 rounded-[22px] shadow-xl outline-none " +
  "data-[state=open]:animate-in data-[state=closed]:animate-out " +
  "data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0 " +
  "data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95 " +
  "data-[state=closed]:slide-out-to-left-1/2 data-[state=closed]:slide-out-to-top-[48%] " +
  "data-[state=open]:slide-in-from-left-1/2 data-[state=open]:slide-in-from-top-[48%]";

// ---- 1. 단순 확인 다이얼로그 (AlertDialog 기반) ----

export interface SimpleConfirmDialogProps {
  open: boolean;
  onClose: () => void;
  title: string;
  description: string;
  confirmLabel?: string;
  destructive?: boolean;
  onConfirm: () => void;
}

export function SimpleConfirmDialog({
  open,
  onClose,
  title,
  description,
  confirmLabel = "확인",
  destructive = false,
  onConfirm,
}: SimpleConfirmDialogProps) {
  const confirmBtnClass = destructive
    ? "px-5 py-2.5 rounded-full text-[13px] font-medium text-white transition-colors bg-red-500 hover:bg-red-600"
    : "pill-primary";

  return (
    <AlertDialog.Root open={open} onOpenChange={(v) => { if (!v) onClose(); }}>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className={OVERLAY_CLASS} />
        <AlertDialog.Content className={CONTENT_CLASS}>
          <div className="px-6 pt-6 pb-3">
            <AlertDialog.Title className="text-[16px] font-semibold text-[#000000] leading-snug">
              {title}
            </AlertDialog.Title>
            <AlertDialog.Description className="mt-1.5 text-[13px] text-[#636363] leading-relaxed whitespace-pre-wrap">
              {description}
            </AlertDialog.Description>
          </div>

          <div className="flex items-center justify-between px-6 pb-5 pt-2">
            <AlertDialog.Cancel asChild>
              <button
                onClick={onClose}
                className="px-5 py-2.5 rounded-full text-[13px] font-medium
                           text-[#3e3e3e] hover:bg-black/5 transition-colors border border-black/10"
              >
                취소
              </button>
            </AlertDialog.Cancel>
            <AlertDialog.Action asChild>
              <button
                onClick={onConfirm}
                className={confirmBtnClass}
              >
                {confirmLabel}
              </button>
            </AlertDialog.Action>
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}

// ---- 2. 턴 삭제 다이얼로그 (Radix Dialog 기반 — cascade 버튼 별도 처리) ----
// AlertDialog는 Action/Cancel 2가지만 지원하므로 cascade 옵션 포함 시 RadixDialog 사용

export interface TurnDeleteDialogProps {
  open: boolean;
  onClose: () => void;
  turnId: number;
  /** 첫 번째 턴이면 cascade 시 "세션 전체 초기화" 강조 (API_SPEC §5.16.5, S-12) */
  isFirstTurn: boolean;
  onConfirm: (mode: "single" | "cascade") => void;
}

export function TurnDeleteDialog({
  open,
  onClose,
  turnId: _turnId,
  isFirstTurn,
  onConfirm,
}: TurnDeleteDialogProps) {
  const cascadeWarning = isFirstTurn
    ? "첫 번째 턴입니다. cascade 삭제 시 세션 전체가 초기화됩니다."
    : "이후 모든 턴이 함께 삭제됩니다.";

  return (
    <RadixDialog.Root open={open} onOpenChange={(v) => { if (!v) onClose(); }}>
      <RadixDialog.Portal>
        <RadixDialog.Overlay className={OVERLAY_CLASS} />
        <RadixDialog.Content
          className={CONTENT_CLASS}
          aria-describedby="turn-delete-description"
        >
          {/* 닫기 버튼 */}
          <RadixDialog.Close asChild>
            <button
              onClick={onClose}
              aria-label="닫기"
              className="absolute right-4 top-4 h-7 w-7 rounded-full hover:bg-black/5
                         flex items-center justify-center transition-colors"
            >
              <X className="h-4 w-4 text-[#636363]" />
            </button>
          </RadixDialog.Close>

          <div className="px-6 pt-6 pb-3">
            <RadixDialog.Title className="text-[16px] font-semibold text-[#000000] leading-snug pr-8">
              이 턴을 삭제할까요?
            </RadixDialog.Title>
            <p id="turn-delete-description" className="mt-1.5 text-[13px] text-[#636363] leading-relaxed">
              이후 턴은 유지됩니다.
            </p>
          </div>

          {/* cascade 옵션 */}
          <div className="px-6 pb-3">
            <div className="mt-3 rounded-[16px] bg-red-50 border border-red-200 p-4">
              <p className="text-[13px] font-medium text-red-700 mb-1">
                이 턴부터 끝까지 모두 삭제
              </p>
              <p className="text-[12px] text-red-500 mb-3 leading-relaxed">
                {cascadeWarning}
              </p>
              <button
                onClick={() => { onConfirm("cascade"); onClose(); }}
                className="w-full py-2 rounded-[12px] bg-red-500 hover:bg-red-600
                           text-white text-[13px] font-medium transition-colors"
              >
                {isFirstTurn ? "세션 전체 초기화" : "이후 전체 삭제 (cascade)"}
              </button>
            </div>
          </div>

          <div className="flex items-center justify-between px-6 pb-5 pt-2">
            <RadixDialog.Close asChild>
              <button
                onClick={onClose}
                className="px-5 py-2.5 rounded-full text-[13px] font-medium
                           text-[#3e3e3e] hover:bg-black/5 transition-colors border border-black/10"
              >
                취소
              </button>
            </RadixDialog.Close>
            <button
              onClick={() => { onConfirm("single"); onClose(); }}
              className="px-5 py-2.5 rounded-full text-[13px] font-medium text-white
                         transition-colors bg-red-500 hover:bg-red-600"
            >
              단일 삭제
            </button>
          </div>
        </RadixDialog.Content>
      </RadixDialog.Portal>
    </RadixDialog.Root>
  );
}

// ---- 3. 분기 다이얼로그 (Radix Dialog — 입력창 포함) ----

export interface BranchDialogProps {
  open: boolean;
  onClose: () => void;
  fromTurnId: number;
  onConfirm: (newSessionTitle: string) => void;
}

export function BranchDialog({
  open,
  onClose,
  fromTurnId,
  onConfirm,
}: BranchDialogProps) {
  const [title, setTitle] = useState("");

  // 다이얼로그 닫힐 때 입력값 초기화
  useEffect(() => {
    if (!open) setTitle("");
  }, [open]);

  const handleConfirm = () => {
    onConfirm(title.trim());
    onClose();
  };

  return (
    <RadixDialog.Root open={open} onOpenChange={(v) => { if (!v) onClose(); }}>
      <RadixDialog.Portal>
        <RadixDialog.Overlay className={OVERLAY_CLASS} />
        <RadixDialog.Content
          className={CONTENT_CLASS}
          aria-describedby="branch-dialog-description"
        >
          {/* 닫기 버튼 */}
          <RadixDialog.Close asChild>
            <button
              onClick={onClose}
              aria-label="닫기"
              className="absolute right-4 top-4 h-7 w-7 rounded-full hover:bg-black/5
                         flex items-center justify-center transition-colors"
            >
              <X className="h-4 w-4 text-[#636363]" />
            </button>
          </RadixDialog.Close>

          <div className="px-6 pt-6 pb-3">
            <RadixDialog.Title className="text-[16px] font-semibold text-[#000000] leading-snug pr-8">
              새 에피소드 만들기
            </RadixDialog.Title>
            <p id="branch-dialog-description" className="mt-1.5 text-[13px] text-[#636363] leading-relaxed">
              턴 {fromTurnId} 시점까지의 데이터가 그대로 복사됩니다.
            </p>
          </div>

          <div className="px-6 pb-3">
            <div className="mt-2">
              <label className="block text-[12px] text-[#636363] mb-1.5">
                새 에피소드 제목 (선택)
              </label>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="미입력 시 자동 생성"
                maxLength={80}
                className="w-full rounded-[12px] border border-black/10 bg-white/80
                           px-3 py-2 text-[14px] outline-none focus:border-[#007aff]
                           transition-colors placeholder:text-[#b0b0b0]"
                style={{ fontFamily: "var(--font-sans)" }}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.stopPropagation();
                    handleConfirm();
                  }
                }}
              />
            </div>
          </div>

          <div className="flex items-center justify-between px-6 pb-5 pt-2">
            <RadixDialog.Close asChild>
              <button
                onClick={onClose}
                className="px-5 py-2.5 rounded-full text-[13px] font-medium
                           text-[#3e3e3e] hover:bg-black/5 transition-colors border border-black/10"
              >
                취소
              </button>
            </RadixDialog.Close>
            <button
              onClick={handleConfirm}
              className="pill-primary"
            >
              분기 생성
            </button>
          </div>
        </RadixDialog.Content>
      </RadixDialog.Portal>
    </RadixDialog.Root>
  );
}

// ---- 4. branch_failed 후처리 다이얼로그 (S-13) ----

export interface BranchFailedDialogProps {
  open: boolean;
  onClose: () => void;
  errorMessage: string;
  /** true이면 백엔드가 자동 cleanup 완료, false이면 부분 데이터 잔존 */
  rolledBack: boolean;
}

export function BranchFailedDialog({
  open,
  onClose,
  errorMessage,
  rolledBack,
}: BranchFailedDialogProps) {
  const description = rolledBack
    ? `분기 생성 중 오류가 발생했습니다. 부분 생성된 데이터는 자동 정리되었습니다.\n오류: ${errorMessage}`
    : `분기 생성 중 오류가 발생했습니다. 부분 데이터가 남아있을 수 있습니다.\n오류: ${errorMessage}`;

  return (
    <SimpleConfirmDialog
      open={open}
      onClose={onClose}
      title="분기 생성 실패"
      description={description}
      confirmLabel="확인"
      onConfirm={onClose}
    />
  );
}
