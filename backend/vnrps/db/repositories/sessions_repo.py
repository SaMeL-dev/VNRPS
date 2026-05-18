from datetime import datetime
from typing import Optional

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from vnrps.db.models import Session


class SessionsRepository:
    def __init__(self, session: AsyncSession):
        self._session = session

    async def create(
        self,
        session_id: str,
        story_id: str,
        user_id: str,
        title: str,
        parent_session_id: Optional[str] = None,
        branched_from_turn_id: Optional[int] = None,
    ) -> dict:
        row = Session(
            session_id=session_id,
            story_id=story_id,
            user_id=user_id,
            title=title,
            parent_session_id=parent_session_id,
            branched_from_turn_id=branched_from_turn_id,
        )
        self._session.add(row)
        await self._session.flush()
        return self._to_dict(row)

    async def get(self, session_id: str) -> Optional[dict]:
        stmt = select(Session).where(Session.session_id == session_id)
        result = await self._session.execute(stmt)
        row = result.scalar_one_or_none()
        return self._to_dict(row) if row else None

    async def list_by_user(
        self,
        user_id: str,
        story_id: Optional[str] = None,
        sort: str = "last_played",
        limit: int = 50,
    ) -> list[dict]:
        stmt = select(Session).where(Session.user_id == user_id)

        if story_id:
            stmt = stmt.where(Session.story_id == story_id)

        if sort == "created":
            stmt = stmt.order_by(Session.created_at.desc())
        elif sort == "title":
            stmt = stmt.order_by(Session.title.asc())
        else:
            stmt = stmt.order_by(Session.last_played_at.desc())

        stmt = stmt.limit(limit)

        result = await self._session.execute(stmt)
        return [self._to_dict(r) for r in result.scalars().all()]

    async def update_meta(self, session_id: str, patch: dict) -> dict:
        allowed = {"title", "thumbnail_path"}
        filtered = {k: v for k, v in patch.items() if k in allowed}
        if not filtered:
            raise ValueError("No updatable fields in patch")

        filtered["last_played_at"] = datetime.utcnow()

        stmt = (
            update(Session)
            .where(Session.session_id == session_id)
            .values(**filtered)
        )
        result = await self._session.execute(stmt)
        if result.rowcount == 0:
            raise ValueError(f"Session {session_id} not found")

        return {
            "session_id": session_id,
            "updated_fields": list(filtered.keys()),
            "updated_at": filtered["last_played_at"],
        }

    async def increment_turn_count(self, session_id: str) -> int:
        stmt = select(Session).where(Session.session_id == session_id)
        result = await self._session.execute(stmt)
        row = result.scalar_one_or_none()
        if row is None:
            raise ValueError(f"Session {session_id} not found")

        new_count = (row.turn_count or 0) + 1
        stmt_upd = (
            update(Session)
            .where(Session.session_id == session_id)
            .values(turn_count=new_count, last_played_at=datetime.utcnow())
        )
        await self._session.execute(stmt_upd)
        return new_count

    async def touch(self, session_id: str) -> None:
        stmt = (
            update(Session)
            .where(Session.session_id == session_id)
            .values(last_played_at=datetime.utcnow())
        )
        await self._session.execute(stmt)

    async def delete_session(self, session_id: str) -> dict:
        row_dict = await self.get(session_id)
        if row_dict is None:
            raise ValueError(f"Session {session_id} not found")

        stmt = delete(Session).where(Session.session_id == session_id)
        await self._session.execute(stmt)

        return {
            "session_id": session_id,
            "deleted": True,
            "deleted_at": datetime.utcnow(),
        }

    @staticmethod
    def _to_dict(row: Session) -> dict:
        return {
            "session_id": row.session_id,
            "story_id": row.story_id,
            "user_id": row.user_id,
            "title": row.title,
            "thumbnail_path": row.thumbnail_path,
            "created_at": row.created_at,
            "last_played_at": row.last_played_at,
            "turn_count": row.turn_count,
            "parent_session_id": row.parent_session_id,
            "branched_from_turn_id": row.branched_from_turn_id,
        }
