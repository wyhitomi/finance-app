"""Accounts of an entity. Visibility also honours per-account grants (via RLS)."""

import datetime as dt
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, insert, select, update

from app.api.deps import DbSession
from app.api.errors import ApiError
from app.api.rbac import EntityContext, require_role
from app.db.models import Account, AccountType, MemberRole

router = APIRouter(prefix="/api/entities/{entity_id}/accounts", tags=["accounts"])

Viewer = Annotated[EntityContext, Depends(require_role(MemberRole.viewer))]
Approver = Annotated[EntityContext, Depends(require_role(MemberRole.approver))]
Owner = Annotated[EntityContext, Depends(require_role(MemberRole.owner))]


class AccountOut(BaseModel):
    id: uuid.UUID
    entity_id: uuid.UUID
    name: str
    type: AccountType
    currency: str
    opening_balance_cents: int
    opening_balance_date: dt.date | None
    institution: str | None
    archived: bool


def _out(a: Account) -> AccountOut:
    return AccountOut(
        id=a.id,
        entity_id=a.entity_id,
        name=a.name,
        type=a.type,
        currency=a.currency,
        opening_balance_cents=a.opening_balance_cents,
        opening_balance_date=a.opening_balance_date,
        institution=a.institution,
        archived=a.archived_at is not None,
    )


@router.get("")
async def list_accounts(
    ctx: Viewer, db: DbSession, include_archived: bool = False
) -> list[AccountOut]:
    query = select(Account).where(Account.entity_id == ctx.entity_id)
    if not include_archived:
        query = query.where(Account.archived_at.is_(None))
    rows = (await db.execute(query.order_by(Account.type, Account.name))).scalars()
    return [_out(a) for a in rows]


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    type: AccountType
    currency: str = Field(default="BRL", pattern=r"^[A-Z]{3}$")
    opening_balance_cents: int = Field(default=0, ge=-(10**15), le=10**15)
    opening_balance_date: dt.date | None = None
    institution: str | None = Field(default=None, max_length=200)


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_account(ctx: Approver, body: AccountIn, db: DbSession) -> AccountOut:
    account = (
        await db.execute(
            insert(Account).values(entity_id=ctx.entity_id, **body.model_dump()).returning(Account)
        )
    ).scalar_one()
    return _out(account)


async def _get(db: DbSession, entity_id: uuid.UUID, account_id: uuid.UUID) -> Account:
    account = (
        await db.execute(
            select(Account).where(Account.id == account_id, Account.entity_id == entity_id)
        )
    ).scalar_one_or_none()
    if account is None:
        raise ApiError(404, "errors.not_found")
    return account


@router.get("/{account_id}")
async def get_account(ctx: Viewer, account_id: uuid.UUID, db: DbSession) -> AccountOut:
    return _out(await _get(db, ctx.entity_id, account_id))


class AccountUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    type: AccountType | None = None
    opening_balance_cents: int | None = Field(default=None, ge=-(10**15), le=10**15)
    opening_balance_date: dt.date | None = None
    institution: str | None = Field(default=None, max_length=200)
    archived: bool | None = None


@router.patch("/{account_id}")
async def update_account(
    ctx: Approver, account_id: uuid.UUID, body: AccountUpdate, db: DbSession
) -> AccountOut:
    await _get(db, ctx.entity_id, account_id)
    values: dict[str, object] = body.model_dump(exclude_unset=True, exclude={"archived"})
    if body.archived is not None:
        values["archived_at"] = dt.datetime.now(dt.UTC) if body.archived else None
    if values:
        await db.execute(
            update(Account)
            .where(Account.id == account_id, Account.entity_id == ctx.entity_id)
            .values(**values)
        )
    return _out(await _get(db, ctx.entity_id, account_id))


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(ctx: Owner, account_id: uuid.UUID, db: DbSession) -> None:
    """Hard delete, only for accounts without transactions (otherwise archive it)."""
    await _get(db, ctx.entity_id, account_id)
    await db.execute(
        delete(Account).where(Account.id == account_id, Account.entity_id == ctx.entity_id)
    )
