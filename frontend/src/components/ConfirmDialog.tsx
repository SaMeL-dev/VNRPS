/**
 * ConfirmDialog.tsx
 * 삭제/분기/단순 확인 다이얼로그 (UI_SPEC §6.14)
 *
 * Radix 없이 React createPortal + native focus-trap 구현
 * 사용처:
 *   - 턴 삭제: single / cascade 선택 → 확인
 *   - 분기: 제목 입력 + 확인
 *   - 단순 확인: destructive 또는 일반
 */

import { useState, useEffect, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";

// ---- 공통 기반 ----

interface DialogBaseProps {
  open: boolean;
  onClose: () => void;
  title: string;
  description: string;
  children?: ReactNode;
  /** 확인 버튼 레이블 */
  confirmLabel: string;
  /** true이면 확인 버튼을 destructive 빨간색으로 표시 */
  destructive?: boolean;
  /** 확인 클릭 핸들러 */
  onConfirm: () => void;
  /** 확인 버튼 비활성 여부 */
  confirmDisabled?: boolean;
}

function DialogBase({
  open,
  onClose,
  title,
  description,
  children,
  confirmLabel,
  destructive = false,
  onConfirm,
  confirmDisabled = false,
}: DialogBaseProps) {
  const dialogRef = useRef<HTMLDivElement>(null);

  // 키보드: ESC 닫기 / Enter 확인 (capture phase로 최상위 처리)
  useEffect(() => {
    if (!open) return;
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onClose();
      }
      if (e.key === "Enter" && !confirmDisabled) {
        e.preventDefault();
        e.stopPropagation();
        onConfirm();
      }
    };
    window.addEventListener("keydown", handleKey, true);
    return () => window.removeEventListener("keydown", handleKey, true);
  }, [open, onClose, onConfirm, confirmDisabled]);

  // 스크롤 잠금
  useEffect(() => {
    if (!open) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = prev;
    };
  }, [open]);

  // 마운트 시 다이얼로그로 포커스 이동
  useEffect(() => {
    if (open) {
      const timer = setTimeout(() => dialogRef.current?.focus(), 50);
      return () => clearTimeout(timer);
    }
  }, [open]);

  if (!open) return null;

  const confirmClass = destructive
    ? "px-5 py-2.5 rounded-full text-[13px] font-medium text-white transition-colors bg-red-500 hover:bg-red-600 disabled:opacity-40"
    : "pill-primary";

  return createPortal(
    <div
      className="fixed inset-0 z-[200] flex items-center justify-center"
      role="dialog"
      aria-modal="true"
      aria-labelledby="dialog-title"
    >
      {/* 배경 오버레이 */}
      <div
        className="absolute inset-0 bg-black/30 backdrop-blur-sm"
        onClick={onClose}
        aria-hidden="true"
      />

      {/* 다이얼로그 본체 */}
      <div
        ref={dialogRef}
        tabIndex={-1}
        className="relative frost-card w-full max-w-sm mx-6 rounded-[22px] shadow-xl outline-none"
      >
        {/* 닫기 버튼 */}
        <button
          onClick={onClose}
          aria-label="닫기"
          className="absolute right-4 top-4 h-7 w-7 rounded-full hover:bg-black/5
                     flex items-center justify-center transition-colors"
        >
          <X className="h-4 w-4 text-[#636363]" />
        </button>

        {/* 헤딩 */}
        <div className="px-6 pt-6 pb-3">
          <h2
            id="dialog-title"
            className="text-[16px] font-semibold text-[#000000] leading-snug pr-8"
          >
            {title}
          </h2>
          <p className="mt-1.5 text-[13px] text-[#636363] leading-relaxed whitespace-pre-wrap">
            {description}
          </p>
        </div>

        {/* 추가 콘텐츠 (체크박스, 입력창 등) */}
        {children && (
          <div className="px-6 pb-3">{children}</div>
        )}

        {/* 푸터 버튼 행 */}
        <div className="flex items-center justify-between px-6 pb-5 pt-2">
          <button
            onClick={onClose}
            className="px-5 py-2.5 rounded-full text-[13px] font-medium
                       text-[#3e3e3e] hover:bg-black/5 transition-colors border border-black/10"
          >
            취소
          </button>
          <button
            onClick={onConfirm}
            disabled={confirmDisabled}
            className={confirmClass}
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
}

// ---- 1. 단순 확인 다이얼로그 ----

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
  return (
    <DialogBase
      open={open}
      onClose={onClose}
      title={title}
      description={description}
      confirmLabel={confirmLabel}
      destructive={destructive}
      onConfirm={onConfirm}
    />
  );
}

// ---- 2. 턴 삭제 다이얼로그 ----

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
    <DialogBase
      open={open}
      onClose={onClose}
      title="이 턴을 삭제할까요?"
      description="이후 턴은 유지됩니다."
      confirmLabel="단일 삭제"
      destructive
      onConfirm={() => onConfirm("single")}
    >
      {/* cascade 옵션 */}
      <div className="mt-3 rounded-[16px] bg-red-50 border border-red-200 p-4">
        <p className="text-[13px] font-medium text-red-700 mb-1">
          이 턴부터 끝까지 모두 삭제
        </p>
        <p className="text-[12px] text-red-500 mb-3 leading-relaxed">
          {cascadeWarning}
        </p>
        <button
          onClick={() => onConfirm("cascade")}
          className="w-full py-2 rounded-[12px] bg-red-500 hover:bg-red-600
                     text-white text-[13px] font-medium transition-colors"
        >
          {isFirstTurn ? "세션 전체 초기화" : "이후 전체 삭제 (cascade)"}
        </button>
      </div>
    </DialogBase>
  );
}

// ---- 3. 분기 다이얼로그 ----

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
  };

  return (
    <DialogBase
      open={open}
      onClose={onClose}
      title="새 에피소드 만들기"
      description={`턴 ${fromTurnId} 시점까지의 데이터가 그대로 복사됩니다.`}
      confirmLabel="분기 생성"
      onConfirm={handleConfirm}
    >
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
            // Enter 키 — 부모 DialogBase Enter 핸들러 막고 여기서 직접 처리
            if (e.key === "Enter") {
              e.stopPropagation();
              handleConfirm();
            }
          }}
        />
      </div>
    </DialogBase>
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
    <DialogBase
      open={open}
      onClose={onClose}
      title="분기 생성 실패"
      description={description}
      confirmLabel="확인"
      onConfirm={onClose}
    />
  );
}
