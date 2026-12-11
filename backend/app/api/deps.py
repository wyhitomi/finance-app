"""Request-scoped dependencies: database transaction, authenticated principal."""

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.errors import ApiError
from app.auth.crypto import hash_token
from app.config import Settings, get_settings
from app.db.session import ANONYMOUS, Actor, bind_actor


def get_sessionmaker(request: Request) -> async_sessionmaker[AsyncSession]:
    sessionmaker: async_sessionmaker[AsyncSession] = request.app.state.sessionmaker
    return sessionmaker


async def _db(request: Request) -> AsyncIterator[AsyncSession]:
    """One database transaction per request, committed BEFORE the response is sent
    (dependency scope="function") and rolled back on any error."""
    async with get_sessionmaker(request)() as session, session.begin():
        await bind_actor(session, ANONYMOUS)
        yield session


DbSession = Annotated[AsyncSession, Depends(_db, scope="function")]
SettingsDep = Annotated[Settings, Depends(get_settings)]


@dataclass(frozen=True)
class Principal:
    """The authenticated caller: a person (via session cookie) or a service account."""

    actor: Actor
    session_id: uuid.UUID | None = None
    scopes: frozenset[str] = frozenset()

    @property
    def user_id(self) -> uuid.UUID:
        if self.actor.user_id is None:
            raise ApiError(403, "errors.forbidden")
        return self.actor.user_id

    @property
    def is_service_account(self) -> bool:
        return self.actor.service_account_id is not None


async def _principal(request: Request, db: DbSession, settings: SettingsDep) -> Principal:
    authorization = request.headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        row = (
            await db.execute(
                text("SELECT id, scopes FROM auth.resolve_service_account(:h)"),
                {"h": hash_token(authorization[7:].strip())},
            )
        ).first()
        if row is None:
            raise ApiError(401, "auth.not_authenticated")
        principal = Principal(actor=Actor(service_account_id=row.id), scopes=frozenset(row.scopes))
    else:
        token = request.cookies.get(settings.session_cookie)
        if not token:
            raise ApiError(401, "auth.not_authenticated")
        row = (
            await db.execute(
                text(
                    "SELECT session_id, user_id FROM auth.resolve_session(:h, "
                    "make_interval(mins => :idle))"
                ),
                {"h": hash_token(token), "idle": settings.session_idle_minutes},
            )
        ).first()
        if row is None:
            raise ApiError(401, "auth.not_authenticated")
        principal = Principal(actor=Actor(user_id=row.user_id), session_id=row.session_id)
    await bind_actor(db, principal.actor)
    return principal


CurrentPrincipal = Annotated[Principal, Depends(_principal)]


def client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None
