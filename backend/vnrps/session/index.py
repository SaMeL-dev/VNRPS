"""Session Index — `sessions_index.json` 메타 인덱스 영속화 모듈.

11-A 후속 결정 (사용자 Q3 → 옵션 B):
도메인 특성 (Penumbra 자산 발굴 + Branch 메인 차별점)으로 인해 세션 수 N≥100
도달 시점이 빠르고, 매 GET /sessions마다 폴더 스캔 + N×DB 조회는 비용이 큼.
세션 메타를 별도 JSON 인덱스로 미러링하여 즉시 응답 가능.

위치:
  ``stories/{story_id}/users/{user_id}/sessions_index.json``

스키마 (schema_version=1)::

  {
    "schema_version": 1,
    "updated_at": "<ISO8601>",
    "sessions": [
      {
        "session_id": "<uuid>",
        "title": "...",
        "thumbnail_path": "scene_cache/42.png" | null,
        "turn_count": 0,
        "current_day": 1,
        "last_played_at": "<ISO8601>",
        "created_at": "<ISO8601>",
        "parent_session_id": null | "<uuid>",
        "branched_from_turn_id": null | int,
      }
    ],
    "broken_folders": ["<session_id>", ...]   # optional, QA round 6 추가
  }

``broken_folders`` 는 디스크에는 세션 폴더가 있지만 ``session.db`` 에 sessions row가
없는 폴더 목록. read_all의 drift 검사 시 비교 대상에서 제외하여 매 호출 rebuild
무한 트리거를 막기 위한 캐시. 사용자가 폴더 정리 후 자동 갱신된다.

설계 결정:
- DB 스키마 변경 없음 (Forbidden 5 정합)
- 단일 사용자 환경 → 파일 잠금 불필요. 다만 atomic write (tmp + os.replace) 보장
- 인덱스 동기화 실패는 best-effort. 메인 응답은 성공 처리하고 인덱스는 다음 호출에서
  rebuild로 회복 가능
- 인덱스 파일 부재 / 깨짐 시 자동 rebuild + save (회복 fallback)

본 모듈은 DB 스키마에 손대지 않으므로 backend-agent 단독 책임 영역.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)


SCHEMA_VERSION = 1
INDEX_FILENAME = "sessions_index.json"


# ──────────────────────────────────────────────
# 경로 계산
# ──────────────────────────────────────────────


def _index_path(
    story_id: str,
    user_id: str,
    stories_root: Path = Path("stories"),
) -> Path:
    """인덱스 파일 절대 경로 (`stories/{story}/users/{user}/sessions_index.json`)."""
    return stories_root / story_id / "users" / user_id / INDEX_FILENAME


def _sessions_root(
    story_id: str,
    user_id: str,
    stories_root: Path = Path("stories"),
) -> Path:
    return stories_root / story_id / "users" / user_id / "sessions"


# ──────────────────────────────────────────────
# 직렬화 헬퍼
# ──────────────────────────────────────────────


def _to_iso(value: Any) -> Optional[str]:
    """datetime/str → ISO8601 문자열. None은 None 유지."""
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    if isinstance(value, str):
        return value
    return str(value)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ──────────────────────────────────────────────
# load / save (atomic)
# ──────────────────────────────────────────────


def load(
    story_id: str,
    user_id: str,
    stories_root: Path = Path("stories"),
) -> Optional[dict]:
    """인덱스 JSON 로드. 없거나 파싱 불가하면 None."""
    path = _index_path(story_id, user_id, stories_root)
    if not path.exists():
        return None
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        logger.warning(
            "sessions_index 로드 실패 — rebuild 권장 (story=%s user=%s): %s",
            story_id,
            user_id,
            e,
        )
        return None

    if not isinstance(data, dict):
        logger.warning("sessions_index 구조 오류 (dict 아님): story=%s", story_id)
        return None

    # schema_version 호환성 가드 (현재 1만 지원)
    if data.get("schema_version") != SCHEMA_VERSION:
        logger.warning(
            "sessions_index schema_version 불일치 — rebuild 권장 (story=%s expected=%s got=%s)",
            story_id,
            SCHEMA_VERSION,
            data.get("schema_version"),
        )
        return None

    if not isinstance(data.get("sessions"), list):
        return None

    return data


def save(
    story_id: str,
    user_id: str,
    index_dict: dict,
    stories_root: Path = Path("stories"),
) -> None:
    """인덱스 JSON 영속화 (atomic write: tmp 후 os.replace).

    크래시 시 부분 쓰기 방지. 부모 폴더가 없으면 생성.
    """
    path = _index_path(story_id, user_id, stories_root)
    path.parent.mkdir(parents=True, exist_ok=True)

    # schema_version / updated_at 보장
    index_dict.setdefault("schema_version", SCHEMA_VERSION)
    index_dict["updated_at"] = _now_iso()
    index_dict.setdefault("sessions", [])

    # tempfile은 같은 디렉토리에 만들어야 os.replace가 cross-device 에러를 회피
    fd, tmp_path = tempfile.mkstemp(
        prefix=".sessions_index_", suffix=".json.tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(index_dict, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, str(path))
    except Exception:
        # 실패 시 tmp 정리 시도
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


# ──────────────────────────────────────────────
# 엔트리 정규화
# ──────────────────────────────────────────────


def normalize_entry(
    *,
    session_id: str,
    title: str,
    thumbnail_path: Optional[str],
    turn_count: int,
    current_day: int,
    last_played_at: Any,
    created_at: Any,
    parent_session_id: Optional[str] = None,
    branched_from_turn_id: Optional[int] = None,
) -> dict:
    """SessionIndex의 sessions[] 원소 표준 형식 생성."""
    return {
        "session_id": session_id,
        "title": title,
        "thumbnail_path": thumbnail_path,
        "turn_count": int(turn_count or 0),
        "current_day": int(current_day or 1),
        "last_played_at": _to_iso(last_played_at) or _now_iso(),
        "created_at": _to_iso(created_at) or _now_iso(),
        "parent_session_id": parent_session_id,
        "branched_from_turn_id": branched_from_turn_id,
    }


# ──────────────────────────────────────────────
# upsert / remove
# ──────────────────────────────────────────────


def upsert_session(
    story_id: str,
    user_id: str,
    entry: dict,
    stories_root: Path = Path("stories"),
) -> None:
    """sessions[] 안에서 session_id 매칭 row 갱신 또는 추가.

    인덱스 파일 부재 시 새 인덱스 생성. session_id 누락 entry는 무시한다.
    """
    session_id = entry.get("session_id")
    if not session_id:
        logger.warning("upsert_session: session_id 누락된 엔트리 무시")
        return

    data = load(story_id, user_id, stories_root) or {
        "schema_version": SCHEMA_VERSION,
        "sessions": [],
    }
    sessions = data.get("sessions") or []
    replaced = False
    new_sessions = []
    for row in sessions:
        if row.get("session_id") == session_id:
            new_sessions.append(entry)
            replaced = True
        else:
            new_sessions.append(row)
    if not replaced:
        new_sessions.append(entry)

    data["sessions"] = new_sessions
    save(story_id, user_id, data, stories_root)


def remove_session(
    story_id: str,
    user_id: str,
    session_id: str,
    stories_root: Path = Path("stories"),
) -> None:
    """sessions[] 안에서 session_id 매칭 row 제거. 부재 시 no-op.

    ``broken_folders`` 에 같은 session_id가 등록되어 있다면 함께 제거한다.
    DELETE 후 다음 read_all에서 다시 broken으로 검출되어 잔존하는 케이스를 막기 위함.
    """
    data = load(story_id, user_id, stories_root)
    if data is None:
        return
    sessions = data.get("sessions") or []
    new_sessions = [row for row in sessions if row.get("session_id") != session_id]
    broken = data.get("broken_folders") or []
    new_broken = [sid for sid in broken if sid != session_id]
    sessions_changed = len(new_sessions) != len(sessions)
    broken_changed = len(new_broken) != len(broken)
    if not (sessions_changed or broken_changed):
        return
    data["sessions"] = new_sessions
    if broken_changed:
        data["broken_folders"] = new_broken
    save(story_id, user_id, data, stories_root)


def read_broken_folders(
    story_id: str,
    user_id: str,
    stories_root: Path = Path("stories"),
) -> set[str]:
    """`sessions_index.json` 의 broken_folders 캐시를 set으로 반환.

    인덱스 부재·키 부재 시 빈 set. POST /sessions의 "빈 세션 재사용" 분기에서
    sessions row가 없는 부서진 폴더를 후보에서 제외하는 용도.
    """
    data = load(story_id, user_id, stories_root)
    if data is None:
        return set()
    raw = data.get("broken_folders") or []
    if not isinstance(raw, list):
        return set()
    return {str(sid) for sid in raw if sid}


# ──────────────────────────────────────────────
# rebuild — 폴더 스캔 + DB 조회로 인덱스 재구성
# ──────────────────────────────────────────────


async def rebuild(
    story_id: str,
    user_id: str,
    get_db_session_factory,
    stories_root: Path = Path("stories"),
) -> dict:
    """폴더 스캔 + 각 session.db 조회로 인덱스 재구성.

    Parameters
    ----------
    get_db_session_factory : Callable[[str, str, str], Awaitable[Callable]]
        ``svc.get_db_session_factory(story_id, user_id, session_id)`` 함수. 의존성 역전
        목적으로 호출자가 주입. 본 모듈이 deps.py 또는 SessionsRepository에 직접
        의존하지 않도록 한다.

    Returns
    -------
    dict
        저장된 인덱스 dict.
    """
    # 지연 임포트 (런타임 순환 회피)
    from vnrps.db.repositories.sessions_repo import SessionsRepository
    from vnrps.db.repositories.turns_repo import TurnsRepository

    sessions_root = _sessions_root(story_id, user_id, stories_root)
    entries: list[dict] = []

    if sessions_root.exists():
        for child in sessions_root.iterdir():
            if not child.is_dir():
                continue
            if not (child / "session.db").exists():
                continue
            session_id = child.name
            try:
                factory = await get_db_session_factory(story_id, user_id, session_id)
            except Exception as e:  # noqa: BLE001
                logger.warning(
                    "rebuild: session=%s engine init 실패 — 스킵: %s", session_id, e
                )
                continue

            try:
                async with factory() as db:
                    sessions_repo = SessionsRepository(db)
                    turns_repo = TurnsRepository(db)
                    meta = await sessions_repo.get(session_id)
                    if meta is None:
                        continue

                    current_day = 1
                    current_turn_id = await turns_repo.get_current_turn_id(session_id)
                    if current_turn_id >= 0:
                        last_turn = await turns_repo.get(session_id, current_turn_id)
                        if last_turn:
                            current_day = last_turn.get("day") or 1

                    entries.append(
                        normalize_entry(
                            session_id=meta["session_id"],
                            title=meta["title"],
                            thumbnail_path=meta.get("thumbnail_path"),
                            turn_count=meta.get("turn_count") or 0,
                            current_day=current_day,
                            last_played_at=meta.get("last_played_at"),
                            created_at=meta.get("created_at"),
                            parent_session_id=meta.get("parent_session_id"),
                            branched_from_turn_id=meta.get("branched_from_turn_id"),
                        )
                    )
            except Exception as e:  # noqa: BLE001
                logger.warning(
                    "rebuild: session=%s read 실패 — 스킵: %s", session_id, e
                )
                continue

    data = {
        "schema_version": SCHEMA_VERSION,
        "sessions": entries,
    }
    save(story_id, user_id, data, stories_root)
    return data


# ──────────────────────────────────────────────
# 디스크 폴더 스캔 — 인덱스/디스크 정합 확인 (drift 탐지)
# ──────────────────────────────────────────────


def _scan_disk_session_ids(
    story_id: str,
    user_id: str,
    stories_root: Path = Path("stories"),
) -> set[str]:
    """`sessions/` 폴더 안의 세션 폴더 ID 집합. ``session.db`` 존재 폴더만."""
    root = _sessions_root(story_id, user_id, stories_root)
    if not root.exists():
        return set()
    result: set[str] = set()
    for child in root.iterdir():
        if not child.is_dir():
            continue
        if not (child / "session.db").exists():
            continue
        result.add(child.name)
    return result


def _index_drift(
    indexed_sessions: list[dict],
    disk_session_ids: set[str],
) -> bool:
    """인덱스 entry 집합과 디스크 폴더 집합의 불일치 여부.

    True면 rebuild 필요. 다음 두 케이스를 잡는다.
    - 디스크에 폴더가 있는데 인덱스에 entry 없음 (레거시 세션, 인덱스 누락 버그)
    - 인덱스에 entry가 있는데 디스크 폴더 없음 (외부 수동 삭제)
    """
    indexed_ids = {row.get("session_id") for row in indexed_sessions if row.get("session_id")}
    return indexed_ids != disk_session_ids


# ──────────────────────────────────────────────
# read_all — GET /sessions의 핵심 경로
# ──────────────────────────────────────────────


async def read_all(
    story_id: str,
    user_id: str,
    get_db_session_factory,
    stories_root: Path = Path("stories"),
) -> list[dict]:
    """인덱스 파일 사용. 없거나 깨졌으면 자동 rebuild + save 후 반환.

    추가 자기 치유 (QA round 6, 2026-06-16):
    인덱스 파일이 존재하더라도 디스크 폴더 집합과 인덱스 entry 집합이 어긋나면
    rebuild를 트리거한다. 이는 다음 두 시나리오를 모두 해소한다.
    - 레거시 세션 (11-A 인덱스 도입 이전 생성)이 인덱스에 누락된 경우
    - 외부 수동 삭제·복원으로 인덱스가 stale한 경우

    rebuild는 디스크 listdir + 각 session.db SELECT 1회로 비용이 낮고,
    drift가 없을 때는 트리거되지 않으므로 핫 패스 영향은 미미.

    반환은 sessions[] (정렬 없음 — 호출자가 정렬·제한 처리).
    """
    data = load(story_id, user_id, stories_root)
    if data is None:
        data = await rebuild(story_id, user_id, get_db_session_factory, stories_root)
        return data.get("sessions") or []

    # 정합 확인: 인덱스 entry 집합 vs 디스크 폴더 집합
    # 단, 이전 rebuild에서 sessions row 없음으로 판정된 broken 폴더는 비교 대상에서 제외
    # (매 호출 rebuild 무한 트리거 회피).
    disk_ids = _scan_disk_session_ids(story_id, user_id, stories_root)
    skipped: set[str] = set(data.get("broken_folders") or [])
    effective_disk_ids = disk_ids - skipped

    indexed = data.get("sessions") or []
    if _index_drift(indexed, effective_disk_ids):
        indexed_ids = {
            row.get("session_id") for row in indexed if row.get("session_id")
        }
        missing_in_index = sorted(effective_disk_ids - indexed_ids)
        stale_in_index = sorted(indexed_ids - effective_disk_ids)
        logger.info(
            "sessions_index drift 감지 — 자동 rebuild (story=%s user=%s indexed=%d disk=%d "
            "missing=%s stale=%s)",
            story_id,
            user_id,
            len(indexed),
            len(effective_disk_ids),
            missing_in_index,
            stale_in_index,
        )
        data = await rebuild(story_id, user_id, get_db_session_factory, stories_root)
        rebuilt_ids = {
            row.get("session_id")
            for row in (data.get("sessions") or [])
            if row.get("session_id")
        }
        # rebuild 후에도 disk에 있지만 인덱스에 안 들어간 폴더 = sessions row가 없는 broken 폴더.
        # 다음 호출에서 drift 무한 트리거를 막기 위해 인덱스에 broken_folders로 박아둔다.
        broken_folders = sorted(disk_ids - rebuilt_ids)
        if broken_folders:
            logger.warning(
                "sessions_index: sessions row가 없는 broken 세션 폴더 감지 — 수동 정리 권장 "
                "(story=%s user=%s folders=%s)",
                story_id,
                user_id,
                broken_folders,
            )
            data["broken_folders"] = broken_folders
            save(story_id, user_id, data, stories_root)
        return data.get("sessions") or []

    return indexed
