"""Story Loader — 작품 폴더에서 페르소나·세계관·메타 로드.

11단계-A에서 `list_stories()`를 추가하여 GET /stories에서 사용한다.
7단계 시점의 기존 메서드(load_meta, load_worldbuilding, load_persona,
get_opening_scene)는 그대로 유지.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Optional

import yaml

logger = logging.getLogger(__name__)


# 백엔드 cwd가 `backend/`이고 stories 콘텐츠가 프로젝트 루트 `stories/`에 있는
# 분리 구조 정합화 (QA 5-1·5-3·5-5). 세션 DB(`stories/{story}/users/...`)는
# settings.db.sqlite_path_template이 cwd-상대로 그대로 유지 — backend/stories/
# 하위에 기존 사용자 세션이 영속화되어 있어 이동 시 회귀 발생.
#
# loader.py 경로: backend/vnrps/story/loader.py
#   → parents[0]=story, [1]=vnrps, [2]=backend, [3]=프로젝트 루트
_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_STORIES_ROOT = _PROJECT_ROOT / "stories"


class StoryLoader:
    """stories/{story_id}/ 폴더에서 작품 데이터 로드."""

    def __init__(self, stories_root: Optional[Path] = None) -> None:
        self._root = stories_root if stories_root is not None else _DEFAULT_STORIES_ROOT

    @property
    def stories_root(self) -> Path:
        return self._root

    def story_path(self, story_id: str) -> Path:
        return self._root / story_id

    def exists(self, story_id: str) -> bool:
        meta = self.story_path(story_id) / "meta.yaml"
        return meta.exists()

    def load_meta(self, story_id: str) -> dict[str, Any]:
        """meta.yaml 로드. 없으면 빈 dict."""
        path = self.story_path(story_id) / "meta.yaml"
        if path.exists():
            with open(path, encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
        return {}

    def load_worldbuilding(self, story_id: str) -> str:
        """worldbuilding.md 본문 반환."""
        path = self.story_path(story_id) / "worldbuilding.md"
        if path.exists():
            return path.read_text(encoding="utf-8")
        return ""

    def load_persona(self, story_id: str) -> str:
        """persona.yaml 본문 반환 (시스템 프롬프트 주입용)."""
        path = self.story_path(story_id) / "persona.yaml"
        if path.exists():
            text = path.read_text(encoding="utf-8")
            logger.debug("load_persona: path=%s len=%d", path, len(text))
            return text
        logger.debug("load_persona: path not found path=%s", path)
        return ""

    def load_stages(self, story_id: str) -> dict[str, Any]:
        """stages.yaml 로드 — v0.2.15 게이지·단계 시스템 정의 (ARCHITECTURE §3.4.2).

        반환 구조:
            {
                "gauges": {
                    "affection": {"initial": int, "min": int, "max": int, ...},
                    "submission": {"initial": int, "min": int, "max": int, ...},
                },
                "preferences": {
                    "positive": list[str],   # affection 증가 트리거 키워드
                    "negative": list[str],   # affection 감소 트리거 키워드
                },
                "stages": [
                    {"level": int, "name": str, "description": str,
                     "submission_threshold": int,
                     "allowed": list[str], "forbidden": list[str]},
                    ...
                ],
            }

        파일 부재·파싱 실패 → 빈 dict 반환 (게이지 시스템 비활성, graceful degradation).
        호출자(orchestrator)는 빈 dict / 누락 필드를 안전하게 처리해야 한다.

        캐싱은 본 메서드에서 수행하지 않음 — load_persona / load_meta 패턴과 동일.
        호출 빈도가 매 턴 1회로 낮고, 운영 중 stages.yaml 핫스왑 가능성 보존.
        """
        path = self.story_path(story_id) / "stages.yaml"
        if not path.exists():
            logger.debug("load_stages: path not found path=%s", path)
            return {}
        try:
            with open(path, encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
        except (OSError, yaml.YAMLError) as exc:
            logger.warning("load_stages: parse failed path=%s err=%s", path, exc)
            return {}

        if not isinstance(data, dict):
            logger.warning("load_stages: root not dict path=%s", path)
            return {}

        logger.debug(
            "load_stages: path=%s gauges=%d stages=%d",
            path,
            len(data.get("gauges") or {}),
            len(data.get("stages") or []),
        )
        return data

    def get_opening_scene(self, story_id: str) -> Optional[str]:
        """meta.yaml의 opening_scene 텍스트."""
        meta = self.load_meta(story_id)
        return meta.get("opening_scene")

    # ──────────────────────────────────────────────
    # GET /stories — API_SPEC §5.22
    # ──────────────────────────────────────────────

    def list_stories(self) -> list[dict[str, Any]]:
        """stories/ 폴더 스캔 → meta.yaml 보유 작품 목록 반환.

        각 작품마다 다음 메타 필드를 dict로 반환한다 (API_SPEC §5.22.4 참조):
          - story_id (폴더명)
          - title
          - description
          - cover_image (meta.yaml 내 상대 경로)
          - created_by
          - tags

        meta.yaml에 누락된 필드는 안전한 기본값으로 채움.
        반환 순서: story_id 알파벳 정렬. user_session_count / user_total_turns /
        last_played_at은 라우터에서 sessions 폴더 스캔 후 채움.
        """
        if not self._root.exists():
            return []

        results: list[dict[str, Any]] = []
        for story_dir in sorted(self._root.iterdir()):
            if not story_dir.is_dir():
                continue
            meta_path = story_dir / "meta.yaml"
            if not meta_path.exists():
                continue
            try:
                with open(meta_path, encoding="utf-8") as f:
                    meta = yaml.safe_load(f) or {}
            except (OSError, yaml.YAMLError):
                continue

            results.append(
                {
                    "story_id": story_dir.name,
                    "title": meta.get("title", story_dir.name),
                    "description": meta.get("description", ""),
                    "cover_image": meta.get("cover_image"),
                    "created_by": meta.get("created_by", ""),
                    "tags": list(meta.get("tags") or []),
                }
            )

        return results
