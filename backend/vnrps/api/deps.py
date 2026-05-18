"""공통 의존성 — 헤더 파싱 + DB 세션 팩토리 + 서비스 인스턴스 관리."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from fastapi import Header

from vnrps.image.comfyui_adapter import ComfyUIAdapter
from vnrps.llm.main_adapter import LLMAdapter
from vnrps.memory.manager import MemoryManager
from vnrps.settings.manager import SettingsManager
from vnrps.story.loader import StoryLoader
from vnrps.tts.dispatcher import TTSDispatcher


@dataclass
class RequestContext:
    user_id: str
    session_id: str
    story_id: str


def parse_headers(
    x_user_id: Optional[str] = Header(None),
    x_session_id: Optional[str] = Header(None),
    x_story_id: Optional[str] = Header(None),
) -> RequestContext:
    """§3.2 공통 헤더. MVP 기본값: local / default / config.story.active."""
    return RequestContext(
        user_id=x_user_id or "local",
        session_id=x_session_id or "default",
        story_id=x_story_id or _app_services.settings_manager.settings.story.active,
    )


class _AppServices:
    """싱글턴 서비스 컨테이너. startup에서 초기화."""

    def __init__(self) -> None:
        self.settings_manager = SettingsManager()
        self.story_loader = StoryLoader()
        self.llm_adapter = LLMAdapter()
        self.tts_dispatcher = TTSDispatcher()
        self.image_adapter = ComfyUIAdapter()
        self.memory_manager = MemoryManager()
        self._db_engines: dict[str, object] = {}
        self._session_factories: dict[str, object] = {}

    async def get_db_session_factory(self, story_id: str, user_id: str, session_id: str):
        """세션별 SQLite engine + session factory를 캐시하여 반환."""
        from vnrps.db.engine import init_engine, make_session_factory

        key = f"{story_id}/{user_id}/{session_id}"
        if key not in self._session_factories:
            db_path = self.settings_manager.resolve_db_path(story_id, user_id, session_id)
            engine = await init_engine(db_path)
            self._db_engines[key] = engine
            self._session_factories[key] = make_session_factory(engine)
        return self._session_factories[key]


_app_services = _AppServices()


def get_services() -> _AppServices:
    return _app_services
