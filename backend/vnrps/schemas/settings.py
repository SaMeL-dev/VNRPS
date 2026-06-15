"""설정 모델 — API_SPEC §11.4."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


# 답변 LLM Claude 모델 식별자 (Dual-Auth + Sonnet plan, 2026-06-04 결정).
# - Opus 4.7: 기본값. Phase 1 메인 모델.
# - Sonnet 4.5/4.6: 비용 완화용 옵션. QA 단계 비용 부담 완화 목적.
ClaudeModelId = Literal[
    "claude-opus-4-7",
    "claude-sonnet-4-5",
    "claude-sonnet-4-6",
]


# Dual-Auth 인증 모드 (v0.2.17, 2026-06-15 dual-bucket billing 도입 정합).
# - "api_key": Anthropic API 키 정량 청구 (기존 방식).
# - "oauth":  Pro 구독 OAuth 토큰. Agent SDK 크레딧 풀에서 차감.
#             6.15 이후 dual-bucket billing 도입으로 부분 합법화 (사용자 책임).
ClaudeAuthMode = Literal["api_key", "oauth"]


class ClaudeOAuthAccount(BaseModel):
    """OAuth 등록 계정 단위 (Pro 구독 1개당 1개).

    - `access_token`은 보호 필드. GET /settings 응답 시 마스킹 처리.
    - `expires_at`은 `issued_at + 365일` (claude setup-token 발급 토큰 1년 만료).
    """

    account_id: str           # uuid v4 (서버 생성)
    label: str                # "pro-1" / "pro-2" 사용자 자유
    access_token: str         # protected — GET /settings 마스킹 대상
    issued_at: datetime       # 등록 시점 (서버가 부여)
    expires_at: datetime      # issued_at + 365일


class ClaudeConfig(BaseModel):
    model: ClaudeModelId = "claude-opus-4-7"
    # v0.2.17 dual-auth 신규 필드.
    auth_mode: ClaudeAuthMode = "api_key"
    api_key: str = ""
    active_oauth_account_id: str | None = None
    oauth_accounts: list[ClaudeOAuthAccount] = Field(default_factory=list)
    temperature: float = 1.0
    max_tokens: int = 4096


class GeminiConfig(BaseModel):
    model: str = "gemini-3.1-pro-preview"
    api_key: str = ""
    temperature: float = 1.1
    safety_block_none: bool = True


class LLMConfig(BaseModel):
    active_provider: Literal["claude", "gemini"] = "claude"
    fallback_provider: Literal["claude", "gemini"] = "gemini"
    retry_on_refusal: int = 1
    claude: ClaudeConfig = ClaudeConfig()
    gemini: GeminiConfig = GeminiConfig()


class MemoryConfig(BaseModel):
    working_context_window: int = 10
    short_term_max_slots: int = 6
    long_term_promote_threshold: int = 6


class SuggestionsConfig(BaseModel):
    enabled: bool = True
    click_auto_send: bool = False


class ImageConfig(BaseModel):
    enabled: bool = True
    endpoint: str = "http://127.0.0.1:8188"
    workflow_path: str = "backend/vnrps/image/workflows/sdxl_anime.json"
    generation_strategy: Literal["every_turn", "scene_change_only"] = "every_turn"
    queue_max: int = 3
    prompt_node_id: str = "6"


class TTSConfig(BaseModel):
    endpoint: str = "http://127.0.0.1:9880"
    voice_mode: Literal["full", "dialogue_only"] = "dialogue_only"
    text_split_method: str = "cut1"
    streaming_mode: int = 1


class DBConfig(BaseModel):
    sqlite_path_template: str = (
        "stories/{story}/users/{user}/sessions/{session}/session.db"
    )
    pragma_journal_mode: Literal["WAL", "DELETE", "TRUNCATE", "PERSIST", "MEMORY"] = (
        "WAL"
    )
    pragma_synchronous: Literal["OFF", "NORMAL", "FULL", "EXTRA"] = "NORMAL"


class RegenerateConfig(BaseModel):
    max_candidates: int = 0
    cleanup_on_next_turn: bool = True
    preserve_audio: bool = False


class BranchConfig(BaseModel):
    copy_chroma_db: bool = True
    copy_scene_cache: bool = True


class UserConfig(BaseModel):
    active: str = "local"


class DebugConfig(BaseModel):
    """디버그 설정 — API_SPEC §11.4 (v0.2.4 명시화).

    UI_SPEC §6.10 SettingsPanel + §6.11 DebugConsole 정합.
    `enabled`는 하위 토글의 마스터 스위치. 하위 3종은 enabled=True 종속.
    """

    enabled: bool = False             # 디버그 콘솔 활성. 하위 토글의 마스터 스위치
    log_prompts: bool = False         # DebugConsole Prompts 탭 활성 (시스템 프롬프트 노출). enabled=true 종속
    log_token_usage: bool = False     # token_usage SSE 송출. enabled=true 종속
    expose_max_tokens: bool = False   # 시스템 프롬프트 토큰 카운트를 UI에 노출


class StoryConfig(BaseModel):
    active: str = "lana_default"


class SessionConfig(BaseModel):
    default_title: str = "라나와의 첫 만남"


class NSFWConfig(BaseModel):
    enabled: bool = True


class AppSettings(BaseModel):
    llm: LLMConfig = LLMConfig()
    memory: MemoryConfig = MemoryConfig()
    db: DBConfig = DBConfig()
    tts: TTSConfig = TTSConfig()
    image: ImageConfig = ImageConfig()
    suggestions: SuggestionsConfig = SuggestionsConfig()
    regenerate: RegenerateConfig = RegenerateConfig()
    branch: BranchConfig = BranchConfig()
    debug: DebugConfig = DebugConfig()
    story: StoryConfig = StoryConfig()
    user: UserConfig = UserConfig()
    session: SessionConfig = SessionConfig()
    nsfw: NSFWConfig = NSFWConfig()
