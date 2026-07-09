"""공통 의존성 — 헤더 파싱 + DB 세션 팩토리 + 서비스 인스턴스 관리."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from fastapi import Header

from vnrps.image.comfyui_adapter import ComfyUIAdapter
from vnrps.llm.claude_adapter import ClaudeAdapter
from vnrps.llm.gemini_adapter import GeminiAdapter
from vnrps.llm.main_adapter import LLMAdapter
from vnrps.memory.embedding import EmbeddingService
from vnrps.memory.manager import MemoryManager
from vnrps.memory.summary import SummaryService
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
    """싱글턴 서비스 컨테이너. startup에서 초기화.

    EmbeddingService는 세션별로 ChromaDB 경로가 달라 요청 시 per-session 인스턴스를 반환.
    MemoryManager는 요청 시 session-scoped 인스턴스를 생성 (memory_repo는 매 요청마다 새 db 세션 필요).
    """

    def __init__(self) -> None:
        self.settings_manager = SettingsManager()
        s = self.settings_manager.settings

        # api_key: 환경변수(ANTHROPIC_API_KEY/GEMINI_API_KEY) 우선, config 값 fallback.
        # 우선순위는 각 어댑터 내부에서 결정 (ARCHITECTURE §805/811 "환경변수 우선").
        claude = ClaudeAdapter(model=s.llm.claude.model, api_key=s.llm.claude.api_key)
        gemini = GeminiAdapter(
            model=s.llm.gemini.model,
            temperature=s.llm.gemini.temperature,
            api_key=s.llm.gemini.api_key,
        )
        self.llm_adapter = LLMAdapter(claude=claude, gemini=gemini)

        self.tts_dispatcher = TTSDispatcher(
            host=s.tts.endpoint,
            ref_audio_path=s.tts.ref_audio_path,
            prompt_text=s.tts.prompt_text,
            text_split_method=s.tts.text_split_method,
            streaming_mode=s.tts.streaming_mode,
        )
        self.image_adapter = ComfyUIAdapter(
            host=s.image.endpoint,
            workflow_path=s.image.workflow_path,
            prompt_node_id=s.image.prompt_node_id,
        )

        self.story_loader = StoryLoader()
        self.memory_manager = MemoryManager()
        self._db_engines: dict[str, object] = {}
        self._session_factories: dict[str, object] = {}
        self._embedding_services: dict[str, EmbeddingService] = {}
        # 세션 키별 engine init 직렬화 lock. asyncio.Lock 자체는 동일 이벤트 루프
        # 안에서만 의미가 있으므로 startup 이후 첫 호출 시 lazy 생성.
        self._engine_init_locks: dict[str, asyncio.Lock] = {}

    def resolve_chroma_db_path(
        self, story_id: str, user_id: str, session_id: str
    ) -> str:
        """세션별 chroma_db/ 경로 반환.

        CLAUDE.md §11.6 폴더 구조:
          stories/{story_id}/users/{user_id}/sessions/{session_id}/chroma_db
        """
        return str(
            Path("stories") / story_id / "users" / user_id / "sessions" / session_id / "chroma_db"
        )

    def get_embedding_service(
        self, story_id: str, user_id: str, session_id: str
    ) -> EmbeddingService:
        """세션별 EmbeddingService 반환 (초기화 포함). 캐시 재사용."""
        key = f"{story_id}/{user_id}/{session_id}"
        if key not in self._embedding_services:
            svc = EmbeddingService()
            chroma_path = self.resolve_chroma_db_path(story_id, user_id, session_id)
            svc.initialize(chroma_path)
            self._embedding_services[key] = svc
        return self._embedding_services[key]

    def get_memory_manager(
        self,
        story_id: str,
        user_id: str,
        session_id: str,
        memory_repo=None,
        turns_repo=None,
        session_factory=None,
    ) -> MemoryManager:
        """session-scoped MemoryManager 생성.

        EmbeddingService는 세션별 캐시에서 가져오고,
        memory_repo / turns_repo는 호출부에서 주입해야 함 (DB session 수명 일치).

        session_factory(=async_sessionmaker): turn 편집/삭제 경로에서 백그라운드
        재요약이 요청 범위 DB 세션을 재사용하지 않고 독립 세션을 열도록 주입.
        기본 None (재요약 경로가 아닌 호출은 미주입).
        """
        embedding_service = self.get_embedding_service(story_id, user_id, session_id)
        settings = self.settings_manager.settings.memory
        # 씬 요약 SummaryService를 config.yaml의 ollama 섹션으로 조립해 주입.
        # 설정의 단일 소스 = config.yaml. 미주입 시 SummaryService 내부가 env/폴백으로 degrade.
        ollama = self.settings_manager.settings.ollama
        summary_service = SummaryService(
            host=f"http://{ollama.host}:{ollama.port}",
            model=ollama.model,
        )
        return MemoryManager(
            memory_repo=memory_repo,
            turns_repo=turns_repo,
            embedding_service=embedding_service,
            settings=settings,
            summary_service=summary_service,
            session_factory=session_factory,
        )

    async def get_db_session_factory(self, story_id: str, user_id: str, session_id: str):
        """세션별 SQLite engine + session factory를 캐시하여 반환.

        동시 호출 race 방지:
        같은 ``key`` 에 대해 두 코루틴이 동시에 미초기화 분기를 통과하면 양쪽 모두
        ``init_engine`` 을 호출, ``Base.metadata.create_all`` 의 ``checkfirst`` 가
        connect 직후의 stale view를 보고 통과하면서 "table turns already exists"
        race 발생. 키별 ``asyncio.Lock`` 으로 직렬화하여 차단.
        """
        from vnrps.db.engine import init_engine, make_session_factory

        key = f"{story_id}/{user_id}/{session_id}"
        # fast path: 캐시 히트 시 lock 무관
        if key in self._session_factories:
            return self._session_factories[key]

        lock = self._engine_init_locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._engine_init_locks[key] = lock

        async with lock:
            # double-check: 첫 코루틴이 init 완료한 경우 재초기화 차단
            if key in self._session_factories:
                return self._session_factories[key]
            db_path = self.settings_manager.resolve_db_path(story_id, user_id, session_id)
            engine = await init_engine(db_path)
            self._db_engines[key] = engine
            self._session_factories[key] = make_session_factory(engine)
        return self._session_factories[key]


_app_services = _AppServices()


def get_services() -> _AppServices:
    return _app_services
