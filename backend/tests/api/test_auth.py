"""End-to-end authentication flows through the HTTP API (soft WebAuthn authenticator)."""

import time

import httpx
import psycopg
import pyotp

from tests.api_fixtures import (
    make_invitation,
    make_user,
    passkey_login,
    register_via_invitation,
)
from tests.conftest import TestDatabase
from tests.world import World


async def test_no_open_signup_and_unauthenticated_me(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/auth/me")).status_code == 401
    r = await client.get("/api/auth/invitations/not-a-real-token")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "auth.invitation_invalid"
    assert r.json()["error"]["message"] == "Convite inválido ou expirado."


async def test_bootstrap_user_registers_passkey_and_sees_only_own_entities(
    client: httpx.AsyncClient, test_db: TestDatabase, world: World
) -> None:
    """M1: the seeded user enrolls a passkey through a one-time link, logs in, and the API
    lists only the entities they are a member of."""
    token = make_invitation(test_db, user_id=world.users["alice"])
    await register_via_invitation(client, token)

    me = (await client.get("/api/auth/me")).json()
    names = {e["name"] for e in me["entities"]}
    assert names == {"Entity A", "Entity S", "Entity R"}
    assert {e["role"] for e in me["entities"]} == {"owner", "viewer", "approver"}
    assert me["passkeys"] == 1

    # The link is single use.
    r = await client.post(f"/api/auth/invitations/{token}/register/options", json={})
    assert r.status_code == 404


async def test_logout_then_passkey_login(client: httpx.AsyncClient, test_db: TestDatabase) -> None:
    user = make_user(test_db)
    authenticator = await register_via_invitation(client, make_invitation(test_db, user_id=user))
    assert (await client.post("/api/auth/logout")).status_code == 200
    assert (await client.get("/api/auth/me")).status_code == 401

    r = await passkey_login(client, authenticator)
    assert r.status_code == 200, r.text
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "secure" in cookie
    assert (await client.get("/api/auth/me")).json()["id"] == str(user)


async def test_passkey_without_user_verification_is_rejected(
    client: httpx.AsyncClient, test_db: TestDatabase
) -> None:
    user = make_user(test_db)
    authenticator = await register_via_invitation(client, make_invitation(test_db, user_id=user))
    await client.post("/api/auth/logout")
    r = await passkey_login(client, authenticator, user_verified=False)
    assert r.status_code == 401


async def test_challenge_is_single_use(client: httpx.AsyncClient, test_db: TestDatabase) -> None:
    user = make_user(test_db)
    authenticator = await register_via_invitation(client, make_invitation(test_db, user_id=user))
    await client.post("/api/auth/logout")
    options = (await client.post("/api/auth/passkey/login/options")).json()
    assertion = authenticator.get(options)
    first = await client.post("/api/auth/passkey/login/verify", json={"credential": assertion})
    assert first.status_code == 200
    replay = await client.post("/api/auth/passkey/login/verify", json={"credential": assertion})
    assert replay.status_code == 400


async def test_invitation_creates_member_with_role(
    client: httpx.AsyncClient, test_db: TestDatabase, world: World
) -> None:
    token = make_invitation(
        test_db, email="nova.pessoa@example.test", entity_id=world.entities["B"], role="viewer"
    )
    info = (await client.get(f"/api/auth/invitations/{token}")).json()
    assert info == {
        "email": "nova.pessoa@example.test",
        "display_name": None,
        "entity_name": "Entity B",
        "role": "viewer",
        "existing_user": False,
    }
    await register_via_invitation(client, token, display_name="Nova Pessoa")
    me = (await client.get("/api/auth/me")).json()
    assert me["display_name"] == "Nova Pessoa"
    assert [(e["name"], e["role"]) for e in me["entities"]] == [("Entity B", "viewer")]


async def test_expired_invitation_is_rejected(
    client: httpx.AsyncClient, test_db: TestDatabase
) -> None:
    token = make_invitation(test_db, email="late@example.test", expired=True)
    assert (await client.get(f"/api/auth/invitations/{token}")).status_code == 404


async def test_foreign_origin_is_blocked(client: httpx.AsyncClient) -> None:
    r = await client.post("/api/auth/logout", headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "auth.forbidden_origin"


async def _enable_totp(client: httpx.AsyncClient) -> str:
    setup = (await client.post("/api/auth/totp/setup")).json()
    assert setup["otpauth_uri"].startswith("otpauth://totp/")
    secret: str = setup["secret"]
    code = pyotp.TOTP(secret).now()
    r = await client.post("/api/auth/totp/confirm", json={"code": code})
    assert r.status_code == 200, r.text
    return secret


def _email(test_db: TestDatabase, user: object) -> str:
    with psycopg.connect(test_db.owner_url) as c:
        row = c.execute("SELECT email FROM users WHERE id = %s", (user,)).fetchone()
    assert row
    return str(row[0])


async def test_totp_fallback_login_and_replay_protection(
    client: httpx.AsyncClient, test_db: TestDatabase
) -> None:
    user = make_user(test_db)
    await register_via_invitation(client, make_invitation(test_db, user_id=user))
    secret = await _enable_totp(client)
    assert (await client.get("/api/auth/me")).json()["totp_enabled"] is True
    await client.post("/api/auth/logout")

    # The code used to confirm cannot be replayed; wait for the next step.
    next_step = (int(time.time()) // 30 + 1) * 30
    code = pyotp.TOTP(secret).at(next_step)
    email = _email(test_db, user)
    # Codes of the next step are accepted thanks to the +-1 step drift window.
    r = await client.post("/api/auth/totp/login", json={"email": email, "code": code})
    assert r.status_code == 200, r.text
    await client.post("/api/auth/logout")
    replay = await client.post("/api/auth/totp/login", json={"email": email, "code": code})
    assert replay.status_code == 401


async def test_lockout_after_repeated_failures(
    client: httpx.AsyncClient, test_db: TestDatabase
) -> None:
    user = make_user(test_db)
    await register_via_invitation(client, make_invitation(test_db, user_id=user))
    secret = await _enable_totp(client)
    await client.post("/api/auth/logout")
    email = _email(test_db, user)
    for _ in range(5):
        r = await client.post("/api/auth/totp/login", json={"email": email, "code": "000000"})
        assert r.status_code == 401
    good = pyotp.TOTP(secret).at(int(time.time()) + 30)
    r = await client.post("/api/auth/totp/login", json={"email": email, "code": good})
    assert r.status_code == 423
    assert r.json()["error"]["code"] == "auth.account_locked"


async def test_rate_limit_per_account(client: httpx.AsyncClient, test_db: TestDatabase) -> None:
    email = "ninguem@example.test"
    statuses = [
        (
            await client.post("/api/auth/totp/login", json={"email": email, "code": "123456"})
        ).status_code
        for _ in range(11)
    ]
    assert statuses[:10] == [401] * 10
    assert statuses[10] == 429


async def test_sessions_can_be_listed_and_revoked(
    client: httpx.AsyncClient, test_db: TestDatabase
) -> None:
    user = make_user(test_db)
    await register_via_invitation(client, make_invitation(test_db, user_id=user))
    sessions = (await client.get("/api/auth/sessions")).json()
    assert len(sessions) == 1 and sessions[0]["current"] is True
    r = await client.delete(f"/api/auth/sessions/{sessions[0]['id']}")
    assert r.status_code == 200
    assert (await client.get("/api/auth/me")).status_code == 401


async def test_login_writes_are_audited(client: httpx.AsyncClient, test_db: TestDatabase) -> None:
    user = make_user(test_db)
    await register_via_invitation(client, make_invitation(test_db, user_id=user))
    with psycopg.connect(test_db.owner_url) as c:
        rows = c.execute(
            "SELECT table_name, action, after->>'token_hash', after->>'public_key' FROM audit_log "
            "WHERE actor_user_id = %s ORDER BY id",
            (user,),
        ).fetchall()
    tables = [r[0] for r in rows]
    assert "webauthn_credentials" in tables and "sessions" in tables
    for _, _, token_hash, public_key in rows:
        assert token_hash in (None, "[redacted]") and public_key in (None, "[redacted]")
