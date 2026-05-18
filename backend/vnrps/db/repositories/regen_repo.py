from typing import Optional

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from vnrps.db.models import RegenCandidate, Turn


class RegenRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def add_candidate(
        self,
        turn_id: int,
        text: str,
        text_raw: str,
        suggestions: Optional[list[str]] = None,
        image_path: Optional[str] = None,
    ) -> int:
        """candidate_id 자동 부여 (해당 turn_id 내 max+1). 반환은 candidate_id."""
        import json

        stmt = select(func.coalesce(func.max(RegenCandidate.candidate_id), -1)).where(
            RegenCandidate.turn_id == turn_id
        )
        result = await self._session.execute(stmt)
        next_cid = result.scalar_one() + 1

        candidate = RegenCandidate(
            turn_id=turn_id,
            candidate_id=next_cid,
            text=text,
            text_raw=text_raw,
            suggestions_json=json.dumps(suggestions, ensure_ascii=False) if suggestions else None,
            image_path=image_path,
            selected=False,
        )
        self._session.add(candidate)
        await self._session.flush()
        return next_cid

    async def get_candidates(self, turn_id: int) -> list[dict]:
        stmt = (
            select(RegenCandidate)
            .where(RegenCandidate.turn_id == turn_id)
            .order_by(RegenCandidate.candidate_id)
        )
        result = await self._session.execute(stmt)
        return [self._to_dict(r) for r in result.scalars().all()]

    async def select(self, turn_id: int, candidate_id: int) -> None:
        """다른 후보 selected=False, 대상은 selected=True."""
        stmt_deselect = (
            update(RegenCandidate)
            .where(RegenCandidate.turn_id == turn_id)
            .values(selected=False)
        )
        await self._session.execute(stmt_deselect)

        stmt_select = (
            update(RegenCandidate)
            .where(
                RegenCandidate.turn_id == turn_id,
                RegenCandidate.candidate_id == candidate_id,
            )
            .values(selected=True)
        )
        result = await self._session.execute(stmt_select)
        if result.rowcount == 0:
            raise ValueError(
                f"Candidate {candidate_id} not found for turn {turn_id}"
            )

    async def cleanup_after_turn_advance(self, turn_id: int) -> dict:
        """다음 턴 진입 시 호출.

        1. selected 후보 텍스트를 turns 테이블 마지막 턴에 정착
        2. 미선택 후보 DELETE
        3. 반환: {selected_text, deleted_count, deleted_image_paths}
        """
        stmt_selected = select(RegenCandidate).where(
            RegenCandidate.turn_id == turn_id, RegenCandidate.selected == True  # noqa: E712
        )
        result = await self._session.execute(stmt_selected)
        selected = result.scalar_one_or_none()

        selected_text: Optional[str] = None

        if selected:
            selected_text = selected.text
            stmt_settle = (
                update(Turn)
                .where(Turn.turn_id == turn_id)
                .values(
                    assistant_response=selected.text,
                    assistant_response_raw=selected.text_raw,
                )
            )
            await self._session.execute(stmt_settle)

        stmt_unselected = select(RegenCandidate).where(
            RegenCandidate.turn_id == turn_id,
            RegenCandidate.selected == False,  # noqa: E712
        )
        result = await self._session.execute(stmt_unselected)
        unselected = result.scalars().all()

        deleted_image_paths = [
            r.image_path for r in unselected if r.image_path
        ]
        deleted_count = len(unselected)

        stmt_del = delete(RegenCandidate).where(
            RegenCandidate.turn_id == turn_id,
            RegenCandidate.selected == False,  # noqa: E712
        )
        await self._session.execute(stmt_del)

        # 선택된 후보 row도 cleanup (정착 완료)
        stmt_del_selected = delete(RegenCandidate).where(
            RegenCandidate.turn_id == turn_id,
            RegenCandidate.selected == True,  # noqa: E712
        )
        await self._session.execute(stmt_del_selected)

        return {
            "selected_text": selected_text,
            "deleted_count": deleted_count,
            "deleted_image_paths": deleted_image_paths,
        }

    async def has_active_candidates(self, turn_id: int) -> bool:
        stmt = select(func.count()).where(RegenCandidate.turn_id == turn_id)
        result = await self._session.execute(stmt)
        return result.scalar_one() > 0

    @staticmethod
    def _to_dict(row: RegenCandidate) -> dict:
        import json

        return {
            "candidate_id": row.candidate_id,
            "turn_id": row.turn_id,
            "text": row.text,
            "text_raw": row.text_raw,
            "suggestions": json.loads(row.suggestions_json) if row.suggestions_json else None,
            "image_path": row.image_path,
            "selected": row.selected,
            "created_at": row.created_at,
        }
