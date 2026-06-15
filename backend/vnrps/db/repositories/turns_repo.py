from datetime import datetime
from typing import Optional

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from vnrps.db.models import Turn


# ──────────────────────────────────────────────
# 참고: copy_until()   → 동일 DB 내 복사 (분기 이외 용도)
#       copy_across_db() → 크로스-DB 복사 (branch/manager.py 전용)
# ──────────────────────────────────────────────


class TurnsRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def add(
        self,
        session_id: str,
        user_input: str,
        assistant_response: str,
        assistant_response_raw: str,
        day: int,
        time_of_day: str,
        active_provider: str,
    ) -> int:
        next_id = await self.get_current_turn_id(session_id) + 1
        turn = Turn(
            turn_id=next_id,
            session_id=session_id,
            user_input=user_input,
            assistant_response=assistant_response,
            assistant_response_raw=assistant_response_raw,
            day=day,
            time_of_day=time_of_day,
            active_provider=active_provider,
        )
        self._session.add(turn)
        await self._session.flush()
        return next_id

    async def add_with_id(
        self,
        turn_id: int,
        session_id: str,
        user_input: str,
        assistant_response: str,
        assistant_response_raw: str,
        day: int,
        time_of_day: str,
        active_provider: str,
    ) -> int:
        """turn_id를 명시 지정해 INSERT (오프닝 turn_id=0 회복용)."""
        turn = Turn(
            turn_id=turn_id,
            session_id=session_id,
            user_input=user_input,
            assistant_response=assistant_response,
            assistant_response_raw=assistant_response_raw,
            day=day,
            time_of_day=time_of_day,
            active_provider=active_provider,
        )
        self._session.add(turn)
        await self._session.flush()
        return turn_id

    async def get(self, session_id: str, turn_id: int) -> Optional[dict]:
        stmt = select(Turn).where(
            Turn.session_id == session_id, Turn.turn_id == turn_id
        )
        result = await self._session.execute(stmt)
        row = result.scalar_one_or_none()
        return self._to_dict(row) if row else None

    async def get_working_context(self, session_id: str, n: int) -> list[dict]:
        """직전 N턴 슬라이스. ORDER BY turn_id DESC LIMIT N → 시간순 반환."""
        stmt = (
            select(Turn)
            .where(Turn.session_id == session_id)
            .order_by(Turn.turn_id.desc())
            .limit(n)
        )
        result = await self._session.execute(stmt)
        rows = result.scalars().all()
        return [self._to_dict(r) for r in reversed(rows)]

    async def get_all(self, session_id: str) -> list[dict]:
        """세션의 전체 턴을 turn_id 오름차순으로 반환. 히스토리 복원용 (GET /scene/turns).

        저장 구조 불변 — 단순 전량 SELECT. get_working_context와 동일 패턴.
        """
        stmt = (
            select(Turn)
            .where(Turn.session_id == session_id)
            .order_by(Turn.turn_id.asc())
        )
        result = await self._session.execute(stmt)
        rows = result.scalars().all()
        return [self._to_dict(r) for r in rows]

    async def get_current_turn_id(self, session_id: str) -> int:
        stmt = select(func.coalesce(func.max(Turn.turn_id), -1)).where(
            Turn.session_id == session_id
        )
        result = await self._session.execute(stmt)
        return result.scalar_one()

    async def update(self, session_id: str, turn_id: int, patch: dict) -> dict:
        """edited_by_user=True 자동 마킹."""
        patch["edited_by_user"] = True
        patch["edited_at"] = datetime.utcnow()

        stmt = (
            update(Turn)
            .where(Turn.session_id == session_id, Turn.turn_id == turn_id)
            .values(**patch)
            .returning(Turn.turn_id)
        )
        result = await self._session.execute(stmt)
        row = result.scalar_one_or_none()
        if row is None:
            raise ValueError(f"Turn {turn_id} not found in session {session_id}")

        updated = await self.get(session_id, turn_id)
        return updated  # type: ignore[return-value]

    async def delete_single(self, session_id: str, turn_id: int) -> dict:
        turn = await self.get(session_id, turn_id)
        if turn is None:
            raise ValueError(f"Turn {turn_id} not found in session {session_id}")

        stmt = delete(Turn).where(
            Turn.session_id == session_id, Turn.turn_id == turn_id
        )
        await self._session.execute(stmt)
        return turn

    async def delete_cascade(self, session_id: str, from_turn_id: int) -> list[int]:
        """from_turn_id 이상 모두 삭제. 삭제된 turn_id 리스트 반환."""
        stmt = select(Turn.turn_id).where(
            Turn.session_id == session_id, Turn.turn_id >= from_turn_id
        ).order_by(Turn.turn_id)
        result = await self._session.execute(stmt)
        ids = list(result.scalars().all())

        if ids:
            stmt_del = delete(Turn).where(
                Turn.session_id == session_id, Turn.turn_id >= from_turn_id
            )
            await self._session.execute(stmt_del)

        return ids

    async def copy_until(
        self, source_session_id: str, target_session_id: str, until_turn_id: int
    ) -> int:
        """동일 DB 내 분기용. 부모 → 새 세션으로 turn_id <= until 모두 INSERT."""
        stmt = (
            select(Turn)
            .where(
                Turn.session_id == source_session_id,
                Turn.turn_id <= until_turn_id,
            )
            .order_by(Turn.turn_id)
        )
        result = await self._session.execute(stmt)
        rows = result.scalars().all()

        count = 0
        for row in rows:
            new_turn = Turn(
                turn_id=row.turn_id,
                session_id=target_session_id,
                user_input=row.user_input,
                assistant_response=row.assistant_response,
                assistant_response_raw=row.assistant_response_raw,
                day=row.day,
                time_of_day=row.time_of_day,
                active_provider=row.active_provider,
                created_at=row.created_at,
                edited_by_user=row.edited_by_user,
                edited_at=row.edited_at,
            )
            self._session.add(new_turn)
            count += 1

        await self._session.flush()
        return count

    async def copy_across_db(
        self,
        target_session: AsyncSession,
        source_session_id: str,
        target_session_id: str,
        until_turn_id: int,
    ) -> int:
        """크로스-DB 복사 전용 (branch/manager.py 사용).

        현재 repo가 바인딩된 DB(부모 세션)에서 turn_id <= until_turn_id 범위를
        읽어, target_session이 가리키는 별개의 DB에 INSERT한다.

        - target_session.commit()은 호출자가 책임진다.
        - flush만 수행하고 반환.

        Args:
            target_session: 새 DB에 연결된 AsyncSession (호출자가 관리).
            source_session_id: 부모 세션 ID (현재 repo가 바인딩된 DB 기준).
            target_session_id: 새 세션 ID (새 DB에 삽입될 session_id 값).
            until_turn_id: 복사 상한 (inclusive). 이 turn_id 이하만 복사.

        Returns:
            int: 복사된 행 수.
        """
        stmt = (
            select(Turn)
            .where(
                Turn.session_id == source_session_id,
                Turn.turn_id <= until_turn_id,
            )
            .order_by(Turn.turn_id)
        )
        result = await self._session.execute(stmt)
        rows = result.scalars().all()

        for row in rows:
            new_turn = Turn(
                turn_id=row.turn_id,
                session_id=target_session_id,
                user_input=row.user_input,
                assistant_response=row.assistant_response,
                assistant_response_raw=row.assistant_response_raw,
                day=row.day,
                time_of_day=row.time_of_day,
                active_provider=row.active_provider,
                created_at=row.created_at,
                edited_by_user=row.edited_by_user,
                edited_at=row.edited_at,
            )
            target_session.add(new_turn)

        await target_session.flush()
        return len(rows)

    @staticmethod
    def _to_dict(row: Turn) -> dict:
        return {
            "turn_id": row.turn_id,
            "session_id": row.session_id,
            "user_input": row.user_input,
            "assistant_response": row.assistant_response,
            "assistant_response_raw": row.assistant_response_raw,
            "day": row.day,
            "time_of_day": row.time_of_day,
            "active_provider": row.active_provider,
            "created_at": row.created_at,
            "edited_by_user": row.edited_by_user,
            "edited_at": row.edited_at,
        }
