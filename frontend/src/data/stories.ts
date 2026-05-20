/**
 * stories.ts
 * UI_SPEC §4.4 데이터 흐름 — MVP 정적 스토리 목록
 * Phase 1 후반에 GET /stories 응답으로 교체 예정
 */

export interface Story {
  id: string;
  title: string;
  description: string;
  cover?: string;
  tags: string[];
  isFeatured: boolean;
}

export const stories: Story[] = [
  {
    id: "lana_default",
    title: "라나",
    description: "AI 기반 롤플레이 파트너. 당신만의 이야기를 만들어가세요.",
    cover: undefined,
    tags: ["로맨스", "현대", "AI"],
    isFeatured: true,
  },
];

export function getStoryById(id: string): Story | undefined {
  return stories.find((s) => s.id === id);
}
