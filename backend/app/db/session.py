"""Database sessions bound to an actor.

Every request runs in one database transaction that first sets the actor with
`set_config(..., is_local => true)` (equivalent to SET LOCAL), so RLS policies see who is
asking and the setting disappears at COMMIT/ROLLBACK, even on pooled connections.
"""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from functools import lru_cache

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import get_settings


@dataclass(frozen=True)
class Actor:
    """Who is acting: exactly one of user_id / service_account_id (or neither: anonymous)."""

    user_id: uuid.UUID | None = None
    service_account_id: uuid.UUID | None = None

    def __post_init__(self) -> None:
        if self.user_id and self.service_account_id:
            raise ValueError("an actor is either a user or a service account, not both")


ANONYMOUS = Actor()


@lru_cache
def get_engine(url: str | None = None) -> AsyncEngine:
    return create_async_engine(url or get_settings().database_url, pool_pre_ping=True)


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def bind_actor(session: AsyncSession, actor: Actor) -> None:
    """Set the RLS actor for the current database transaction only."""
    await session.execute(
        text(
            "SELECT set_config('app.user_id', :uid, true), "
            "set_config('app.service_account_id', :said, true)"
        ),
        {
            "uid": str(actor.user_id) if actor.user_id else "",
            "said": str(actor.service_account_id) if actor.service_account_id else "",
        },
    )


@asynccontextmanager
async def actor_session(
    sessionmaker: async_sessionmaker[AsyncSession], actor: Actor
) -> AsyncIterator[AsyncSession]:
    """Open a session + transaction with the actor bound; commit on success."""
    async with sessionmaker() as session, session.begin():
        await bind_actor(session, actor)
        yield session
