"""Authentication endpoints: passkeys, TOTP fallback, invitations, sessions."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Body, Cookie, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.api.deps import CurrentPrincipal, DbSession, SettingsDep, client_ip, get_sessionmaker
from app.api.errors import ApiError
from app.auth import service
from app.config import Settings

router = APIRouter(prefix="/api/auth", tags=["auth"])

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"

Credential = Annotated[dict[str, Any], Body(embed=True)]


class OkOut(BaseModel):
    ok: bool = True


def _set_challenge(response: Response, settings: Settings, challenge_id: uuid.UUID) -> None:
    response.set_cookie(
        settings.challenge_cookie,
        str(challenge_id),
        max_age=300,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/api/auth",
    )


def _set_session(response: Response, settings: Settings, new: service.NewSession) -> None:
    response.delete_cookie(settings.challenge_cookie, path="/api/auth")
    response.set_cookie(
        settings.session_cookie,
        new.token,
        max_age=new.max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
        path="/",
    )


def _json(response: Response, payload: str) -> Response:
    return Response(content=payload, media_type="application/json", headers=response.headers)


async def _rate_limit_ip(request: Request, settings: Settings) -> None:
    await service.enforce_rate_limit(
        get_sessionmaker(request),
        settings,
        [f"ip:{client_ip(request)}"],
        settings.login_rate_per_ip,
    )


# --------------------------------------------------------------------------- passkey login
@router.post("/passkey/login/options")
async def passkey_login_options(
    request: Request, response: Response, db: DbSession, settings: SettingsDep
) -> Response:
    await _rate_limit_ip(request, settings)
    options, challenge_id = await service.passkey_login_options(db, settings)
    _set_challenge(response, settings, challenge_id)
    return _json(response, options)


@router.post("/passkey/login/verify")
async def passkey_login_verify(
    request: Request,
    response: Response,
    db: DbSession,
    settings: SettingsDep,
    credential: Credential,
    finapp_challenge: Annotated[str | None, Cookie()] = None,
) -> OkOut:
    await _rate_limit_ip(request, settings)
    user_id = await service.passkey_login_verify(
        db, get_sessionmaker(request), settings, finapp_challenge, credential
    )
    new = await service.start_session(
        db, settings, user_id, "passkey", client_ip(request), request.headers.get("user-agent")
    )
    _set_session(response, settings, new)
    return OkOut()


# --------------------------------------------------------------------------- TOTP login
class TotpLoginIn(BaseModel):
    email: str = Field(max_length=320, pattern=EMAIL_PATTERN)
    code: str = Field(min_length=6, max_length=8)


@router.post("/totp/login")
async def totp_login(
    request: Request, response: Response, db: DbSession, settings: SettingsDep, body: TotpLoginIn
) -> OkOut:
    email = body.email.lower()
    await service.enforce_rate_limit(
        get_sessionmaker(request),
        settings,
        [f"ip:{client_ip(request)}"],
        settings.login_rate_per_ip,
    )
    await service.enforce_rate_limit(
        get_sessionmaker(request), settings, [f"email:{email}"], settings.login_rate_per_account
    )
    user_id = await service.totp_login(db, get_sessionmaker(request), settings, email, body.code)
    new = await service.start_session(
        db, settings, user_id, "totp", client_ip(request), request.headers.get("user-agent")
    )
    _set_session(response, settings, new)
    return OkOut()


# --------------------------------------------------------------------------- logout / sessions
@router.post("/logout")
async def logout(
    request: Request, response: Response, db: DbSession, settings: SettingsDep
) -> OkOut:
    token = request.cookies.get(settings.session_cookie)
    if token:
        await service.end_session(db, token)
    response.delete_cookie(settings.session_cookie, path="/")
    return OkOut()


class SessionOut(BaseModel):
    id: uuid.UUID
    method: str
    created_at: str
    last_seen_at: str
    user_agent: str | None
    current: bool


@router.get("/sessions")
async def list_sessions(db: DbSession, principal: CurrentPrincipal) -> list[SessionOut]:
    rows = await db.execute(
        text(
            "SELECT id, method, created_at, last_seen_at, user_agent FROM sessions "
            "WHERE revoked_at IS NULL AND expires_at > now() ORDER BY last_seen_at DESC"
        )
    )
    return [
        SessionOut(
            id=r.id,
            method=r.method,
            created_at=r.created_at.isoformat(),
            last_seen_at=r.last_seen_at.isoformat(),
            user_agent=r.user_agent,
            current=r.id == principal.session_id,
        )
        for r in rows
    ]


@router.delete("/sessions/{session_id}")
async def revoke_session(
    session_id: uuid.UUID, db: DbSession, principal: CurrentPrincipal
) -> OkOut:
    result = await db.execute(
        text("UPDATE sessions SET revoked_at = now() WHERE id = :id AND revoked_at IS NULL"),
        {"id": session_id},
    )
    if result.rowcount == 0:  # type: ignore[attr-defined]
        raise ApiError(404, "errors.not_found")
    return OkOut()


# --------------------------------------------------------------------------- me
class EntityOut(BaseModel):
    id: uuid.UUID
    name: str
    kind: str
    role: str
    default_currency: str


class MeOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    locale: str
    totp_enabled: bool
    passkeys: int
    entities: list[EntityOut]


@router.get("/me")
async def me(db: DbSession, principal: CurrentPrincipal) -> MeOut:
    uid = principal.user_id
    user = (
        await db.execute(
            text("SELECT id, email, display_name, locale FROM users WHERE id = :u"), {"u": uid}
        )
    ).one()
    totp = (await db.execute(text("SELECT * FROM auth.get_totp(:u)"), {"u": uid})).first()
    passkeys = (await db.execute(text("SELECT count(*) FROM webauthn_credentials"))).scalar_one()
    entities = await db.execute(
        text(
            "SELECT e.id, e.name, e.kind, m.role, e.default_currency FROM entities e "
            "JOIN memberships m ON m.entity_id = e.id AND m.user_id = :u "
            "WHERE e.archived_at IS NULL ORDER BY e.kind, e.name"
        ),
        {"u": uid},
    )
    return MeOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        locale=user.locale,
        totp_enabled=bool(totp and totp.confirmed),
        passkeys=passkeys,
        entities=[
            EntityOut(
                id=e.id, name=e.name, kind=e.kind, role=e.role, default_currency=e.default_currency
            )
            for e in entities
        ],
    )


# --------------------------------------------------------------------------- invitations
class InvitationOut(BaseModel):
    email: str
    display_name: str | None
    entity_name: str | None
    role: str | None
    existing_user: bool


@router.get("/invitations/{token}")
async def get_invitation(token: str, db: DbSession) -> InvitationOut:
    inv = await service.lookup_invitation(db, token)
    return InvitationOut(
        email=inv.email,
        display_name=inv.display_name,
        entity_name=inv.entity_name,
        role=inv.role,
        existing_user=inv.user_id is not None,
    )


class RegisterOptionsIn(BaseModel):
    display_name: str | None = Field(default=None, max_length=200)


@router.post("/invitations/{token}/register/options")
async def invitation_register_options(
    token: str,
    request: Request,
    response: Response,
    db: DbSession,
    settings: SettingsDep,
    body: RegisterOptionsIn,
) -> Response:
    await _rate_limit_ip(request, settings)
    options, challenge_id = await service.invitation_register_options(
        db, settings, token, body.display_name
    )
    _set_challenge(response, settings, challenge_id)
    return _json(response, options)


class RegisterVerifyIn(BaseModel):
    credential: dict[str, Any]
    display_name: str | None = Field(default=None, max_length=200)
    passkey_name: str = Field(default="Passkey", max_length=100)


@router.post("/invitations/{token}/register/verify")
async def invitation_register_verify(
    token: str,
    request: Request,
    response: Response,
    db: DbSession,
    settings: SettingsDep,
    body: RegisterVerifyIn,
    finapp_challenge: Annotated[str | None, Cookie()] = None,
) -> OkOut:
    await _rate_limit_ip(request, settings)
    user_id = await service.invitation_register_verify(
        db,
        settings,
        token,
        finapp_challenge,
        body.credential,
        body.display_name,
        body.passkey_name,
    )
    new = await service.start_session(
        db, settings, user_id, "passkey", client_ip(request), request.headers.get("user-agent")
    )
    _set_session(response, settings, new)
    return OkOut()


# --------------------------------------------------------------------------- manage factors
@router.post("/passkeys/options")
async def add_passkey_options(
    response: Response, db: DbSession, settings: SettingsDep, principal: CurrentPrincipal
) -> Response:
    options, challenge_id = await service.add_passkey_options(db, settings, principal.user_id)
    _set_challenge(response, settings, challenge_id)
    return _json(response, options)


class AddPasskeyIn(BaseModel):
    credential: dict[str, Any]
    passkey_name: str = Field(default="Passkey", max_length=100)


@router.post("/passkeys/verify")
async def add_passkey_verify(
    db: DbSession,
    settings: SettingsDep,
    principal: CurrentPrincipal,
    body: AddPasskeyIn,
    finapp_challenge: Annotated[str | None, Cookie()] = None,
) -> OkOut:
    await service.add_passkey_verify(
        db, settings, principal.user_id, finapp_challenge, body.credential, body.passkey_name
    )
    return OkOut()


class TotpSetupOut(BaseModel):
    secret: str
    otpauth_uri: str


@router.post("/totp/setup")
async def totp_setup(
    db: DbSession, settings: SettingsDep, principal: CurrentPrincipal
) -> TotpSetupOut:
    secret, uri = await service.totp_begin(db, settings, principal.user_id)
    return TotpSetupOut(secret=secret, otpauth_uri=uri)


class TotpCodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=8)


@router.post("/totp/confirm")
async def totp_confirm(db: DbSession, principal: CurrentPrincipal, body: TotpCodeIn) -> OkOut:
    await service.totp_confirm(db, principal.user_id, body.code)
    return OkOut()
