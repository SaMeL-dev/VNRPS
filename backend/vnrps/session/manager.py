"""Session Manager — 세션 생성·목록·메타 갱신 헬퍼.

API_SPEC §5.18~§5.20, §5.23 / SPEC.md S-17~S-19 / ARCHITECTURE §4.15.

세션 메타는 세션별 DB(`session.db`)에 분산 저장되어 있다. Manager는 라우터에
서 사용할 수 있는 다음 헬퍼를 제공한다.

  - iter_session_dirs(): 같은 user/story 하위 세션 폴더 순회
  - generate_auto_title(): "에피소드 N" 자동 제목 생성 (SPEC S-18 step 2)
  - resolve_thumbnail_url(): 작품 썸네일 상속 vs 사용자 지정 폴백 (ARCHITECTURE §4.15 E-2)
  - validate_thumbnail_path(): PATCH 시 썸네일 경로 검증 (API_SPEC §5.20.2)
  - list_thumbnails(): scene_cache의 영속화된 이미지 목록 (API_SPEC §5.23, v0.2.11 신규)

DB 트랜잭션·sessions 테이블 INSERT/UPDATE/DELETE는 라우터가 직접
`SessionsRepository`를 통해 수행한다 (db-agent 책임 영역 침범 회피).
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


class SessionManager:
    """세션 메타 도출용 순수 헬퍼.

    DB 의존성 없음. 라우터에서 `iter_session_dirs()` 결과를 받아 각 폴더의
    `session.db`에서 메타를 조회하는 흐름.
    """

    def __init__(self, stories_root: Path = Path("stories")) -> None:
        self._root = stories_root

    # ──────────────────────────────────────────────
    # 폴더 순회
    # ──────────────────────────────────────────────

    def sessions_root(self, story_id: str, user_id: str) -> Path:
        return self._root / story_id / "users" / user_id / "sessions"

    def session_dir(self, story_id: str, user_id: str, session_id: str) -> Path:
        return self.sessions_root(story_id, user_id) / session_id

    def iter_session_dirs(self, story_id: str, user_id: str) -> list[Path]:
        """user/story 하위 세션 폴더 리스트.

        - 폴더가 존재하지 않으면 빈 리스트.
        - 폴더 안에 session.db 가 있는 디렉토리만 반환.
        """
        root = self.sessions_root(story_id, user_id)
        if not root.exists():
            return []
        result: list[Path] = []
        for child in root.iterdir():
            if not child.is_dir():
                continue
            if not (child / "session.db").exists():
                continue
            result.append(child)
        return result

    def iter_all_story_dirs(self, user_id: str) -> list[Path]:
        """모든 작품 하위 세션 폴더 (story_id 무관). GET /sessions?story_id 미지정 케이스용."""
        if not self._root.exists():
            return []
        result: list[Path] = []
        for story_dir in self._root.iterdir():
            if not story_dir.is_dir():
                continue
            user_sessions_root = story_dir / "users" / user_id / "sessions"
            if not user_sessions_root.exists():
                continue
            for sess in user_sessions_root.iterdir():
                if sess.is_dir() and (sess / "session.db").exists():
                    result.append(sess)
        return result

    # ──────────────────────────────────────────────
    # 자동 제목 생성 (SPEC S-18 step 2)
    # ──────────────────────────────────────────────

    def generate_auto_title(self, existing_count: int) -> str:
        """"에피소드 N" 형식. existing_count는 현재 세션 카운트, +1해서 부여."""
        return f"에피소드 {existing_count + 1}"

    # ──────────────────────────────────────────────
    # 썸네일 URL 결정 (ARCHITECTURE §4.15 E-2 / API_SPEC §5.18.3 노트)
    # ──────────────────────────────────────────────

    def resolve_thumbnail_url(
        self,
        story_id: str,
        session_id: str,
        thumbnail_path: Optional[str],
        cover_image: Optional[str],
    ) -> Optional[str]:
        """세션 카드용 thumbnail_url 도출.

        - thumbnail_path가 None이면 작품 썸네일 상속 (`/stories/{story_id}/{cover_image}`)
        - thumbnail_path가 설정됨 → scene_cache의 turn_id 기반 URL (`/sessions/{session_id}/scene/image/{turn_id}`)

        scene_image URL 생성 규칙: API_SPEC §5.18.3 예시
          "thumbnail_path": "scene_cache/038.png"  →  "/sessions/.../scene/image/38"
        """
        if thumbnail_path:
            turn_id = self._extract_turn_id_from_thumbnail(thumbnail_path)
            if turn_id is not None:
                return f"/sessions/{session_id}/scene/image/{turn_id}"
            # 정상 패턴이 아니면 파일 경로 그대로 URL화
            return f"/stories/{story_id}/users/local/sessions/{session_id}/{thumbnail_path}"

        if cover_image:
            return f"/stories/{story_id}/{cover_image}"
        return None

    @staticmethod
    def _extract_turn_id_from_thumbnail(thumbnail_path: str) -> Optional[int]:
        """`scene_cache/038.png` 패턴에서 turn_id 추출. `_regen_` 제외."""
        if "_regen_" in thumbnail_path:
            return None
        m = re.search(r"(?:^|/)(\d+)\.png$", thumbnail_path)
        if m:
            return int(m.group(1))
        return None

    # ──────────────────────────────────────────────
    # 썸네일 경로 검증 (API_SPEC §5.20.2)
    # ──────────────────────────────────────────────

    def validate_thumbnail_path(
        self,
        story_id: str,
        user_id: str,
        session_id: str,
        thumbnail_path: str,
    ) -> tuple[bool, Optional[str], Optional[str]]:
        """PATCH /sessions/{id} 썸네일 변경 시 검증.

        반환: (ok, error_code, error_message)
          - ok=True / (None, None): 통과
          - ok=False / ("INVALID_THUMBNAIL", ...): _regen_ 패턴 파일
          - ok=False / ("CROSS_SESSION_THUMBNAIL", ...): 다른 세션 경로
          - ok=False / ("IMAGE_NOT_FOUND", ...): 파일 부재
        """
        # 1) _regen_ 패턴 차단 (휘발성 이미지)
        if "_regen_" in thumbnail_path:
            return (
                False,
                "INVALID_THUMBNAIL",
                "재생성 휘발성 이미지(_regen_)는 썸네일로 지정할 수 없습니다.",
            )

        # 2) 절대 경로 또는 상위 디렉토리(..) 차단 → 다른 세션 경로 가능성
        normalized = thumbnail_path.replace("\\", "/")
        if normalized.startswith("/") or ".." in normalized.split("/"):
            return (
                False,
                "CROSS_SESSION_THUMBNAIL",
                "다른 세션 또는 작품 영역의 경로는 사용할 수 없습니다.",
            )

        # 3) 세션 폴더 내부 파일 존재 여부
        session_dir = self.session_dir(story_id, user_id, session_id)
        target = (session_dir / thumbnail_path).resolve()
        try:
            session_dir_resolved = session_dir.resolve()
        except OSError:
            return False, "IMAGE_NOT_FOUND", "세션 폴더를 찾을 수 없습니다."

        # 경로 escape 차단
        try:
            target.relative_to(session_dir_resolved)
        except ValueError:
            return (
                False,
                "CROSS_SESSION_THUMBNAIL",
                "세션 폴더 외부 경로는 사용할 수 없습니다.",
            )

        if not target.exists():
            return False, "IMAGE_NOT_FOUND", f"이미지를 찾을 수 없습니다: {thumbnail_path}"

        return True, None, None

    # ──────────────────────────────────────────────
    # 영속화된 썸네일 목록 (API_SPEC §5.23)
    # ──────────────────────────────────────────────

    # `{turn_id}.png` 형식만 매치, `_regen_` 접미사는 제외 (Forbidden 7 정합)
    _THUMBNAIL_RE = re.compile(r"^(\d+)\.png$")

    def list_thumbnails(
        self,
        story_id: str,
        user_id: str,
        session_id: str,
    ) -> Optional[list[dict]]:
        """세션의 scene_cache 영속화된 이미지 목록 — API_SPEC §5.23.

        반환:
          - None: 세션 폴더 자체가 없음 → 라우터는 404 SESSION_NOT_FOUND 응답
          - []: scene_cache 폴더가 없거나 매치되는 파일 0개 → 200 + 빈 배열
          - list[dict]: turn_id 오름차순 정렬된 후보 목록

        각 dict 구조:
          {
            "turn_id": int,
            "filename": "{turn_id}.png",
            "image_url": "/scene/image/{turn_id}",
            "created_at": datetime (mtime, UTC),
          }
        """
        session_dir = self.session_dir(story_id, user_id, session_id)
        if not session_dir.exists():
            return None

        scene_cache_dir = session_dir / "scene_cache"
        if not scene_cache_dir.exists() or not scene_cache_dir.is_dir():
            return []

        items: list[dict] = []
        for child in scene_cache_dir.iterdir():
            if not child.is_file():
                continue
            match = self._THUMBNAIL_RE.match(child.name)
            if match is None:
                # `{turn_id}_regen_*.png` 및 기타 형식 제외 (Forbidden 7)
                continue
            turn_id = int(match.group(1))
            try:
                mtime = child.stat().st_mtime
                created_at = datetime.fromtimestamp(mtime, tz=timezone.utc)
            except OSError:
                # 통계 실패 시 현재 시각으로 대체 (응답 유지)
                created_at = datetime.now(timezone.utc)

            items.append(
                {
                    "turn_id": turn_id,
                    "filename": child.name,
                    "image_url": f"/scene/image/{turn_id}",
                    "created_at": created_at,
                }
            )

        items.sort(key=lambda x: x["turn_id"])
        return items
