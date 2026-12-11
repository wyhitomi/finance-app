"""RBAC at the API layer (first layer; RLS is the second) and the minimal CRUD."""

from collections.abc import Callable
from typing import Any

import httpx
import psycopg

from tests.api_fixtures import ORIGIN
from tests.conftest import TestDatabase
from tests.world import World

Login = Callable[[Any], Any]


async def test_entity_list_shows_only_memberships(login: Login, world: World) -> None:
    alice: httpx.AsyncClient = await login(world.users["alice"])
    rows = (await alice.get("/api/entities")).json()
    mine = {
        r["name"]: r["role"] for r in rows if r["id"] in {str(v) for v in world.entities.values()}
    }
    assert mine == {"Entity A": "owner", "Entity S": "viewer", "Entity R": "approver"}


async def test_non_member_gets_404_not_403(login: Login, world: World) -> None:
    alice: httpx.AsyncClient = await login(world.users["alice"])
    b = world.entities["B"]
    for path in (f"/api/entities/{b}", f"/api/entities/{b}/accounts", f"/api/entities/{b}/members"):
        assert (await alice.get(path)).status_code == 404, path
    r = await alice.post(f"/api/entities/{b}/accounts", json={"name": "X", "type": "cash"})
    assert r.status_code == 404


async def test_account_creation_requires_approver(login: Login, world: World) -> None:
    s = world.entities["S"]
    body = {"name": "Caixinha nova", "type": "savings_box", "opening_balance_cents": 12345}
    alice: httpx.AsyncClient = await login(world.users["alice"])  # viewer in S
    carol: httpx.AsyncClient = await login(world.users["carol"])  # editor in S
    bob: httpx.AsyncClient = await login(world.users["bob"])  # owner in S
    assert (await alice.post(f"/api/entities/{s}/accounts", json=body)).status_code == 403
    assert (await carol.post(f"/api/entities/{s}/accounts", json=body)).status_code == 403
    r = await bob.post(f"/api/entities/{s}/accounts", json=body)
    assert r.status_code == 201, r.text
    created = r.json()
    assert created["opening_balance_cents"] == 12345 and created["currency"] == "BRL"
    # Everyone in S can list it; only the owner can delete it.
    assert any(
        a["id"] == created["id"] for a in (await alice.get(f"/api/entities/{s}/accounts")).json()
    )
    assert (await carol.delete(f"/api/entities/{s}/accounts/{created['id']}")).status_code == 403
    assert (await bob.delete(f"/api/entities/{s}/accounts/{created['id']}")).status_code == 204


async def test_account_validation(login: Login, world: World) -> None:
    bob: httpx.AsyncClient = await login(world.users["bob"])
    b = world.entities["B"]
    r = await bob.post(f"/api/entities/{b}/accounts", json={"name": "X", "type": "nope"})
    assert r.status_code == 422
    r = await bob.post(
        f"/api/entities/{b}/accounts", json={"name": "X", "type": "cash", "currency": "real"}
    )
    assert r.status_code == 422
    # Name must be unique within the entity.
    r = await bob.post(f"/api/entities/{b}/accounts", json={"name": "Conta B1", "type": "cash"})
    assert r.status_code == 409


async def test_account_with_transactions_cannot_be_deleted(login: Login, world: World) -> None:
    bob: httpx.AsyncClient = await login(world.users["bob"])
    r = await bob.delete(f"/api/entities/{world.entities['B']}/accounts/{world.accounts['B1']}")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "errors.in_use"


async def test_restricted_member_sees_and_edits_only_granted_accounts(
    login: Login, world: World
) -> None:
    alice: httpx.AsyncClient = await login(world.users["alice"])
    r_entity = world.entities["R"]
    accounts = (await alice.get(f"/api/entities/{r_entity}/accounts")).json()
    assert [a["id"] for a in accounts] == [str(world.accounts["R1"])]
    hidden = f"/api/entities/{r_entity}/accounts/{world.accounts['R2']}"
    assert (await alice.get(hidden)).status_code == 404
    assert (await alice.patch(hidden, json={"name": "x"})).status_code == 404


async def test_owner_manages_roles_and_grants(login: Login, world: World) -> None:
    bob: httpx.AsyncClient = await login(world.users["bob"])
    alice: httpx.AsyncClient = await login(world.users["alice"])
    s = world.entities["S"]
    # alice (viewer) cannot manage members.
    r = await alice.patch(
        f"/api/entities/{s}/members/{world.users['carol']}", json={"role": "viewer"}
    )
    assert r.status_code == 403
    # bob restricts alice to S1 in S, then lifts the restriction.
    grants = f"/api/entities/{s}/members/{world.users['alice']}/account-grants"
    r = await bob.put(grants, json={"account_ids": [str(world.accounts["S1"])]})
    assert r.status_code == 200
    members = {m["user_id"]: m for m in (await bob.get(f"/api/entities/{s}/members")).json()}
    assert members[str(world.users["alice"])]["account_ids"] == [str(world.accounts["S1"])]
    assert (await bob.put(grants, json={"account_ids": None})).status_code == 200
    # The last owner cannot be demoted.
    r = await bob.patch(f"/api/entities/{s}/members/{world.users['bob']}", json={"role": "viewer"})
    assert r.status_code == 422


async def test_owner_invites_member(login: Login, world: World) -> None:
    bob: httpx.AsyncClient = await login(world.users["bob"])
    alice: httpx.AsyncClient = await login(world.users["alice"])
    b, s = world.entities["B"], world.entities["S"]
    body = {"email": "Contabil@Example.test", "role": "viewer"}
    assert (await alice.post(f"/api/entities/{s}/invitations", json=body)).status_code == 403
    r = await bob.post(f"/api/entities/{b}/invitations", json=body)
    assert r.status_code == 201, r.text
    assert r.json()["invite_url"].startswith(f"{ORIGIN}/invite/inv_")
    listed = (await bob.get(f"/api/entities/{b}/invitations")).json()
    assert any(i["email"] == "contabil@example.test" for i in listed)


async def test_owner_creates_entity_and_becomes_owner(
    login: Login, world: World, test_db: TestDatabase
) -> None:
    alice: httpx.AsyncClient = await login(world.users["alice"])
    xavier: httpx.AsyncClient = await login(world.users["xavier"])
    tenant = next(
        e["tenant_id"]
        for e in (await alice.get("/api/entities")).json()
        if e["id"] == str(world.entities["A"])
    )
    body = {"tenant_id": tenant, "name": "Nova Empresa", "kind": "company"}
    assert (await xavier.post("/api/entities", json=body)).status_code == 403
    r = await alice.post("/api/entities", json=body)
    assert r.status_code == 201, r.text
    assert r.json()["role"] == "owner"
    with psycopg.connect(test_db.owner_url) as c:
        audit = c.execute(
            "SELECT actor_user_id FROM audit_log WHERE table_name = 'entities' AND row_id = %s",
            (r.json()["id"],),
        ).fetchone()
    assert audit == (world.users["alice"],)


async def test_service_account_reads_with_token_but_cannot_manage(
    login: Login, world: World, client: httpx.AsyncClient
) -> None:
    bob: httpx.AsyncClient = await login(world.users["bob"])
    b = world.entities["B"]
    r = await bob.post(
        f"/api/entities/{b}/service-accounts", json={"name": "IA", "scopes": ["read"]}
    )
    assert r.status_code == 201, r.text
    token, sa_id = r.json()["token"], r.json()["id"]
    assert token.startswith("fa_")
    assert "token" not in (await bob.get(f"/api/entities/{b}/service-accounts")).json()[0]

    headers = {"Authorization": f"Bearer {token}"}
    bot = httpx.AsyncClient(transport=client._transport, base_url=ORIGIN, headers=headers)
    async with bot:
        accounts = (await bot.get(f"/api/entities/{b}/accounts")).json()
        assert {a["entity_id"] for a in accounts} == {str(b)}
        assert (await bot.get(f"/api/entities/{world.entities['A']}")).status_code == 404
        r = await bot.post(f"/api/entities/{b}/accounts", json={"name": "Bot", "type": "cash"})
        assert r.status_code == 403
        assert (
            await bot.post(f"/api/entities/{b}/service-accounts", json={"name": "x"})
        ).status_code == 403
        await bob.post(f"/api/entities/{b}/service-accounts/{sa_id}/revoke")
        assert (await bot.get(f"/api/entities/{b}/accounts")).status_code == 401


async def test_unknown_service_account_scope_rejected(login: Login, world: World) -> None:
    bob: httpx.AsyncClient = await login(world.users["bob"])
    r = await bob.post(
        f"/api/entities/{world.entities['B']}/service-accounts",
        json={"name": "IA", "scopes": ["approve"]},
    )
    assert r.status_code == 422
