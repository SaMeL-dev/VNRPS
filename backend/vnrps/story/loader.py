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


class StoryLoader:
    """stories/{story_id}/ 폴더에서 작품 데이터 로드."""

    def __init__(self, stories_root: Path = Path("stories")) -> None:
        self._root = stories_root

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
