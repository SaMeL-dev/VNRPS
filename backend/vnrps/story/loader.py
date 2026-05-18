"""Story Loader — 작품 폴더에서 페르소나·세계관·메타 로드.

7단계에서 YAML/MD 파서 + 프롬프트 조립 연결 예정.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import yaml


class StoryLoader:
    """stories/{story_id}/ 폴더에서 작품 데이터 로드."""

    def __init__(self, stories_root: Path = Path("stories")) -> None:
        self._root = stories_root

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
            return path.read_text(encoding="utf-8")
        return ""

    def get_opening_scene(self, story_id: str) -> Optional[str]:
        """meta.yaml의 opening_scene 텍스트."""
        meta = self.load_meta(story_id)
        return meta.get("opening_scene")
