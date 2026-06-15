"""Settings Manager — config.yaml 로드 + 런타임 접근 + PATCH 갱신.

API_SPEC §5.10 (GET /settings, PATCH /settings).
"""

from __future__ import annotations

import copy
import logging
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import yaml

from vnrps.schemas.settings import AppSettings, ClaudeOAuthAccount

logger = logging.getLogger(__name__)

_DEFAULT_CONFIG_PATH = Path("config.yaml")

# §5.10.4 보호 필드 — PATCH 변경 불가
# 점 표기 경로 기준. 매칭 시 400 PROTECTED_FIELD.
# v0.2.17: glob 패턴 `[*]` 지원 — 배열 요소 일괄 매칭.
PROTECTED_FIELDS: tuple[str, ...] = (
    "llm.claude.api_key",
    "llm.gemini.api_key",
    "llm.claude.oauth_accounts[*].access_token",
    "nsfw.age_verified",
)

# §5.10.1 응답 마스킹 대상 (민감 필드)
# v0.2.17: glob 패턴 `[*]` 지원.
_MASKED_FIELDS: tuple[str, ...] = (
    "llm.claude.api_key",
    "llm.gemini.api_key",
    "llm.claude.oauth_accounts[*].access_token",
)
_MASKED_VALUE = "***MASKED***"

# OAuth 토큰 유효 기간 (claude setup-token 발급 토큰 1년 만료).
_OAUTH_TOKEN_TTL_DAYS = 365


class ProtectedFieldError(ValueError):
    """PATCH 요청이 보호 필드를 변경하려 할 때."""

    def __init__(self, field: str) -> None:
        super().__init__(f"protected field: {field}")
        self.field = field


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

    # ────────────────────────────────────────────────────────────────
    # GET /settings — API_SPEC §5.10.1
    # ────────────────────────────────────────────────────────────────

    def export_masked(self) -> dict[str, Any]:
        """민감 필드를 마스킹한 dict 반환. API_SPEC §5.10.1 응답 포맷.

        API 키는 빈 문자열이라도 마스킹 처리해 UI에 raw 노출을 차단.
        v0.2.17: oauth_accounts[].access_token도 glob 패턴으로 일괄 마스킹.
        """
        raw = self._settings.model_dump(mode="json")
        for path in _MASKED_FIELDS:
            _apply_glob(raw, path, lambda _v: _MASKED_VALUE)
        return raw

    # ────────────────────────────────────────────────────────────────
    # PATCH /settings — API_SPEC §5.10.2 / §5.10.3
    # ────────────────────────────────────────────────────────────────

    def patch(self, partial: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
        """부분 갱신. 중첩 객체는 깊이 머지.

        Args:
            partial: 갱신할 키-값 트리. 점 표기 또는 객체 머지 둘 다 허용.

        Returns:
            (updated_settings_dict, updated_fields)
            - updated_settings_dict: 마스킹된 전체 설정 (PATCH 응답 본문용)
            - updated_fields: 변경된 점 표기 경로 리스트

        Raises:
            ProtectedFieldError: 보호 필드 변경 시도 시.
            pydantic.ValidationError: 타입 불일치 시.
        """
        # 1. 점 표기 → 객체 트리 정규화
        normalized = _normalize_dotted_keys(partial)

        # 2. 보호 필드 검사 (glob 패턴 포함)
        # api_key 마스킹된 값은 무시 (PATCH 본문에서 명시 시만 차단).
        for path in _MASKED_FIELDS:
            if _glob_path_has_match(normalized, path):
                raise ProtectedFieldError(path)
        for path in PROTECTED_FIELDS:
            if _glob_path_has_match(normalized, path):
                raise ProtectedFieldError(path)

        # 3. 머지
        before = self._settings.model_dump(mode="json")
        merged = _deep_merge(copy.deepcopy(before), normalized)

        # 4. 검증 (pydantic ValidationError가 호출자로 전파됨)
        new_settings = AppSettings(**merged)

        # 5. 변경 필드 추적
        updated_fields = _diff_dotted(before, new_settings.model_dump(mode="json"))

        # 6. 반영
        self._settings = new_settings
        self.save_to_file()

        # 7. 마스킹된 응답
        return self.export_masked(), updated_fields

    # ────────────────────────────────────────────────────────────────
    # 파일 영속화
    # ────────────────────────────────────────────────────────────────

    def save_to_file(self, path: Optional[Path] = None) -> None:
        """현재 설정을 config.yaml에 저장 (마스킹 없음, 원본 그대로)."""
        target = path or self._path
        target.parent.mkdir(parents=True, exist_ok=True)
        data = self._settings.model_dump(mode="json")
        with open(target, "w", encoding="utf-8") as f:
            yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)
        logger.info("settings saved to %s", target)

    def updated_at_now(self) -> datetime:
        """PATCH 응답의 updated_at 생성. UTC."""
        return datetime.now(timezone.utc)

    # ────────────────────────────────────────────────────────────────
    # OAuth 계정 관리 (v0.2.17 dual-auth)
    # ────────────────────────────────────────────────────────────────

    def patch_oauth_account_add(self, label: str, access_token: str) -> ClaudeOAuthAccount:
        """OAuth 계정 신규 등록.

        - `account_id`는 uuid v4 자동 생성.
        - `issued_at`은 현재 시각, `expires_at`은 +365일 자동 부여.
        - 영속화는 본 메서드 내에서 save_to_file까지 수행.
        - 보호 필드 검사 우회 (정상 등록 경로이므로 PROTECTED_FIELDS 통과).

        Returns:
            등록된 ClaudeOAuthAccount (응답 페이로드 구성용).
        """
        now = datetime.now(timezone.utc)
        account = ClaudeOAuthAccount(
            account_id=str(uuid.uuid4()),
            label=label,
            access_token=access_token,
            issued_at=now,
            expires_at=now + timedelta(days=_OAUTH_TOKEN_TTL_DAYS),
        )
        new_accounts = list(self._settings.llm.claude.oauth_accounts) + [account]
        self._settings.llm.claude.oauth_accounts = new_accounts
        self.save_to_file()
        logger.info("OAuth 계정 등록: account_id=%s label=%s", account.account_id, label)
        return account

    def patch_oauth_account_delete(self, account_id: str) -> bool:
        """OAuth 계정 삭제.

        - 활성 계정이면 active_oauth_account_id를 None으로 설정 (auth_mode는 보존).
        - 영속화 수행.

        Returns:
            삭제 성공 여부 (계정 미존재 시 False).
        """
        claude = self._settings.llm.claude
        remaining = [a for a in claude.oauth_accounts if a.account_id != account_id]
        if len(remaining) == len(claude.oauth_accounts):
            return False
        claude.oauth_accounts = remaining
        if claude.active_oauth_account_id == account_id:
            claude.active_oauth_account_id = None
            logger.info(
                "활성 OAuth 계정 삭제: active_oauth_account_id=None으로 해제 "
                "(auth_mode=%s 보존)",
                claude.auth_mode,
            )
        self.save_to_file()
        logger.info("OAuth 계정 삭제: account_id=%s", account_id)
        return True

    def get_oauth_account(self, account_id: str) -> ClaudeOAuthAccount | None:
        """account_id로 OAuth 계정 조회. 미존재 시 None."""
        for a in self._settings.llm.claude.oauth_accounts:
            if a.account_id == account_id:
                return a
        return None

    def set_active_oauth_account(self, account_id: str | None) -> None:
        """활성 OAuth 계정 설정 + 영속화. None 전달 시 비활성화."""
        self._settings.llm.claude.active_oauth_account_id = account_id
        self.save_to_file()

    def set_auth_mode(self, auth_mode: str) -> None:
        """auth_mode 설정 + 영속화. ClaudeAuthMode 값만 허용."""
        # pydantic 재검증을 위해 모델 재생성.
        claude = self._settings.llm.claude.model_copy(update={"auth_mode": auth_mode})
        self._settings.llm.claude = claude
        self.save_to_file()

    # ────────────────────────────────────────────────────────────────
    # 내부
    # ────────────────────────────────────────────────────────────────

    def _load(self) -> AppSettings:
        if self._path.exists():
            with open(self._path, encoding="utf-8") as f:
                raw = yaml.safe_load(f) or {}
            return AppSettings(**raw)
        return AppSettings()


# ────────────────────────────────────────────────────────────────
# 헬퍼: dict 트리 조작 (점 표기, 머지, diff)
# ────────────────────────────────────────────────────────────────


def _normalize_dotted_keys(d: dict[str, Any]) -> dict[str, Any]:
    """{"a.b": 1, "c": {"d": 2}} → {"a": {"b": 1}, "c": {"d": 2}}."""
    out: dict[str, Any] = {}
    for k, v in d.items():
        if "." in k:
            _set_by_path(out, k, v)
        elif isinstance(v, dict):
            nested = _normalize_dotted_keys(v)
            if k in out and isinstance(out[k], dict):
                out[k] = _deep_merge(out[k], nested)
            else:
                out[k] = nested
        else:
            out[k] = v
    return out


def _set_by_path(d: dict[str, Any], path: str, value: Any) -> None:
    keys = path.split(".")
    cur: dict[str, Any] = d
    for k in keys[:-1]:
        nxt = cur.get(k)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[k] = nxt
        cur = nxt
    cur[keys[-1]] = value


def _has_path(d: dict[str, Any], path: str) -> bool:
    keys = path.split(".")
    cur: Any = d
    for k in keys:
        if not isinstance(cur, dict) or k not in cur:
            return False
        cur = cur[k]
    return True


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """override를 base에 깊이 머지. base를 직접 변경."""
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            base[k] = _deep_merge(base[k], v)
        else:
            base[k] = v
    return base


def _diff_dotted(
    before: dict[str, Any], after: dict[str, Any], prefix: str = ""
) -> list[str]:
    """변경된 leaf 경로(점 표기) 리스트 반환."""
    paths: list[str] = []
    keys = set(before.keys()) | set(after.keys())
    for k in keys:
        path = f"{prefix}.{k}" if prefix else k
        b = before.get(k)
        a = after.get(k)
        if isinstance(b, dict) and isinstance(a, dict):
            paths.extend(_diff_dotted(b, a, path))
        elif b != a:
            paths.append(path)
    return sorted(paths)


# ────────────────────────────────────────────────────────────────
# 글로브 경로 헬퍼 (v0.2.17 dual-auth)
# 정적 점표기 + `[*]` 배열 인덱스 매칭 모두 지원
# ────────────────────────────────────────────────────────────────


def _split_glob_segments(path: str) -> list[str]:
    """`a.b[*].c` → ["a", "b", "[*]", "c"] / `a.b` → ["a", "b"]."""
    segments: list[str] = []
    for part in path.split("."):
        if "[*]" in part:
            key, _, _rest = part.partition("[*]")
            if key:
                segments.append(key)
            segments.append("[*]")
        else:
            segments.append(part)
    return segments


def _glob_path_has_match(d: Any, path: str) -> bool:
    """글로브 패턴 포함 경로의 매칭 노드가 d 안에 존재하는지.

    `[*]` 세그먼트는 리스트 임의 원소를 매칭. 매칭되는 리프가 1개라도 있으면 True.
    """
    segments = _split_glob_segments(path)
    return _glob_recurse_exists(d, segments)


def _glob_recurse_exists(node: Any, segments: list[str]) -> bool:
    if not segments:
        return True
    head, *rest = segments
    if head == "[*]":
        if not isinstance(node, list):
            return False
        return any(_glob_recurse_exists(item, rest) for item in node)
    if isinstance(node, dict) and head in node:
        return _glob_recurse_exists(node[head], rest)
    return False


def _apply_glob(node: Any, path: str, transform) -> None:
    """글로브 경로 매칭 리프 값을 transform 결과로 치환 (in-place).

    리프가 dict의 leaf 값일 때만 치환. 매칭되는 경로가 없으면 no-op (실패하지 않음).
    """
    segments = _split_glob_segments(path)
    _glob_recurse_apply(node, segments, transform)


def _glob_recurse_apply(node: Any, segments: list[str], transform) -> None:
    if not segments:
        return
    head, *rest = segments
    if head == "[*]":
        if isinstance(node, list):
            for item in node:
                _glob_recurse_apply(item, rest, transform)
        return
    if not isinstance(node, dict):
        return
    if head not in node:
        return
    if not rest:
        node[head] = transform(node[head])
        return
    _glob_recurse_apply(node[head], rest, transform)
