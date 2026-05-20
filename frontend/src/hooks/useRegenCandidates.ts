/**
 * useRegenCandidates.ts
 * Regenerate 후보 풀 상태 관리 (UI_SPEC §6.8, API_SPEC §6.3.12~6.3.13)
 */

import { useState, useCallback } from "react";

// ---- 타입 정의 (UI_SPEC §6.8) ----

export interface SceneImage {
  url: string;
  placeholderIndex: number;
}

export interface RegenCandidate {
  candidateId: number;
  text: string;
  images: SceneImage[];
  suggestions: string[];
  createdAt: string;
}

export interface RegenState {
  candidates: RegenCandidate[];
  activeIndex: number;
  isGenerating: boolean;
}

export interface RegenCandidatesReturn {
  regenState: RegenState;
  /** Regenerate SSE 시작 시 호출 */
  startRegen: (candidateId: number) => void;
  /** text_chunk 수신 시 현재 생성 중 후보에 텍스트 추가 */
  appendChunkToActive: (text: string) => void;
  /** scene_image 수신 시 현재 생성 중 후보에 이미지 추가 */
  addImageToActive: (image: SceneImage) => void;
  /** suggestions 수신 시 현재 생성 중 후보에 추천답변 저장 */
  setSuggestionsForActive: (items: string[]) => void;
  /** regen_completed 시 호출 */
  completeRegen: () => void;
  /** 활성 인덱스 변경 (캐러셀 전환) */
  setActiveIndex: (index: number) => void;
  /** GET /scene/state 응답의 regen_state로 복원 */
  restoreFromState: (candidates: RegenCandidate[], selectedIndex: number) => void;
  /** RegenCompareBar 닫기 또는 선택 완료 후 초기화 */
  clearCandidates: () => void;
  /** 현재 활성 후보 */
  activeCandidate: RegenCandidate | null;
}

const INITIAL_STATE: RegenState = {
  candidates: [],
  activeIndex: 0,
  isGenerating: false,
};

export function useRegenCandidates(): RegenCandidatesReturn {
  const [regenState, setRegenState] = useState<RegenState>(INITIAL_STATE);

  // 현재 생성 중인 후보 ID (ref 대신 state에서 관리)
  const [generatingCandidateId, setGeneratingCandidateId] = useState<number | null>(null);

  const startRegen = useCallback((candidateId: number) => {
    setGeneratingCandidateId(candidateId);
    // 새 빈 후보 추가
    const newCandidate: RegenCandidate = {
      candidateId,
      text: "",
      images: [],
      suggestions: [],
      createdAt: new Date().toISOString(),
    };
    setRegenState((prev) => ({
      ...prev,
      candidates: [...prev.candidates, newCandidate],
      isGenerating: true,
      // 새 후보로 활성 인덱스 이동
      activeIndex: prev.candidates.length,
    }));
  }, []);

  const appendChunkToActive = useCallback(
    (text: string) => {
      if (generatingCandidateId === null) return;
      setRegenState((prev) => ({
        ...prev,
        candidates: prev.candidates.map((c) =>
          c.candidateId === generatingCandidateId ? { ...c, text: c.text + text } : c
        ),
      }));
    },
    [generatingCandidateId]
  );

  const addImageToActive = useCallback(
    (image: SceneImage) => {
      if (generatingCandidateId === null) return;
      setRegenState((prev) => ({
        ...prev,
        candidates: prev.candidates.map((c) =>
          c.candidateId === generatingCandidateId
            ? { ...c, images: [...c.images, image] }
            : c
        ),
      }));
    },
    [generatingCandidateId]
  );

  const setSuggestionsForActive = useCallback(
    (items: string[]) => {
      if (generatingCandidateId === null) return;
      setRegenState((prev) => ({
        ...prev,
        candidates: prev.candidates.map((c) =>
          c.candidateId === generatingCandidateId ? { ...c, suggestions: items } : c
        ),
      }));
    },
    [generatingCandidateId]
  );

  const completeRegen = useCallback(() => {
    setGeneratingCandidateId(null);
    setRegenState((prev) => ({ ...prev, isGenerating: false }));
  }, []);

  const setActiveIndex = useCallback((index: number) => {
    setRegenState((prev) => ({
      ...prev,
      activeIndex: Math.max(0, Math.min(index, prev.candidates.length - 1)),
    }));
  }, []);

  const restoreFromState = useCallback(
    (candidates: RegenCandidate[], selectedIndex: number) => {
      setRegenState({
        candidates,
        activeIndex: selectedIndex,
        isGenerating: false,
      });
      setGeneratingCandidateId(null);
    },
    []
  );

  const clearCandidates = useCallback(() => {
    setRegenState(INITIAL_STATE);
    setGeneratingCandidateId(null);
  }, []);

  const activeCandidate =
    regenState.candidates.length > 0
      ? (regenState.candidates[regenState.activeIndex] ?? null)
      : null;

  return {
    regenState,
    startRegen,
    appendChunkToActive,
    addImageToActive,
    setSuggestionsForActive,
    completeRegen,
    setActiveIndex,
    restoreFromState,
    clearCandidates,
    activeCandidate,
  };
}
