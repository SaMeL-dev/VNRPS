/**
 * ServiceWarningChips.tsx
 * 외부 서비스 다운 경고 chip 렌더 컴포넌트
 *
 * SPEC §3.1 에러 케이스: "SiteHeader에 경고 chip 표시 ('TTS 연결 안 됨' 등)"
 * SPEC §4.4 에러 케이스: TTS 실패 / ComfyUI 큐 적체
 *
 * - SiteHeader (/ · /story/:id): useServiceHealth의 warnings를 SiteHeader에 주입
 * - Play 화면 Head Bar: 동일 warnings를 Story Head Bar 영역에 주입
 * - 설정값 표시(TTS 켜짐/꺼짐)와 시각적 구분: 황색 배경 + Warning 아이콘 사용
 *
 * UI_SPEC §3 디자인 토큰 사용 준수.
 */

import { AlertTriangle, X } from "lucide-react";
import type { ServiceWarning } from "../hooks/useServiceHealth";

interface ServiceWarningChipsProps {
  warnings: ServiceWarning[];
  /** 경고 chip 클릭 시 개별 해제 콜백 (선택적) */
  onDismiss?: (key: string) => void;
}

export default function ServiceWarningChips({
  warnings,
  onDismiss,
}: ServiceWarningChipsProps) {
  if (warnings.length === 0) return null;

  return (
    <div className="flex items-center gap-1.5 flex-wrap">
      {warnings.map((w) => (
        <span
          key={w.key}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-medium
                     border border-yellow-300/60 transition-colors"
          style={{
            backgroundColor: "rgba(254, 240, 138, 0.55)",
            color: "#92400e",
          }}
          title={`서비스 다운: ${w.key} (source: ${w.source})`}
        >
          <AlertTriangle className="h-3 w-3 shrink-0" />
          {w.label}
          {onDismiss && (
            <button
              onClick={() => onDismiss(w.key)}
              aria-label={`${w.label} 경고 닫기`}
              className="ml-0.5 opacity-60 hover:opacity-100 transition-opacity"
            >
              <X className="h-2.5 w-2.5" />
            </button>
          )}
        </span>
      ))}
    </div>
  );
}
