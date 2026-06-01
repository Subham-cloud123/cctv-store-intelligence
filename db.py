"""
utils/db.py — Async SQLAlchemy database helpers.
Uses SQLite for development, swappable to PostgreSQL via DATABASE_URL.
"""
from __future__ import annotations
from datetime import datetime
from typing import AsyncGenerator

from sqlalchemy import (
    Column, String, Integer, Float, DateTime, JSON, Text, Index,
    select, func
)
from sqlalchemy.ext.asyncio import (
    AsyncSession, AsyncEngine, create_async_engine, async_sessionmaker
)
from sqlalchemy.orm import DeclarativeBase

from utils.config import DATABASE_URL
from utils.logger import get_logger

log = get_logger(__name__)


class Base(DeclarativeBase):
    pass


# ── ORM Models ─────────────────────────────────────────────────────────────

class EventRecord(Base):
    __tablename__ = "events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_id = Column(String(36), unique=True, nullable=False)
    event_type = Column(String(64), nullable=False)
    camera_id = Column(String(32), nullable=False)
    track_id = Column(String(32), nullable=True)
    zone = Column(String(64), nullable=True)
    confidence = Column(Float, nullable=True)
    timestamp = Column(DateTime, nullable=False, index=True)
    schema_version = Column(String(8), default="1.0")
    metadata_ = Column("metadata", JSON, nullable=True)

    __table_args__ = (
        Index("ix_events_type_ts", "event_type", "timestamp"),
        Index("ix_events_zone_ts", "zone", "timestamp"),
    )


class AnomalyRecord(Base):
    __tablename__ = "anomalies"

    id = Column(Integer, primary_key=True, autoincrement=True)
    anomaly_id = Column(String(36), unique=True, nullable=False)
    anomaly_type = Column(String(64), nullable=False)
    zone = Column(String(64), nullable=True)
    severity = Column(String(16), nullable=False)   # low / medium / high / critical
    timestamp = Column(DateTime, nullable=False, index=True)
    resolved_at = Column(DateTime, nullable=True)
    details = Column(JSON, nullable=True)


class FootfallRecord(Base):
    __tablename__ = "footfall"

    id = Column(Integer, primary_key=True, autoincrement=True)
    camera_id = Column(String(32), nullable=False)
    hour_bucket = Column(DateTime, nullable=False)   # truncated to the hour
    entries = Column(Integer, default=0)
    exits = Column(Integer, default=0)

    __table_args__ = (
        Index("ix_footfall_hour", "hour_bucket"),
    )


class TrackRecord(Base):
    __tablename__ = "tracks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    track_id = Column(String(32), nullable=False)
    camera_id = Column(String(32), nullable=False)
    first_seen = Column(DateTime, nullable=False)
    last_seen = Column(DateTime, nullable=False)
    zones_visited = Column(JSON, nullable=True)       # list of zone names
    total_dwell_seconds = Column(Float, default=0.0)


# ── Engine & Session ────────────────────────────────────────────────────────

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker | None = None


async def init_db() -> None:
    global _engine, _session_factory
    _engine = create_async_engine(DATABASE_URL, echo=False, future=True)
    _session_factory = async_sessionmaker(_engine, expire_on_commit=False)
    async with _engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    log.info("database.initialized", url=DATABASE_URL)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    if _session_factory is None:
        raise RuntimeError("DB not initialised — call init_db() first")
    async with _session_factory() as session:
        yield session


async def close_db() -> None:
    if _engine:
        await _engine.dispose()
        log.info("database.closed")
