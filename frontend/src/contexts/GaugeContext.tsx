/**
 * GaugeContext.tsx
 * 게이지·단계 시스템 전역 상태 (UI_SPEC §6.15, v0.1.5)
 *
 * 역할:
 *   - GaugePanel이 소비하는 캐릭터별 게이지 상태 저장
 *   - SSE memory_updated(trigger=gauge_changed) 수신 시 갱신
 *   - 초기 로드: POST /memory/list(tier=relations) → rel_gauge_<character> 엔트리 파싱
 *
 * 상태 관리 패턴: React Context + useState (기존 코드베이스 패턴 유지)
 * 외부 상태 라이브러리 추가 없음 (CLAUDE.md §제약)
 */

import {
  createContext,
  useContext,
  useState,
  useCallback,
  type ReactNode,
} from "react";

// ---- 타입 정의 ----

export interface GaugeCharacterState {
  character_id: string;       // 예: "lana"
  display_name: string;       // 예: "라나"
  affection: number;          // 0~100
  submission: number;         // 0~100
  stage: number;              // 0~5
  stage_name: string;         // 단계명 (stages.yaml에서 유래, 초기 fallback 사용)
  allowed: string[];          // 현재 단계 허용 행동 (백엔드 미지원 시 빈 배열)
  forbidden: string[];        // 현재 단계 금지 행동 (백엔드 미지원 시 빈 배열)
  /** 단계 변경 직후 true → GaugePanel이 펄스 애니메이션 트리거, 직후 false 리셋 */
  stageJustChanged: boolean;
}

/** gauge_changed SSE 페이로드로부터 캐릭터 상태를 갱신할 때 사용하는 delta 정보 */
export interface GaugeDelta {
  character_id: string;
  affection: number;
  submission: number;
  stage: number;
  delta?: {
    affection?: number;
    submission?: number;
  };
}

export interface GaugeContextValue {
  /** 캐릭터별 게이지 상태 (Phase 1: 라나 1명) */
  characters: GaugeCharacterState[];
  /** SSE gauge_changed 수신 시 호출 — GaugePanel 실시간 갱신 */
  updateFromSSE: (payload: GaugeDelta) => void;
  /**
   * 초기 로드: POST /memory/list(tier=relations) 결과에서 rel_gauge_<character> 엔트리를
   * 파싱하여 상태 초기화. stages.yaml의 allowed/forbidden은 별도 API 없어 빈 배열로 시작.
   * (백엔드 /scene/state 응답에 relations[]/stages 미포함 — API_SPEC §5.2 현재 버전 기준)
   */
  loadFromRelations: (
    sessionId: string,
    storyId: string,
    userId: string
  ) => Promise<void>;
  /** 스테이지 펄스 애니메이션 완료 후 플래그 리셋 */
  resetStagePulse: (characterId: string) => void;
}

// ---- 단계명 fallback 매핑 (stages.yaml 없이도 최소 표시) ----
// stages.yaml의 stage[].name과 정합 (lana_default 기준, v0.2.15).
// 백엔드 stages 직렬화 추가 시 fallback은 자동 덮어쓰임.
const STAGE_NAME_FALLBACK: Record<number, string> = {
  0: "일상",
  1: "친밀",
  2: "가벼운 키스",
  3: "전희",
  4: "성행위",
  5: "제약 없음",
};

// ---- MVP 기본 캐릭터 목록 (Phase 1: 라나 단일) ----
const DEFAULT_CHARACTERS: GaugeCharacterState[] = [
  {
    character_id: "lana",
    display_name: "라나",
    affection: 0,
    submission: 0,
    stage: 0,
    stage_name: STAGE_NAME_FALLBACK[0],
    allowed: [],
    forbidden: [],
    stageJustChanged: false,
  },
];

// ---- Context ----

export const GaugeContext = createContext<GaugeContextValue>({
  characters: DEFAULT_CHARACTERS,
  updateFromSSE: () => {},
  loadFromRelations: async () => {},
  resetStagePulse: () => {},
});

// ---- Provider ----

export function GaugeProvider({ children }: { children: ReactNode }) {
  const [characters, setCharacters] = useState<GaugeCharacterState[]>(
    DEFAULT_CHARACTERS
  );

  // ---- SSE gauge_changed → 실시간 갱신 (UI_SPEC §6.15 데이터 흐름) ----
  const updateFromSSE = useCallback((payload: GaugeDelta) => {
    setCharacters((prev) =>
      prev.map((c) => {
        if (c.character_id !== payload.character_id) return c;
        const stageChanged = c.stage !== payload.stage;
        return {
          ...c,
          affection: payload.affection,
          submission: payload.submission,
          stage: payload.stage,
          stage_name: STAGE_NAME_FALLBACK[payload.stage] ?? `단계 ${payload.stage}`,
          stageJustChanged: stageChanged,
        };
      })
    );
  }, []);

  // ---- 초기 로드: POST /memory/list(tier=relations) ----
  // API_SPEC §5.3: relations 계층 응답 → { entry_id, character, relationship_type, summary }
  // rel_gauge_<character> 엔트리의 summary JSON 필드에 gauge_state 저장 (11-B 패턴)
  const loadFromRelations = useCallback(
    async (sessionId: string, storyId: string, userId: string) => {
      try {
        const res = await fetch("/memory/list", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-Session-Id": sessionId,
            "X-Story-Id": storyId,
            "X-User-Id": userId,
          },
          body: JSON.stringify({
            tier: "relations",
            sort: "recent",
            limit: 50,
          }),
        });

        if (!res.ok) {
          console.warn("[GaugeContext] POST /memory/list(relations) 실패:", res.status);
          return;
        }

        const data = await res.json() as {
          tier: string;
          total: number;
          items: Array<{
            entry_id: string;
            character?: string;
            relationship_type?: string;
            summary?: string;
          }>;
        };

        // rel_gauge_<character> 엔트리만 필터링
        for (const item of data.items) {
          if (!item.entry_id.startsWith("rel_gauge_")) continue;
          const characterId = item.entry_id.replace("rel_gauge_", "");

          // summary 필드 파싱 — JSON 문자열 또는 객체일 수 있음
          let gaugeState: {
            affection?: number;
            submission?: number;
            stage?: number;
          } | null = null;

          if (item.summary) {
            try {
              const parsed = JSON.parse(item.summary) as {
                affection?: number;
                submission?: number;
                stage?: number;
              };
              if (
                typeof parsed.affection === "number" ||
                typeof parsed.submission === "number"
              ) {
                gaugeState = parsed;
              }
            } catch {
              // summary가 JSON이 아닌 경우 (일반 텍스트 relations 엔트리) — 스킵
            }
          }

          if (!gaugeState) continue;

          const newAffection = gaugeState.affection ?? 0;
          const newSubmission = gaugeState.submission ?? 0;
          const newStage = gaugeState.stage ?? 0;

          setCharacters((prev) =>
            prev.map((c) => {
              if (c.character_id !== characterId) return c;
              return {
                ...c,
                affection: newAffection,
                submission: newSubmission,
                stage: newStage,
                stage_name:
                  STAGE_NAME_FALLBACK[newStage] ?? `단계 ${newStage}`,
                stageJustChanged: false,
              };
            })
          );
        }
      } catch (err) {
        console.warn("[GaugeContext] 초기 게이지 로드 실패:", err);
      }
    },
    []
  );

  // ---- 단계 펄스 플래그 리셋 ----
  const resetStagePulse = useCallback((characterId: string) => {
    setCharacters((prev) =>
      prev.map((c) =>
        c.character_id === characterId
          ? { ...c, stageJustChanged: false }
          : c
      )
    );
  }, []);

  return (
    <GaugeContext.Provider
      value={{ characters, updateFromSSE, loadFromRelations, resetStagePulse }}
    >
      {children}
    </GaugeContext.Provider>
  );
}

// ---- 편의 훅 ----
export function useGauge() {
  return useContext(GaugeContext);
}
