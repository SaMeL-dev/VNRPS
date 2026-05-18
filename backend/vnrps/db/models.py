from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


class Turn(Base):
    __tablename__ = "turns"

    turn_id = Column(Integer, primary_key=True)
    session_id = Column(String, nullable=False, index=True)
    user_input = Column(Text, nullable=False)
    assistant_response = Column(Text, nullable=False)
    assistant_response_raw = Column(Text, nullable=True)
    day = Column(Integer, nullable=False)
    time_of_day = Column(String, nullable=False)
    active_provider = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    edited_by_user = Column(Boolean, default=False, nullable=False)
    edited_at = Column(DateTime, nullable=True)

    __table_args__ = (
        Index("idx_turns_session_turn", "session_id", "turn_id"),
    )


class ShortTermMemory(Base):
    __tablename__ = "short_term_memory"

    entry_id = Column(String, primary_key=True)
    session_id = Column(String, nullable=False, index=True)
    title = Column(String, nullable=False)
    summary = Column(Text, nullable=False)
    day = Column(Integer, nullable=False)
    time_of_day = Column(String, nullable=False)
    characters = Column(Text, nullable=False)
    turn_id_start = Column(Integer, nullable=False)
    turn_id_end = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    edited_by_user = Column(Boolean, default=False)


class LongTermMemory(Base):
    __tablename__ = "long_term_memory"

    entry_id = Column(String, primary_key=True)
    session_id = Column(String, nullable=False, index=True)
    title = Column(String, nullable=False)
    summary = Column(Text, nullable=False)
    day = Column(Integer, nullable=False)
    time_of_day = Column(String, nullable=False)
    characters = Column(Text, nullable=False)
    turn_id_start = Column(Integer, nullable=False)
    turn_id_end = Column(Integer, nullable=False)
    promoted_from = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    edited_by_user = Column(Boolean, default=False)


class Relation(Base):
    __tablename__ = "relations"

    entry_id = Column(String, primary_key=True)
    session_id = Column(String, nullable=False, index=True)
    character = Column(String, nullable=False)
    relationship_type = Column(String, nullable=False)
    summary = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    edited_by_user = Column(Boolean, default=False)


class Goal(Base):
    __tablename__ = "goals"

    entry_id = Column(String, primary_key=True)
    session_id = Column(String, nullable=False, index=True)
    character = Column(String, nullable=False)
    goal = Column(Text, nullable=False)
    status = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    edited_by_user = Column(Boolean, default=False)


class Session(Base):
    __tablename__ = "sessions"

    session_id = Column(String, primary_key=True)
    story_id = Column(String, nullable=False)
    user_id = Column(String, nullable=False)
    title = Column(String, nullable=False)
    thumbnail_path = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_played_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    turn_count = Column(Integer, default=0)
    parent_session_id = Column(String, nullable=True)
    branched_from_turn_id = Column(Integer, nullable=True)


class RegenCandidate(Base):
    __tablename__ = "regen_candidates"

    id = Column(Integer, primary_key=True, autoincrement=True)
    turn_id = Column(Integer, nullable=False, index=True)
    candidate_id = Column(Integer, nullable=False)
    text = Column(Text, nullable=False)
    text_raw = Column(Text, nullable=True)
    suggestions_json = Column(Text, nullable=True)
    image_path = Column(String, nullable=True)
    selected = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("turn_id", "candidate_id", name="uq_regen_turn_candidate"),
    )


class TokenUsageLog(Base):
    __tablename__ = "token_usage_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    turn_id = Column(Integer, nullable=False, index=True)
    candidate_id = Column(Integer, nullable=True)
    model = Column(String, nullable=False)
    input_tokens = Column(Integer, nullable=False)
    output_tokens = Column(Integer, nullable=False)
    cost_usd = Column(String, nullable=False)
    breakdown_json = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class SchemaVersion(Base):
    __tablename__ = "schema_version"

    id = Column(Integer, primary_key=True, default=1)
    version = Column(String, nullable=False)
    applied_at = Column(DateTime, default=datetime.utcnow)
