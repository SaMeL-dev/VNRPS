/**
 * routes/episodes.tsx
 * UI_SPEC §6.13 — 에피소드 모아보기 라우트 (/episodes)
 *
 * SPEC S-17: 사용자가 [내 작품] 또는 [에피소드 모아보기] 클릭 → EpisodesBrowser 렌더
 * @tanstack/react-router 파일 기반 라우팅
 */

import { createFileRoute } from "@tanstack/react-router";
import EpisodesBrowser from "../components/EpisodesBrowser";

export const Route = createFileRoute("/episodes")({
  component: EpisodesBrowserPage,
});

function EpisodesBrowserPage() {
  return <EpisodesBrowser />;
}
