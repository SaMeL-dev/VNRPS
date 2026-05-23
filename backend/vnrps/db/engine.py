from pathlib import Path

from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from vnrps.db.models import Base, SchemaVersion

# API_SPEC §11.7: 현재 SoT 스키마 버전
_CURRENT_SCHEMA_VERSION = "0.2.14"


def _set_wal_pragma(dbapi_conn, connection_record):
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.close()


async def init_engine(db_path: str | Path):
    """Create async engine for a session.db, ensure directory + tables exist."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    url = f"sqlite+aiosqlite:///{db_path}"
    engine = create_async_engine(url, echo=False)

    event.listen(engine.sync_engine, "connect", _set_wal_pragma)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # API_SPEC §11.7: schema_version 단일 row 부재 시 초기화
        result = await conn.execute(select(SchemaVersion).limit(1))
        if result.scalar_one_or_none() is None:
            await conn.execute(
                SchemaVersion.__table__.insert().values(
                    id=1, version=_CURRENT_SCHEMA_VERSION
                )
            )

    return engine


def make_session_factory(engine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
