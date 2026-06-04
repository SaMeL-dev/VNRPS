/**
 * GaugePanel.tsx
 * UI_SPEC §6.15 — 호감도·굴복도 게이지 + 단계 뱃지 + 허용/금지 accordion
 *
 * 위치: SessionSidebar 하단 고정 슬롯 (/play/:id 라우트에서만 렌더)
 * 접힘 모드: 아이콘만 표시 + 클릭 시 popover (SessionSidebar가 제어)
 *
 * 데이터 흐름:
 *   초기 로드: GaugeContext.loadFromRelations → POST /memory/list(tier=relations)
 *   실시간 갱신: SSE memory_updated(trigger=gauge_changed) → GaugeContext.updateFromSSE
 *   단계 허용/금지: 현재 API_SPEC §5.2 미지원 → 빈 배열 표시 (backend-agent 추가 작업 필요)
 *
 * 접근성:
 *   게이지 변경: aria-live="polite"
 *   단계 변경: aria-live="assertive" (단계 전환은 RP 진행 중요 이벤트)
 */

import { useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronRight, Heart, Zap } from "lucide-react";
import { useGauge } from "../contexts/GaugeContext";
import type { GaugeCharacterState } from "../contexts/GaugeContext";

// ---- Props (UI_SPEC §6.15) ----

export interface GaugePanelProps {
  /** SessionSidebar 접힘 모드 여부 — true면 아이콘만, popover는 부모가 제어 */
  collapsed?: boolean;
}

// ---- 단계 색상 매핑 (styles.css --stage-N 토큰) ----
function getStageColor(stage: number): string {
  const map: Record<number, string> = {
    0: "var(--stage-0)",
    1: "var(--stage-1)",
    2: "var(--stage-2)",
    3: "var(--stage-3)",
    4: "var(--stage-4)",
    5: "var(--stage-5)",
  };
  return map[stage] ?? "var(--stage-0)";
}

// ---- 단일 캐릭터 카드 ----

interface CharacterGaugeCardProps {
  character: GaugeCharacterState;
  onStagePulseComplete: () => void;
}

function CharacterGaugeCard({ character, onStagePulseComplete }: CharacterGaugeCardProps) {
  const [allowedOpen, setAllowedOpen] = useState(false);
  const [forbiddenOpen, setForbiddenOpen] = useState(false);
  const stagePulsingRef = useRef(false);

  // 단계 변경 시 800ms 펄스 → 완료 후 플래그 리셋 (UI_SPEC §6.15)
  useEffect(() => {
    if (character.stageJustChanged && !stagePulsingRef.current) {
      stagePulsingRef.current = true;
      const timer = setTimeout(() => {
        stagePulsingRef.current = false;
        onStagePulseComplete();
      }, 800);
      return () => clearTimeout(timer);
    }
  }, [character.stageJustChanged, onStagePulseComplete]);

  const affectionPct = Math.min(100, Math.max(0, character.affection));
  const submissionPct = Math.min(100, Math.max(0, character.submission));
  const stageColor = getStageColor(character.stage);

  return (
    <div className="space-y-2.5">
      {/* 캐릭터명 */}
      <p
        className="text-[12px] font-semibold"
        style={{ color: "var(--color-charcoal)" }}
      >
        {character.display_name}
      </p>

      {/* 호감도 바 */}
      {/* aria-live="polite" — 게이지 변경 사실을 스크린 리더에 통보 */}
      <div aria-live="polite" aria-atomic="true">
        <div className="flex items-center justify-between mb-1">
          <div className="flex items-center gap-1">
            <Heart
              className="h-3 w-3 shrink-0"
              style={{ color: "var(--accent-affection)" }}
              aria-hidden="true"
            />
            <span
              className="text-[10px] font-medium"
              style={{ color: "var(--color-ash)" }}
            >
              호감도
            </span>
          </div>
          <span
            className="text-[10px] tabular-nums"
            style={{ color: "var(--color-ash)" }}
          >
            {character.affection}/100
          </span>
        </div>
        <div
          className="h-1.5 w-full rounded-full overflow-hidden"
          style={{ backgroundColor: "rgba(0,0,0,0.07)" }}
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={affectionPct}
          aria-label={`호감도 ${character.affection}`}
        >
          <div
            className="h-full rounded-full"
            style={{
              width: `${affectionPct}%`,
              backgroundColor: "var(--accent-affection)",
              transition: "width 200ms ease-out",
            }}
          />
        </div>
      </div>

      {/* 굴복도 바 */}
      <div aria-live="polite" aria-atomic="true">
        <div className="flex items-center justify-between mb-1">
          <div className="flex items-center gap-1">
            <Zap
              className="h-3 w-3 shrink-0"
              style={{ color: "var(--accent-submission)" }}
              aria-hidden="true"
            />
            <span
              className="text-[10px] font-medium"
              style={{ color: "var(--color-ash)" }}
            >
              굴복도
            </span>
          </div>
          <span
            className="text-[10px] tabular-nums"
            style={{ color: "var(--color-ash)" }}
          >
            {character.submission}/100
          </span>
        </div>
        <div
          className="h-1.5 w-full rounded-full overflow-hidden"
          style={{ backgroundColor: "rgba(0,0,0,0.07)" }}
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={submissionPct}
          aria-label={`굴복도 ${character.submission}`}
        >
          <div
            className="h-full rounded-full"
            style={{
              width: `${submissionPct}%`,
              backgroundColor: "var(--accent-submission)",
              transition: "width 200ms ease-out",
            }}
          />
        </div>
      </div>

      {/* 단계 뱃지 — 단계 변경 시 800ms 펄스 */}
      {/* aria-live="assertive" — 단계 전환은 RP 진행에 중요한 이벤트 */}
      <div
        aria-live="assertive"
        aria-atomic="true"
        className="flex items-center gap-1.5"
      >
        <span
          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold text-white shrink-0
                      ${character.stageJustChanged ? "animate-stage-pulse" : ""}`}
          style={{
            backgroundColor: stageColor,
          }}
        >
          {character.stage}단계
        </span>
        <span
          className="text-[11px] font-medium"
          style={{ color: "var(--color-charcoal)" }}
        >
          {character.stage_name}
        </span>
      </div>

      {/* 구분선 */}
      <div className="border-t border-black/5" />

      {/* 허용 행동 accordion */}
      <div>
        <button
          onClick={() => setAllowedOpen((v) => !v)}
          className="flex items-center justify-between w-full text-left"
          aria-expanded={allowedOpen}
        >
          <span className="text-[10px] font-medium" style={{ color: "var(--color-ash)" }}>
            허용 행동
          </span>
          {allowedOpen ? (
            <ChevronDown className="h-3 w-3" style={{ color: "var(--color-ash)" }} aria-hidden="true" />
          ) : (
            <ChevronRight className="h-3 w-3" style={{ color: "var(--color-ash)" }} aria-hidden="true" />
          )}
        </button>
        {allowedOpen && (
          <ul className="mt-1.5 space-y-0.5 pl-1">
            {character.allowed.length === 0 ? (
              <li className="text-[10px]" style={{ color: "var(--color-ash)" }}>
                —
              </li>
            ) : (
              character.allowed.map((item, i) => (
                <li key={i} className="flex items-start gap-1 text-[10px]" style={{ color: "var(--color-charcoal)" }}>
                  <span className="shrink-0 text-green-500 mt-px">•</span>
                  {item}
                </li>
              ))
            )}
          </ul>
        )}
      </div>

      {/* 금지 행동 accordion */}
      <div>
        <button
          onClick={() => setForbiddenOpen((v) => !v)}
          className="flex items-center justify-between w-full text-left"
          aria-expanded={forbiddenOpen}
        >
          <span className="text-[10px] font-medium" style={{ color: "var(--color-ash)" }}>
            금지 행동
          </span>
          {forbiddenOpen ? (
            <ChevronDown className="h-3 w-3" style={{ color: "var(--color-ash)" }} aria-hidden="true" />
          ) : (
            <ChevronRight className="h-3 w-3" style={{ color: "var(--color-ash)" }} aria-hidden="true" />
          )}
        </button>
        {forbiddenOpen && (
          <ul className="mt-1.5 space-y-0.5 pl-1">
            {character.forbidden.length === 0 ? (
              <li className="text-[10px]" style={{ color: "var(--color-ash)" }}>
                —
              </li>
            ) : (
              character.forbidden.map((item, i) => (
                <li key={i} className="flex items-start gap-1 text-[10px]" style={{ color: "var(--color-charcoal)" }}>
                  <span className="shrink-0 text-red-400 mt-px">•</span>
                  {item}
                </li>
              ))
            )}
          </ul>
        )}
      </div>
    </div>
  );
}

// ---- 메인 컴포넌트 ----

export default function GaugePanel({ collapsed = false }: GaugePanelProps) {
  const { characters, resetStagePulse } = useGauge();

  // 접힘 모드: 아이콘만 표시 (popover는 SessionSidebar가 별도 제어)
  if (collapsed) {
    return (
      <div className="flex items-center justify-center py-1">
        <Heart
          className="h-4 w-4"
          style={{ color: "var(--accent-affection)" }}
          aria-label="게이지 패널"
        />
      </div>
    );
  }

  return (
    <div className="px-3 py-3 space-y-4">
      {/* 섹션 헤더 */}
      <p
        className="text-[10px] uppercase tracking-wider font-semibold"
        style={{ color: "var(--color-ash)" }}
      >
        관계 게이지
      </p>

      {/* 캐릭터별 카드 (Phase 1: 라나 1명) */}
      {characters.map((c) => (
        <CharacterGaugeCard
          key={c.character_id}
          character={c}
          onStagePulseComplete={() => resetStagePulse(c.character_id)}
        />
      ))}
    </div>
  );
}
