"""Authentication use cases. Pre-login data access goes through auth.* definer functions."""

import datetime as dt
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import parse_authentication_credential_json
from webauthn.helpers.exceptions import InvalidAuthenticationResponse, InvalidRegistrationResponse
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from app.api.errors import ApiError
from app.auth import totp
from app.auth.crypto import decrypt, encrypt, hash_token, new_token
from app.config import Settings
from app.db.session import ANONYMOUS, Actor, actor_session, bind_actor

CHALLENGE_TTL = dt.timedelta(minutes=5)
INVITATION_NS = uuid.UUID("5c1f0f8e-3f6e-4a43-9d3e-3c0b6f1f4a10")


@dataclass(frozen=True)
class NewSession:
    token: str
    user_id: uuid.UUID
    max_age: int


# --------------------------------------------------------------------------- guards
async def enforce_rate_limit(
    sessions: async_sessionmaker[AsyncSession], settings: Settings, keys: list[str], limit: int
) -> None:
    """Counts the attempt in its own committed transaction, so it sticks even when the
    request itself fails and rolls back."""
    async with actor_session(sessions, ANONYMOUS) as s:
        for key in keys:
            over = (
                await s.execute(
                    text("SELECT auth.hit_rate_limit(:k, make_interval(mins => :w), :m)"),
                    {"k": key, "w": settings.login_rate_window_minutes, "m": limit},
                )
            ).scalar_one()
            if over:
                raise ApiError(429, "auth.rate_limited")


async def record_failure(
    sessions: async_sessionmaker[AsyncSession], settings: Settings, user_id: uuid.UUID
) -> None:
    async with actor_session(sessions, ANONYMOUS) as s:
        await s.execute(
            text("SELECT auth.register_login_failure(:u, :m, make_interval(mins => :l))"),
            {"u": user_id, "m": settings.lockout_threshold, "l": settings.lockout_minutes},
        )


def _ensure_not_locked(locked_until: dt.datetime | None) -> None:
    if locked_until is not None and locked_until > dt.datetime.now(dt.UTC):
        raise ApiError(423, "auth.account_locked")


# --------------------------------------------------------------------------- sessions
async def start_session(
    db: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    method: str,
    ip: str | None,
    user_agent: str | None,
) -> NewSession:
    await bind_actor(db, Actor(user_id=user_id))
    await db.execute(text("SELECT auth.register_login_success(:u)"), {"u": user_id})
    token = new_token()
    await db.execute(
        text(
            "SELECT auth.create_session(:u, :h, :m, make_interval(hours => :ttl), "
            "CAST(:ip AS inet), :ua)"
        ),
        {
            "u": user_id,
            "h": hash_token(token),
            "m": method,
            "ttl": settings.session_ttl_hours,
            "ip": ip,
            "ua": user_agent,
        },
    )
    return NewSession(token=token, user_id=user_id, max_age=settings.session_ttl_hours * 3600)


async def end_session(db: AsyncSession, token: str) -> None:
    await db.execute(text("SELECT auth.revoke_session(:h)"), {"h": hash_token(token)})


# --------------------------------------------------------------------------- challenges
async def _store_challenge(
    db: AsyncSession,
    purpose: str,
    challenge: bytes,
    user_id: uuid.UUID | None = None,
    invitation_id: uuid.UUID | None = None,
) -> uuid.UUID:
    result = await db.execute(
        text("SELECT auth.store_challenge(:p, :c, :u, :i, :ttl)"),
        {"p": purpose, "c": challenge, "u": user_id, "i": invitation_id, "ttl": CHALLENGE_TTL},
    )
    challenge_id: uuid.UUID = result.scalar_one()
    return challenge_id


async def _consume_challenge(db: AsyncSession, challenge_id: str | None, purpose: str) -> Any:
    try:
        cid = uuid.UUID(challenge_id or "")
    except ValueError as exc:
        raise ApiError(400, "auth.challenge_expired") from exc
    row = (
        await db.execute(
            text("SELECT * FROM auth.consume_challenge(:id, :p)"), {"id": cid, "p": purpose}
        )
    ).first()
    if row is None:
        raise ApiError(400, "auth.challenge_expired")
    return row


# --------------------------------------------------------------------------- passkey login
async def passkey_login_options(db: AsyncSession, settings: Settings) -> tuple[str, uuid.UUID]:
    options = generate_authentication_options(
        rp_id=settings.rp_id, user_verification=UserVerificationRequirement.REQUIRED
    )
    challenge_id = await _store_challenge(db, "login", options.challenge)
    return options_to_json(options), challenge_id


async def passkey_login_verify(
    db: AsyncSession,
    sessions: async_sessionmaker[AsyncSession],
    settings: Settings,
    challenge_id: str | None,
    credential: dict[str, Any],
) -> uuid.UUID:
    stored = await _consume_challenge(db, challenge_id, "login")
    try:
        parsed = parse_authentication_credential_json(credential)
    except Exception as exc:  # malformed client payload
        raise ApiError(400, "auth.passkey_failed") from exc
    row = (
        await db.execute(text("SELECT * FROM auth.lookup_credential(:c)"), {"c": parsed.raw_id})
    ).first()
    if row is None or not row.is_active:
        raise ApiError(401, "auth.invalid_credentials")
    _ensure_not_locked(row.locked_until)
    try:
        verified = verify_authentication_response(
            credential=parsed,
            expected_challenge=stored.challenge,
            expected_rp_id=settings.rp_id,
            expected_origin=settings.public_origin,
            credential_public_key=row.public_key,
            credential_current_sign_count=row.sign_count,
            require_user_verification=True,
        )
    except InvalidAuthenticationResponse as exc:
        await record_failure(sessions, settings, row.user_id)
        raise ApiError(401, "auth.invalid_credentials") from exc
    await db.execute(
        text("SELECT auth.touch_credential(:c, :n)"),
        {"c": parsed.raw_id, "n": verified.new_sign_count},
    )
    user_id: uuid.UUID = row.user_id
    return user_id


# --------------------------------------------------------------------------- invitations
async def lookup_invitation(db: AsyncSession, token: str) -> Any:
    row = (
        await db.execute(text("SELECT * FROM auth.lookup_invitation(:h)"), {"h": hash_token(token)})
    ).first()
    if row is None:
        raise ApiError(404, "auth.invitation_invalid")
    return row


async def _registration_options(
    db: AsyncSession,
    settings: Settings,
    *,
    user_handle: uuid.UUID,
    email: str,
    display_name: str,
    existing_user: uuid.UUID | None,
    invitation_id: uuid.UUID | None,
) -> tuple[str, uuid.UUID]:
    exclude: list[PublicKeyCredentialDescriptor] = []
    if existing_user:
        ids = (
            await db.execute(text("SELECT auth.user_credential_ids(:u)"), {"u": existing_user})
        ).scalars()
        exclude = [PublicKeyCredentialDescriptor(id=bytes(i)) for i in ids]
    options = generate_registration_options(
        rp_id=settings.rp_id,
        rp_name=settings.rp_name,
        user_id=user_handle.bytes,
        user_name=email,
        user_display_name=display_name,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
        exclude_credentials=exclude,
    )
    challenge_id = await _store_challenge(
        db, "register", options.challenge, user_id=existing_user, invitation_id=invitation_id
    )
    return options_to_json(options), challenge_id


async def invitation_register_options(
    db: AsyncSession, settings: Settings, token: str, display_name: str | None
) -> tuple[str, uuid.UUID]:
    inv = await lookup_invitation(db, token)
    name = (display_name or inv.display_name or inv.email).strip()
    return await _registration_options(
        db,
        settings,
        user_handle=inv.user_id or uuid.uuid5(INVITATION_NS, inv.email),
        email=inv.email,
        display_name=name,
        existing_user=inv.user_id,
        invitation_id=inv.id,
    )


def _verify_registration(settings: Settings, credential: dict[str, Any], challenge: bytes) -> Any:
    try:
        return verify_registration_response(
            credential=credential,
            expected_challenge=challenge,
            expected_rp_id=settings.rp_id,
            expected_origin=settings.public_origin,
            require_user_verification=True,
        )
    except (InvalidRegistrationResponse, ValueError, KeyError) as exc:
        raise ApiError(400, "auth.passkey_failed") from exc


async def _add_credential(
    db: AsyncSession, user_id: uuid.UUID, verified: Any, credential: dict[str, Any], name: str
) -> None:
    transports = (credential.get("response") or {}).get("transports") or []
    await db.execute(
        text("SELECT auth.add_credential(:u, :cid, :pk, :n, :t, :name)"),
        {
            "u": user_id,
            "cid": verified.credential_id,
            "pk": verified.credential_public_key,
            "n": verified.sign_count,
            "t": [str(t) for t in transports],
            "name": name[:100] or "Passkey",
        },
    )


async def invitation_register_verify(
    db: AsyncSession,
    settings: Settings,
    token: str,
    challenge_id: str | None,
    credential: dict[str, Any],
    display_name: str | None,
    passkey_name: str,
) -> uuid.UUID:
    inv = await lookup_invitation(db, token)
    stored = await _consume_challenge(db, challenge_id, "register")
    if stored.invitation_id != inv.id:
        raise ApiError(400, "auth.challenge_expired")
    verified = _verify_registration(settings, credential, stored.challenge)
    user_id: uuid.UUID = (
        await db.execute(
            text("SELECT auth.accept_invitation(:i, :n)"), {"i": inv.id, "n": display_name}
        )
    ).scalar_one()
    await bind_actor(db, Actor(user_id=user_id))
    await _add_credential(db, user_id, verified, credential, passkey_name)
    return user_id


# --------------------------------------------------------------------------- extra passkeys
async def add_passkey_options(
    db: AsyncSession, settings: Settings, user_id: uuid.UUID
) -> tuple[str, uuid.UUID]:
    user = (
        await db.execute(
            text("SELECT email, display_name FROM users WHERE id = :u"), {"u": user_id}
        )
    ).one()
    return await _registration_options(
        db,
        settings,
        user_handle=user_id,
        email=user.email,
        display_name=user.display_name,
        existing_user=user_id,
        invitation_id=None,
    )


async def add_passkey_verify(
    db: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    challenge_id: str | None,
    credential: dict[str, Any],
    passkey_name: str,
) -> None:
    stored = await _consume_challenge(db, challenge_id, "register")
    if stored.user_id != user_id or stored.invitation_id is not None:
        raise ApiError(400, "auth.challenge_expired")
    verified = _verify_registration(settings, credential, stored.challenge)
    await _add_credential(db, user_id, verified, credential, passkey_name)


# --------------------------------------------------------------------------- TOTP
async def totp_begin(db: AsyncSession, settings: Settings, user_id: uuid.UUID) -> tuple[str, str]:
    existing = (await db.execute(text("SELECT * FROM auth.get_totp(:u)"), {"u": user_id})).first()
    if existing is not None and existing.confirmed:
        raise ApiError(409, "auth.totp_already_enabled")
    email = (
        await db.execute(text("SELECT email FROM users WHERE id = :u"), {"u": user_id})
    ).scalar_one()
    secret = totp.new_secret()
    await db.execute(
        text("SELECT auth.begin_totp(:u, :s)"),
        {"u": user_id, "s": encrypt(secret.encode(), user_id.bytes)},
    )
    return secret, totp.provisioning_uri(secret, email, settings.rp_name)


async def _check_totp(db: AsyncSession, user_id: uuid.UUID, code: str, confirm: bool) -> bool:
    row = (await db.execute(text("SELECT * FROM auth.get_totp(:u)"), {"u": user_id})).first()
    if row is None or (not confirm and not row.confirmed):
        return False
    secret = decrypt(row.secret_enc, user_id.bytes).decode()
    step = totp.matching_step(secret, code)
    if step is None:
        return False
    used: bool = (
        await db.execute(
            text("SELECT auth.use_totp_step(:u, :s, :c)"),
            {"u": user_id, "s": step, "c": confirm},
        )
    ).scalar_one()
    return used


async def totp_confirm(db: AsyncSession, user_id: uuid.UUID, code: str) -> None:
    row = (await db.execute(text("SELECT * FROM auth.get_totp(:u)"), {"u": user_id})).first()
    if row is None:
        raise ApiError(409, "auth.totp_not_started")
    if row.confirmed:
        raise ApiError(409, "auth.totp_already_enabled")
    if not await _check_totp(db, user_id, code, confirm=True):
        raise ApiError(400, "auth.totp_invalid")


async def totp_login(
    db: AsyncSession,
    sessions: async_sessionmaker[AsyncSession],
    settings: Settings,
    email: str,
    code: str,
) -> uuid.UUID:
    row = (
        await db.execute(text("SELECT * FROM auth.lookup_user_by_email(:e)"), {"e": email})
    ).first()
    if row is None or not row.is_active:
        raise ApiError(401, "auth.invalid_credentials")
    _ensure_not_locked(row.locked_until)
    if not await _check_totp(db, row.user_id, code, confirm=False):
        await record_failure(sessions, settings, row.user_id)
        raise ApiError(401, "auth.invalid_credentials")
    user_id: uuid.UUID = row.user_id
    return user_id
