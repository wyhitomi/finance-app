"""Fixtures for API tests: an app wired to the test database and HTTPS clients."""

import random
import uuid
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx
import psycopg
import pytest
from fastapi import FastAPI

from app.auth.crypto import hash_token
from app.main import create_app
from tests.conftest import TestDatabase
from tests.softauthn import SoftAuthenticator

ORIGIN = "https://financas.localhost"
RP_ID = "financas.localhost"


@pytest.fixture(scope="session")
def api_app(test_db: TestDatabase) -> FastAPI:
    return create_app(database_url=test_db.sqlalchemy(test_db.api_url))


ClientFactory = Callable[[], httpx.AsyncClient]


@pytest.fixture
async def client(api_app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """A browser-like client: our Origin header and its own random IP (rate limits)."""
    ip = f"10.{random.randint(0, 255)}.{random.randint(0, 255)}.{random.randint(1, 254)}"  # noqa: S311
    transport = httpx.ASGITransport(app=api_app, client=(ip, 50000))
    async with httpx.AsyncClient(
        transport=transport, base_url=ORIGIN, headers={"Origin": ORIGIN}
    ) as c:
        yield c


def make_user(test_db: TestDatabase, display_name: str = "Pessoa Teste") -> uuid.UUID:
    with psycopg.connect(test_db.owner_url) as c:
        row = c.execute(
            "INSERT INTO users (email, display_name) VALUES (%s, %s) RETURNING id",
            (f"user-{uuid.uuid4().hex[:8]}@example.test", display_name),
        ).fetchone()
        c.commit()
    assert row
    return uuid.UUID(str(row[0]))


def make_invitation(
    test_db: TestDatabase,
    *,
    user_id: uuid.UUID | None = None,
    email: str | None = None,
    entity_id: uuid.UUID | None = None,
    role: str | None = None,
    expired: bool = False,
) -> str:
    token = f"inv_{uuid.uuid4().hex}"
    with psycopg.connect(test_db.owner_url) as c:
        if user_id and not email:
            row = c.execute("SELECT email FROM users WHERE id = %s", (user_id,)).fetchone()
            assert row
            email = row[0]
        c.execute(
            "INSERT INTO invitations (token_hash, email, user_id, entity_id, role, expires_at) "
            "VALUES (%s, %s, %s, %s, %s, now() + %s::interval)",
            (
                hash_token(token),
                email,
                user_id,
                entity_id,
                role,
                "-1 hour" if expired else "1 hour",
            ),
        )
        c.commit()
    return token


async def register_via_invitation(
    client: httpx.AsyncClient, token: str, display_name: str | None = None
) -> SoftAuthenticator:
    authenticator = SoftAuthenticator(origin=ORIGIN, rp_id=RP_ID)
    r = await client.post(
        f"/api/auth/invitations/{token}/register/options", json={"display_name": display_name}
    )
    assert r.status_code == 200, r.text
    credential = authenticator.create(r.json())
    r = await client.post(
        f"/api/auth/invitations/{token}/register/verify",
        json={"credential": credential, "display_name": display_name},
    )
    assert r.status_code == 200, r.text
    return authenticator


async def passkey_login(
    client: httpx.AsyncClient, authenticator: SoftAuthenticator, **kwargs: Any
) -> httpx.Response:
    r = await client.post("/api/auth/passkey/login/options")
    assert r.status_code == 200, r.text
    return await client.post(
        "/api/auth/passkey/login/verify",
        json={"credential": authenticator.get(r.json(), **kwargs)},
    )


@pytest.fixture
async def login(
    api_app: FastAPI, test_db: TestDatabase
) -> AsyncIterator[Callable[[uuid.UUID], Any]]:
    """login(user_id) -> a client with a fresh passkey session for that user."""
    clients: list[httpx.AsyncClient] = []

    async def _login(user_id: uuid.UUID) -> httpx.AsyncClient:
        ip = f"10.{random.randint(0, 255)}.{random.randint(0, 255)}.{random.randint(1, 254)}"  # noqa: S311
        c = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=api_app, client=(ip, 50000)),
            base_url=ORIGIN,
            headers={"Origin": ORIGIN},
        )
        clients.append(c)
        await register_via_invitation(c, make_invitation(test_db, user_id=user_id))
        return c

    yield _login
    for c in clients:
        await c.aclose()
