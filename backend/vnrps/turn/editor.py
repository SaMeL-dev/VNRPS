"""Turn Editor — 턴 수정·삭제 (API_SPEC §5.15, §5.16 / ARCHITECTURE §4.14).

S-10 (Turn Edit), S-11 (Turn Delete single), S-12 (Turn Delete cascade) 시나리오.

설계 제약:
- DB repo 인터페이스만 사용. 스키마 직접 접근 금지.
- 메모리 재요약은 MemoryManager.on_turn_edit() / on_turn_delete() 통해 처리.
  반환값 MemoryResummaryStatus를 응답 memory_resummary 필드에 그대로 포함.
- scene_cache 이미지 삭제: pathlib 직접 파일 삭제 (외부 서비스 불필요).
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from vnrps.db.repositories.memory_repo import MemoryRepository
from vnrps.db.repositories.regen_repo import RegenRepository
from vnrps.db.repositories.turns_repo import TurnsRepository
from vnrps.schemas.memory import MemoryResummaryStatus

if TYPE_CHECKING:
    from vnrps.memory.manager import MemoryManager


# 메타 태그 검증 정규식 (§5.15.2)
_META_TAG_RE = re.compile(r"\[CREATE_IMG|\[IMG\]|\[SUGGESTIONS")


class TurnEditor:
    """턴 수정·삭제 로직.

    per-request DB session에서 주입받은 repo 인스턴스를 사용.
    scene_cache 경로는 settings에서 주입.
    """

    def __init__(
        self,
        turns_repo: TurnsRepository,
        regen_repo: RegenRepository,
        memory_repo: MemoryRepository,
        scene_cache_dir: Path,
        memory_manager: Optional["MemoryManager"] = None,
    ) -> None:
        self._turns = turns_repo
        self._regen = regen_repo
        self._memory = memory_repo
        self._cache_dir = scene_cache_dir
        self._memory_manager = memory_manager

    async def edit_turn(
        self,
        session_id: str,
        turn_id: int,
        patch: dict,
    ) -> dict:
        """§5.15 — 특정 턴 내용 편집.

        Args:
            session_id: 대상 세션 ID.
            turn_id: 수정할 턴 ID.
            patch: 수정 필드 딕셔너리 (user_input, assistant_response, day, time_of_day).

        Returns:
            TurnEditResponse에 해당하는 dict.

        Raises:
            ValueError: 턴이 존재하지 않거나 메타 태그 포함 시.
        """
        # §5.15.2 메타 태그 검증
        if "assistant_response" in patch and patch["assistant_response"] is not None:
            if _META_TAG_RE.search(patch["assistant_response"]):
                raise ValueError("META_TAG_NOT_ALLOWED")

        # 마지막 턴 여부 + regen 후보 풀 충돌 검사 (§5.15.5)
        current_turn_id = await self._turns.get_current_turn_id(session_id)
        if turn_id == current_turn_id:
            has_candidates = await self._regen.has_active_candidates(current_turn_id)
            if has_candidates:
                raise ValueError("REGEN_IN_PROGRESS")

        # 존재 여부 확인
        existing = await self._turns.get(session_id, turn_id)
        if existing is None:
            raise ValueError("TURN_NOT_FOUND")

        # patch 필터링 (허용 필드만)
        allowed_fields = {"user_input", "assistant_response", "day", "time_of_day"}
        filtered_patch = {k: v for k, v in patch.items() if k in allowed_fields and v is not None}

        if not filtered_patch:
            raise ValueError("EMPTY_PATCH")

        # turns 테이블 UPDATE (turns_repo.update가 edited_by_user=True 자동 마킹)
        updated_turn = await self._turns.update(session_id, turn_id, filtered_patch)
        updated_at = updated_turn.get("edited_at") or datetime.now(timezone.utc)

        # 메모리 재요약 트리거 (§5.15.4 / ARCHITECTURE §4.14 B-2)
        if self._memory_manager is not None:
            resummary_status: MemoryResummaryStatus = await self._memory_manager.on_turn_edit(
                session_id=session_id,
                turn_id=turn_id,
                patch=filtered_patch,
            )
        else:
            # memory_manager 미주입 시 graceful degradation
            resummary_status = MemoryResummaryStatus(
                triggered=False,
                affected_tiers=[],
                affected_entry_ids=[],
                status="not_required",
            )

        return {
            "turn_id": turn_id,
            "updated_fields": list(filtered_patch.keys()),
            "updated_at": updated_at,
            "edited_by_user": True,
            "memory_resummary": resummary_status.model_dump(),
        }

    async def delete_turn(
        self,
        session_id: str,
        turn_id: int,
        mode: str,
    ) -> dict:
        """§5.16 — 턴 삭제 (single 또는 cascade).

        Args:
            session_id: 대상 세션 ID.
            turn_id: 삭제 시작 턴 ID.
            mode: "single" | "cascade".

        Returns:
            TurnDeleteResponse에 해당하는 dict.

        Raises:
            ValueError: 턴이 존재하지 않거나 잘못된 mode.
        """
        existing = await self._turns.get(session_id, turn_id)
        if existing is None:
            raise ValueError("TURN_NOT_FOUND")

        deleted_at = datetime.now(timezone.utc)
        deleted_turn_ids: list[int]
        cleaned_images = 0
        cleaned_audio = 0

        if mode == "single":
            # 단일 턴 삭제 (§5.16.4 single)
            await self._turns.delete_single(session_id, turn_id)
            deleted_turn_ids = [turn_id]

            # scene_cache 이미지 + 오디오 삭제
            cleaned_images, cleaned_audio = self._delete_cache_images([turn_id])

        elif mode == "cascade":
            # cascade 삭제 (§5.16.4 cascade)
            deleted_turn_ids = await self._turns.delete_cascade(session_id, turn_id)

            # scene_cache 이미지 + 오디오 삭제
            cleaned_images, cleaned_audio = self._delete_cache_images(deleted_turn_ids)

        else:
            raise ValueError(f"Unknown mode: {mode}")

        # 메모리 재요약 트리거 (§5.16.4 / ARCHITECTURE §4.14 삭제 정책)
        # cascade 모드: turn_id 이상 메모리 직접 폐기, single: 해당 씬 재요약
        if self._memory_manager is not None:
            resummary_status: MemoryResummaryStatus = await self._memory_manager.on_turn_delete(
                session_id=session_id,
                turn_id=turn_id,
                mode=mode,  # type: ignore[arg-type]
            )
        else:
            # memory_manager 미주입 시 graceful degradation
            resummary_status = MemoryResummaryStatus(
                triggered=False,
                affected_tiers=[],
                affected_entry_ids=[],
                status="not_required",
            )

        return {
            "deleted_turn_ids": deleted_turn_ids,
            "deleted_at": deleted_at,
            "memory_resummary": resummary_status.model_dump(),
            "cleaned_images": cleaned_images,
            "cleaned_audio": cleaned_audio,
        }

    # ── 내부 헬퍼 ──

    def _delete_cache_images(self, turn_ids: list[int]) -> tuple[int, int]:
        """scene_cache/{turn_id}.png/.wav + {turn_id}_regen_*.png/.wav 삭제.

        QA 04 회차: 턴 삭제 후 TTS 합본 {tid}.wav가 잔존하던 누락 보완.
        png(이미지)와 wav(오디오) 삭제 개수를 분리 카운트한다.

        반환: (삭제된 이미지 수, 삭제된 오디오 수).
        """
        deleted_images = 0
        deleted_audio = 0
        for tid in turn_ids:
            # 메인 이미지
            main_path = self._cache_dir / f"{tid}.png"
            if main_path.exists():
                try:
                    main_path.unlink()
                    deleted_images += 1
                except OSError:
                    pass

            # regen 이미지 (휘발성 — §12 Forbidden 7 정책: 미선택 폐기)
            for regen_path in self._cache_dir.glob(f"{tid}_regen_*.png"):
                try:
                    regen_path.unlink()
                    deleted_images += 1
                except OSError:
                    pass

            # 메인 TTS 합본 오디오
            audio_path = self._cache_dir / f"{tid}.wav"
            if audio_path.exists():
                try:
                    audio_path.unlink()
                    deleted_audio += 1
                except OSError:
                    pass

            # regen 오디오 (preserve_audio:false 정책상 보통 없음 — 존재 시에만 제거)
            for regen_audio in self._cache_dir.glob(f"{tid}_regen_*.wav"):
                try:
                    regen_audio.unlink()
                    deleted_audio += 1
                except OSError:
                    pass

        return deleted_images, deleted_audio
