"""Settings Manager — config.yaml 로드 + 런타임 접근 + PATCH 갱신.

API_SPEC §5.10 (GET /settings, PATCH /settings).
"""

from __future__ import annotations

import copy
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import yaml

from vnrps.schemas.settings import AppSettings

logger = logging.getLogger(__name__)

_DEFAULT_CONFIG_PATH = Path("config.yaml")

# §5.10.4 보호 필드 — PATCH 변경 불가
# 점 표기 경로 기준. 매칭 시 400 PROTECTED_FIELD.
PROTECTED_FIELDS: tuple[str, ...] = (
    "llm.claude.api_key",
    "llm.gemini.api_key",
    "nsfw.age_verified",
)

# §5.10.1 응답 마스킹 대상 (민감 필드)
_MASKED_FIELDS: tuple[str, ...] = (
    "llm.claude.api_key",
    "llm.gemini.api_key",
)
_MASKED_VALUE = "***MASKED***"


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
        """
        raw = self._settings.model_dump(mode="json")
        for path in _MASKED_FIELDS:
            _set_by_path(raw, path, _MASKED_VALUE)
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

        # 2. 보호 필드 검사
        for path in _MASKED_FIELDS:  # api_key 마스킹된 값은 무시 (PATCH 본문에서 명시 시만 차단)
            if _has_path(normalized, path):
                raise ProtectedFieldError(path)
        for path in PROTECTED_FIELDS:
            if _has_path(normalized, path):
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
