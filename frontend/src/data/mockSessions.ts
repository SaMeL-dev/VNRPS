/**
 * mockSessions.ts
 * UI_SPEC §4.3 SessionSidebar 통합 정책
 *
 * 11단계-A: GET /sessions 실제 API 결합 완료.
 * mockSessions 배열은 더 이상 사용되지 않음.
 * SessionItem 타입만 유지 (SessionSidebar.tsx, EpisodeCard.tsx 등에서 참조).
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

/**
 * @deprecated API 결합 완료 (11단계-A). 더 이상 사용하지 않음.
 * dev fallback 용도로 보존.
 */
export const mockSessions: SessionItem[] = [];
