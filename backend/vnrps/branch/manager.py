"""Branch Manager — 분기 세션 생성 (API_SPEC §5.17 / ARCHITECTURE §4.15).

S-13 시나리오:
1. UUID v4 new_session_id 발급 + branch_started SSE
2. 폴더 생성
3. SQLite 복사 (turns + memory 4계층): 부모 DB → 새 DB 크로스-DB INSERT
4. ChromaDB 복사 (shutil.copytree)
5. scene_cache 복사 (turn_id <= from_turn_id, _regen_ 제외)
6. sessions 테이블 새 row INSERT (새 DB + 부모 DB 양쪽)
7. sessions_index.json 동기화 (11-A 후속 — 옵션 B)
8. branch_completed SSE + 새 세션 메타 반환

실패 시:
- branch_failed SSE
- 부분 생성된 폴더 자동 cleanup (shutil.rmtree)

크로스-DB 복사 전략:
  TurnsRepository.copy_across_db() + MemoryRepository.copy_across_db() 사용.
  commit()은 호출자(본 클래스)가 책임.
"""

from __future__ import annotations

import logging
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from vnrps.db.repositories.memory_repo import MemoryRepository
from vnrps.db.repositories.sessions_repo import SessionsRepository
from vnrps.db.repositories.turns_repo import TurnsRepository
from vnrps.schemas.sse import (
    BranchCompletedPayload,
    BranchFailedPayload,
    BranchProgressPayload,
    BranchStartedPayload,
    ErrorPayload,
)
from vnrps.session import index as session_index
from vnrps.sse.emitter import SSEEmitter

logger = logging.getLogger(__name__)


class BranchManager:
    """분기 세션 생성 로직 담당.

    새 세션의 DB 엔진 초기화는 이 클래스 내에서 직접 처리.
    크로스-DB 복사는 TurnsRepository.copy_across_db() / MemoryRepository.copy_across_db()를
    통해 수행. commit()은 본 클래스가 책임.
    """

    def __init__(
        self,
        parent_turns_repo: TurnsRepository,
        parent_memory_repo: MemoryRepository,
        parent_sessions_repo: SessionsRepository,
        stories_base_dir: Path,
        db_path_template: str,
    ) -> None:
        self._turns = parent_turns_repo
        self._memory = parent_memory_repo
        self._sessions = parent_sessions_repo
        self._stories_base = stories_base_dir
        self._db_template = db_path_template

    async def process_branch(
        self,
        emitter: SSEEmitter,
        story_id: str,
        user_id: str,
        parent_session_id: str,
        from_turn_id: int,
        new_session_title: str | None,
    ) -> None:
        """분기 생성 파이프라인 전체 실행."""
        started_at = datetime.now(timezone.utc)

        # ── 1. 분기점 turn 존재 확인 ──
        from_turn = await self._turns.get(parent_session_id, from_turn_id)
        if from_turn is None:
            await emitter.emit_error(
                ErrorPayload(
                    stage="branch",
                    code="TURN_NOT_FOUND",
                    message=f"from_turn_id={from_turn_id}에 해당하는 턴을 찾을 수 없습니다.",
                    fatal=True,
                )
            )
            await emitter.emit_branch_failed(
                BranchFailedPayload(
                    new_session_id="",
                    failed_stage="validation",
                    code="TURN_NOT_FOUND",
                    message=f"from_turn_id={from_turn_id}에 해당하는 턴을 찾을 수 없습니다.",
                    rolled_back=False,
                    failed_at=datetime.now(timezone.utc),
                )
            )
            return

        # ── 2. 새 session_id 발급 (UUID v4) ──
        new_session_id = str(uuid.uuid4())

        if not new_session_title:
            parent_meta = await self._sessions.get(parent_session_id)
            parent_title = parent_meta["title"] if parent_meta else "에피소드"
            new_session_title = f"{parent_title} (분기 @{from_turn_id})"

        await emitter.emit_branch_started(
            BranchStartedPayload(
                new_session_id=new_session_id,
                from_turn_id=from_turn_id,
                parent_session_id=parent_session_id,
                started_at=started_at,
            )
        )

        new_session_dir = (
            self._stories_base / story_id / "users" / user_id / "sessions" / new_session_id
        )
        partial_created = False

        try:
            # ── 3. 폴더 생성 ──
            new_session_dir.mkdir(parents=True, exist_ok=True)
            partial_created = True

            # ── 4. SQLite 복사 (copy_db 단계) ──
            await emitter.emit_branch_progress(
                BranchProgressPayload(
                    stage="copy_db",
                    progress=0.10,
                    message="SQLite 데이터 복사 중...",
                )
            )

            new_db_path = Path(
                self._db_template.format(
                    story=story_id, user=user_id, session=new_session_id
                )
            )
            new_db_path.parent.mkdir(parents=True, exist_ok=True)

            # 새 DB 초기화 + 스키마 적용
            from vnrps.db.engine import init_engine, make_session_factory
            from vnrps.db.models import Session

            new_engine = await init_engine(new_db_path)
            new_factory = make_session_factory(new_engine)

            async with new_factory() as new_db:
                # turns 크로스-DB 복사 (TurnsRepository.copy_across_db 인터페이스 사용)
                turns_count = await self._turns.copy_across_db(
                    target_session=new_db,
                    source_session_id=parent_session_id,
                    target_session_id=new_session_id,
                    until_turn_id=from_turn_id,
                )

                await emitter.emit_branch_progress(
                    BranchProgressPayload(
                        stage="copy_db",
                        progress=0.25,
                        message=f"turns {turns_count}개 복사 완료.",
                    )
                )

                # 메모리 4계층 크로스-DB 복사 (MemoryRepository.copy_across_db 인터페이스 사용)
                memory_counts = await self._memory.copy_across_db(
                    target_session=new_db,
                    source_session_id=parent_session_id,
                    target_session_id=new_session_id,
                )

                await emitter.emit_branch_progress(
                    BranchProgressPayload(
                        stage="copy_db",
                        progress=0.45,
                        message=(
                            f"메모리 4계층 복사 완료 "
                            f"(short_term={memory_counts.get('short_term', 0)}, "
                            f"long_term={memory_counts.get('long_term', 0)}, "
                            f"relations={memory_counts.get('relations', 0)}, "
                            f"goals={memory_counts.get('goals', 0)})."
                        ),
                    )
                )

                # 새 DB sessions 테이블 INSERT
                await emitter.emit_branch_progress(
                    BranchProgressPayload(
                        stage="register_session",
                        progress=0.50,
                        message="세션 메타 준비 중...",
                    )
                )

                new_session_row = Session(
                    session_id=new_session_id,
                    story_id=story_id,
                    user_id=user_id,
                    title=new_session_title,
                    parent_session_id=parent_session_id,
                    branched_from_turn_id=from_turn_id,
                    turn_count=turns_count,
                )
                new_db.add(new_session_row)

                # commit()은 호출자 책임 (db-agent 설계: "commit()은 호출자가 책임진다")
                await new_db.commit()

            await new_engine.dispose()

            # ── 5. ChromaDB 복사 (copy_chroma_db 단계) ──
            await emitter.emit_branch_progress(
                BranchProgressPayload(
                    stage="copy_chroma_db",
                    progress=0.55,
                    message="벡터 DB 복사 중...",
                )
            )

            parent_chroma = (
                self._stories_base / story_id / "users" / user_id
                / "sessions" / parent_session_id / "chroma_db"
            )
            new_chroma = new_session_dir / "chroma_db"

            if parent_chroma.exists():
                shutil.copytree(str(parent_chroma), str(new_chroma), dirs_exist_ok=False)

            await emitter.emit_branch_progress(
                BranchProgressPayload(
                    stage="copy_chroma_db",
                    progress=0.75,
                    message="벡터 DB 복사 완료.",
                )
            )

            # ── 6. scene_cache 복사 (copy_scene_cache 단계) ──
            await emitter.emit_branch_progress(
                BranchProgressPayload(
                    stage="copy_scene_cache",
                    progress=0.80,
                    message="이미지 캐시 복사 중...",
                )
            )

            parent_cache = (
                self._stories_base / story_id / "users" / user_id
                / "sessions" / parent_session_id / "scene_cache"
            )
            new_cache = new_session_dir / "scene_cache"

            copied_images = 0
            if parent_cache.exists():
                new_cache.mkdir(parents=True, exist_ok=True)
                for img_path in parent_cache.glob("*.png"):
                    if "_regen_" in img_path.name:
                        continue
                    stem = img_path.stem
                    try:
                        file_turn_id = int(stem)
                    except ValueError:
                        continue
                    if file_turn_id <= from_turn_id:
                        shutil.copy2(str(img_path), str(new_cache / img_path.name))
                        copied_images += 1

            await emitter.emit_branch_progress(
                BranchProgressPayload(
                    stage="copy_scene_cache",
                    progress=0.90,
                    message=f"이미지 캐시 복사 완료 ({copied_images}개).",
                )
            )

            # ── 7. 부모 DB sessions 테이블에도 새 세션 등록 ──
            # GET /sessions 엔드포인트에서 부모 DB 기준으로 세션 목록 조회를 지원하기 위함
            await self._sessions.create(
                session_id=new_session_id,
                story_id=story_id,
                user_id=user_id,
                title=new_session_title,
                parent_session_id=parent_session_id,
                branched_from_turn_id=from_turn_id,
            )

            await emitter.emit_branch_progress(
                BranchProgressPayload(
                    stage="register_session",
                    progress=0.95,
                    message="세션 메타 등록 완료.",
                )
            )

            # ── 8. sessions_index.json 동기화 (11-A 후속 옵션 B) ──
            # 새 세션 엔트리를 인덱스에 upsert. 분기 시점의 turn은 부모와 동일하므로
            # current_day는 from_turn에서 추출. 동기화 실패는 best-effort 로깅.
            try:
                created_now = datetime.now(timezone.utc)
                session_index.upsert_session(
                    story_id,
                    user_id,
                    session_index.normalize_entry(
                        session_id=new_session_id,
                        title=new_session_title,
                        thumbnail_path=None,
                        turn_count=turns_count,
                        current_day=from_turn.get("day", 1),
                        last_played_at=created_now,
                        created_at=created_now,
                        parent_session_id=parent_session_id,
                        branched_from_turn_id=from_turn_id,
                    ),
                )
            except Exception as e:  # noqa: BLE001
                logger.warning(
                    "sessions_index upsert 실패 (branch): story=%s new_session=%s err=%s",
                    story_id,
                    new_session_id,
                    e,
                )

            # ── 9. branch_completed ──
            completed_at = datetime.now(timezone.utc)

            await emitter.emit_branch_completed(
                BranchCompletedPayload(
                    new_session_id=new_session_id,
                    parent_session_id=parent_session_id,
                    branched_from_turn_id=from_turn_id,
                    completed_at=completed_at,
                    session_meta={
                        "title": new_session_title,
                        "thumbnail_path": None,
                        "turn_count": turns_count,
                        "current_turn_id": from_turn_id,
                        "day": from_turn.get("day", 1),
                        "time_of_day": from_turn.get("time_of_day", "오후"),
                    },
                )
            )

        except Exception as exc:
            # 부분 생성된 폴더 cleanup
            if partial_created and new_session_dir.exists():
                try:
                    shutil.rmtree(str(new_session_dir))
                except OSError:
                    pass

            await emitter.emit_branch_failed(
                BranchFailedPayload(
                    new_session_id=new_session_id,
                    failed_stage="copy",
                    code="BRANCH_COPY_FAILED",
                    message=str(exc),
                    rolled_back=partial_created,
                    failed_at=datetime.now(timezone.utc),
                )
            )
