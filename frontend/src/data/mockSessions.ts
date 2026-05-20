/**
 * mockSessions.ts
 * UI_SPEC §4.3 SessionSidebar 통합 정책 — MVP 정적 세션 목록
 * Phase 1 후반에 GET /sessions 응답으로 교체 예정
 */

export type SessionItem = {
  id: string;           // session_id (UUID v4 또는 "default")
  storyId: string;      // 작품 id
  title: string;        // 작품 제목
  subtitle?: string;    // "Ep. 3" 등
  cover?: string;       // 썸네일 URL
  updatedAt: string;    // "방금 전", "2시간 전" 표시용 (서버에서 포맷팅)
  unread?: boolean;     // 미확인 알림 (placeholder, MVP 미사용)
};

export const mockSessions: SessionItem[] = [
  {
    id: "default",
    storyId: "lana_default",
    title: "라나",
    subtitle: "기본 에피소드",
    cover: undefined,
    updatedAt: "방금 전",
    unread: false,
  },
];
