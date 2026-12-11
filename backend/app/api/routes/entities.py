"""Entities, members, account grants, invitations and service accounts."""

import datetime as dt
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, insert, select, text, update

from app.api.deps import CurrentPrincipal, DbSession, SettingsDep
from app.api.errors import ApiError
from app.api.rbac import KNOWN_SCOPES, EntityContext, require_role
from app.auth.crypto import hash_token, new_token
from app.db.models import (
    AccountGrant,
    Entity,
    EntityKind,
    Invitation,
    MemberRole,
    Membership,
    ServiceAccount,
    User,
)

router = APIRouter(prefix="/api/entities", tags=["entities"])

CURRENCY = Field(default="BRL", pattern=r"^[A-Z]{3}$")
Viewer = Annotated[EntityContext, Depends(require_role(MemberRole.viewer))]
Owner = Annotated[EntityContext, Depends(require_role(MemberRole.owner))]


# --------------------------------------------------------------------------- entities
class EntityOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    name: str
    kind: EntityKind
    default_currency: str
    role: MemberRole
    archived: bool


@router.get("")
async def list_entities(db: DbSession, principal: CurrentPrincipal) -> list[EntityOut]:
    rows = await db.execute(
        text(
            "SELECT e.*, app.actor_role(e.id) AS role FROM entities e "
            "WHERE e.archived_at IS NULL ORDER BY e.kind, e.name"
        )
    )
    return [
        EntityOut(
            id=r.id,
            tenant_id=r.tenant_id,
            name=r.name,
            kind=r.kind,
            default_currency=r.default_currency,
            role=r.role,
            archived=False,
        )
        for r in rows
    ]


class EntityCreate(BaseModel):
    tenant_id: uuid.UUID
    name: str = Field(min_length=1, max_length=200)
    kind: EntityKind
    default_currency: str = CURRENCY


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_entity(
    body: EntityCreate, db: DbSession, principal: CurrentPrincipal
) -> EntityOut:
    principal.user_id  # noqa: B018 — service accounts cannot create entities
    new_id = (
        await db.execute(
            text("SELECT app.create_entity(:t, :n, :k, :c)"),
            {"t": body.tenant_id, "n": body.name, "k": body.kind.value, "c": body.default_currency},
        )
    ).scalar_one()
    return await _entity_out(db, new_id)


async def _entity_out(db: DbSession, entity_id: uuid.UUID) -> EntityOut:
    e = (await db.execute(select(Entity).where(Entity.id == entity_id))).scalar_one_or_none()
    if e is None:
        raise ApiError(404, "errors.not_found")
    role = (await db.execute(text("SELECT app.actor_role(:e)"), {"e": entity_id})).scalar_one()
    return EntityOut(
        id=e.id,
        tenant_id=e.tenant_id,
        name=e.name,
        kind=e.kind,
        default_currency=e.default_currency,
        role=role,
        archived=e.archived_at is not None,
    )


@router.get("/{entity_id}")
async def get_entity(ctx: Viewer, db: DbSession) -> EntityOut:
    return await _entity_out(db, ctx.entity_id)


class EntityUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    default_currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    archived: bool | None = None


@router.patch("/{entity_id}")
async def update_entity(ctx: Owner, body: EntityUpdate, db: DbSession) -> EntityOut:
    values: dict[str, object] = body.model_dump(exclude_none=True, exclude={"archived"})
    if body.archived is not None:
        values["archived_at"] = dt.datetime.now(dt.UTC) if body.archived else None
    if values:
        await db.execute(update(Entity).where(Entity.id == ctx.entity_id).values(**values))
    return await _entity_out(db, ctx.entity_id)


# --------------------------------------------------------------------------- members
class MemberOut(BaseModel):
    user_id: uuid.UUID
    display_name: str
    email: str
    role: MemberRole
    account_ids: list[uuid.UUID] | None  # None = all accounts


@router.get("/{entity_id}/members")
async def list_members(ctx: Viewer, db: DbSession) -> list[MemberOut]:
    rows = (
        await db.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .where(Membership.entity_id == ctx.entity_id)
            .order_by(User.display_name)
        )
    ).all()
    grants: dict[uuid.UUID, list[uuid.UUID]] = {}
    if ctx.role == MemberRole.owner:
        for g in (
            await db.execute(select(AccountGrant).where(AccountGrant.entity_id == ctx.entity_id))
        ).scalars():
            grants.setdefault(g.user_id, []).append(g.account_id)
    return [
        MemberOut(
            user_id=u.id,
            display_name=u.display_name,
            email=u.email,
            role=m.role,
            account_ids=grants.get(u.id),
        )
        for m, u in rows
    ]


class MemberUpdate(BaseModel):
    role: MemberRole


@router.patch("/{entity_id}/members/{user_id}")
async def update_member(
    ctx: Owner, user_id: uuid.UUID, body: MemberUpdate, db: DbSession
) -> MemberUpdate:
    result = await db.execute(
        update(Membership)
        .where(Membership.entity_id == ctx.entity_id, Membership.user_id == user_id)
        .values(role=body.role)
    )
    if result.rowcount == 0:  # type: ignore[attr-defined]
        raise ApiError(404, "errors.not_found")
    await db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    return body


@router.delete("/{entity_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(ctx: Owner, user_id: uuid.UUID, db: DbSession) -> None:
    result = await db.execute(
        delete(Membership).where(
            Membership.entity_id == ctx.entity_id, Membership.user_id == user_id
        )
    )
    if result.rowcount == 0:  # type: ignore[attr-defined]
        raise ApiError(404, "errors.not_found")
    await db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))


class GrantsIn(BaseModel):
    account_ids: list[uuid.UUID] | None = Field(
        description="Accounts the member may see; null or empty = all accounts"
    )


@router.put("/{entity_id}/members/{user_id}/account-grants")
async def set_account_grants(
    ctx: Owner, user_id: uuid.UUID, body: GrantsIn, db: DbSession
) -> GrantsIn:
    await db.execute(
        delete(AccountGrant).where(
            AccountGrant.entity_id == ctx.entity_id, AccountGrant.user_id == user_id
        )
    )
    for account_id in set(body.account_ids or []):
        await db.execute(
            insert(AccountGrant).values(
                entity_id=ctx.entity_id, user_id=user_id, account_id=account_id
            )
        )
    return body


# --------------------------------------------------------------------------- invitations
class InvitationIn(BaseModel):
    email: str = Field(max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    role: MemberRole
    display_name: str | None = Field(default=None, max_length=200)


class InvitationCreated(BaseModel):
    id: uuid.UUID
    invite_url: str  # contains the secret token: shown once
    expires_at: dt.datetime


@router.post("/{entity_id}/invitations", status_code=status.HTTP_201_CREATED)
async def create_invitation(
    ctx: Owner, body: InvitationIn, db: DbSession, settings: SettingsDep
) -> InvitationCreated:
    token = new_token("inv_")
    expires = dt.datetime.now(dt.UTC) + dt.timedelta(hours=settings.invitation_ttl_hours)
    inv_id = (
        await db.execute(
            insert(Invitation)
            .values(
                token_hash=hash_token(token),
                email=body.email.lower(),
                display_name=body.display_name,
                entity_id=ctx.entity_id,
                role=body.role,
                invited_by=ctx.principal.user_id,
                expires_at=expires,
            )
            .returning(Invitation.id)
        )
    ).scalar_one()
    return InvitationCreated(
        id=inv_id, invite_url=f"{settings.public_origin}/invite/{token}", expires_at=expires
    )


class InvitationOut(BaseModel):
    id: uuid.UUID
    email: str
    role: MemberRole | None
    expires_at: dt.datetime
    accepted_at: dt.datetime | None


@router.get("/{entity_id}/invitations")
async def list_invitations(ctx: Owner, db: DbSession) -> list[InvitationOut]:
    rows = (
        await db.execute(
            select(
                Invitation.id,
                Invitation.email,
                Invitation.role,
                Invitation.expires_at,
                Invitation.accepted_at,
            )
            .where(Invitation.entity_id == ctx.entity_id)
            .order_by(Invitation.created_at.desc())
        )
    ).all()
    return [InvitationOut.model_validate(r, from_attributes=True) for r in rows]


@router.delete("/{entity_id}/invitations/{invitation_id}", status_code=204)
async def delete_invitation(ctx: Owner, invitation_id: uuid.UUID, db: DbSession) -> None:
    result = await db.execute(
        delete(Invitation).where(
            Invitation.id == invitation_id, Invitation.entity_id == ctx.entity_id
        )
    )
    if result.rowcount == 0:  # type: ignore[attr-defined]
        raise ApiError(404, "errors.not_found")


# --------------------------------------------------------------------------- service accounts
class ServiceAccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    scopes: list[str] = Field(default_factory=lambda: ["read"])
    expires_in_days: int = Field(default=90, ge=1, le=365)


class ServiceAccountOut(BaseModel):
    id: uuid.UUID
    name: str
    token_prefix: str
    scopes: list[str]
    expires_at: dt.datetime
    revoked_at: dt.datetime | None
    last_used_at: dt.datetime | None


# Never select token_hash: finance_api has no privilege on it.
SA_PUBLIC_COLUMNS = (
    ServiceAccount.id,
    ServiceAccount.name,
    ServiceAccount.token_prefix,
    ServiceAccount.scopes,
    ServiceAccount.expires_at,
    ServiceAccount.revoked_at,
    ServiceAccount.last_used_at,
)


class ServiceAccountCreated(ServiceAccountOut):
    token: str  # shown once; only its hash is stored


@router.post("/{entity_id}/service-accounts", status_code=status.HTTP_201_CREATED)
async def create_service_account(
    ctx: Owner, body: ServiceAccountIn, db: DbSession
) -> ServiceAccountCreated:
    unknown = set(body.scopes) - KNOWN_SCOPES
    if unknown:
        raise ApiError(422, "errors.validation")
    token = new_token("fa_")
    sa = (
        await db.execute(
            insert(ServiceAccount)
            .values(
                entity_id=ctx.entity_id,
                name=body.name,
                token_prefix=token[:10],
                token_hash=hash_token(token),
                scopes=sorted(set(body.scopes)),
                expires_at=dt.datetime.now(dt.UTC) + dt.timedelta(days=body.expires_in_days),
                created_by=ctx.principal.user_id,
            )
            .returning(*SA_PUBLIC_COLUMNS)
        )
    ).one()
    return ServiceAccountCreated(
        **ServiceAccountOut.model_validate(sa, from_attributes=True).model_dump(), token=token
    )


@router.get("/{entity_id}/service-accounts")
async def list_service_accounts(ctx: Owner, db: DbSession) -> list[ServiceAccountOut]:
    rows = (
        await db.execute(
            select(*SA_PUBLIC_COLUMNS)
            .where(ServiceAccount.entity_id == ctx.entity_id)
            .order_by(ServiceAccount.created_at)
        )
    ).all()
    return [ServiceAccountOut.model_validate(r, from_attributes=True) for r in rows]


@router.post("/{entity_id}/service-accounts/{sa_id}/revoke")
async def revoke_service_account(ctx: Owner, sa_id: uuid.UUID, db: DbSession) -> ServiceAccountOut:
    sa = (
        await db.execute(
            update(ServiceAccount)
            .where(ServiceAccount.id == sa_id, ServiceAccount.entity_id == ctx.entity_id)
            .values(revoked_at=dt.datetime.now(dt.UTC))
            .returning(*SA_PUBLIC_COLUMNS)
        )
    ).one_or_none()
    if sa is None:
        raise ApiError(404, "errors.not_found")
    return ServiceAccountOut.model_validate(sa, from_attributes=True)
