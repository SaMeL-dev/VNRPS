"""Settings Manager — config.yaml 로드 + 런타임 접근."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import yaml

from vnrps.schemas.settings import AppSettings

_DEFAULT_CONFIG_PATH = Path("config.yaml")


class SettingsManager:
    def __init__(self, config_path: Optional[Path] = None) -> None:
        self._path = config_path or _DEFAULT_CONFIG_PATH
        self._settings: AppSettings = self._load()

    @property
    def settings(self) -> AppSettings:
        return self._settings

    def resolve_db_path(self, story_id: str, user_id: str, session_id: str) -> Path:
        return Path(
            self._settings.db.sqlite_path_template.format(
                story=story_id, user=user_id, session=session_id
            )
        )

    def _load(self) -> AppSettings:
        if self._path.exists():
            with open(self._path, encoding="utf-8") as f:
                raw = yaml.safe_load(f) or {}
            return AppSettings(**raw)
        return AppSettings()
