"""User limit per company (Suyog, Dec 10): Versync staff set how many people a company may have.
Active users and pending invites count (the Owner too); API-key users and disabled users don't.
No limit set = no limit. The backend refuses, not only the screen."""

import asyncio

from httpx import ASGITransport, AsyncClient

from app.main import app
from tests.factories import login_as, make_workspace, staff_headers

INVITE = "/api/v1/users"


async def _role_id(c, headers, key):
    return next(
        r["id"] for r in (await c.get("/api/v1/roles", headers=headers)).json() if r["key"] == key
    )


async def _set_limit(tenant_id, limit):
    staff = await staff_headers()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as pc:
        r = await pc.put(
            f"/platform/tenants/{tenant_id}/user-limit", json={"user_limit": limit}, headers=staff
        )
        audit = await pc.get("/platform/audit", params={"target_id": str(tenant_id)}, headers=staff)
    assert r.status_code == 200, r.text
    return r.json(), audit.json()


def _used(out: dict) -> dict:
    """The answer also carries the paid-users facts (test_paid_users.py); here only the limit."""
    return {"used": out["used"], "limit": out["limit"]}


def _invite(n, role):
    return {"email": f"person{n}@client.com", "name": f"Person {n}", "role_id": role}


async def test_no_limit_by_default(client_for, mailer):
    tenant_id, slug = await make_workspace()
    c = client_for(slug)
    _, owner = await login_as(tenant_id, "owner")
    role = await _role_id(c, owner, "sales_user")
    for n in range(3):
        assert (await c.post(INVITE, json=_invite(n, role), headers=owner)).status_code == 201
    r = await c.get(f"{INVITE}/limit", headers=owner)
    assert _used(r.json()) == {"used": 4, "limit": None}


async def test_limit_blocks_the_next_invite_and_counts_invites_and_the_owner(client_for, mailer):
    tenant_id, slug = await make_workspace()
    c = client_for(slug)
    _, owner = await login_as(tenant_id, "owner")
    role = await _role_id(c, owner, "sales_user")
    out, audit = await _set_limit(tenant_id, 3)
    assert out == {"used": 1, "user_limit": 3}
    assert "tenant.user_limit_changed" in [a["action"] for a in audit]

    assert (await c.post(INVITE, json=_invite(1, role), headers=owner)).status_code == 201
    assert (await c.post(INVITE, json=_invite(2, role), headers=owner)).status_code == 201
    full = await c.post(INVITE, json=_invite(3, role), headers=owner)  # owner + 2 invites = 3
    assert full.status_code == 409
    assert "Your plan has 3 users" in full.json()["detail"]
    assert _used((await c.get(f"{INVITE}/limit", headers=owner)).json()) == {"used": 3, "limit": 3}


async def test_disabling_frees_a_place_and_enabling_needs_one(client_for, mailer):
    tenant_id, slug = await make_workspace()
    c = client_for(slug)
    _, owner = await login_as(tenant_id, "owner")
    rep, _ = await login_as(tenant_id, "sales_user")
    role = await _role_id(c, owner, "sales_user")
    await _set_limit(tenant_id, 2)  # owner + rep

    assert (await c.post(INVITE, json=_invite(1, role), headers=owner)).status_code == 409
    assert (await c.post(f"{INVITE}/{rep}/disable", headers=owner)).status_code == 200
    assert (await c.post(INVITE, json=_invite(1, role), headers=owner)).status_code == 201
    back = await c.post(f"{INVITE}/{rep}/enable", headers=owner)  # the place was taken
    assert back.status_code == 409

    await _set_limit(tenant_id, None)  # no limit again
    assert (await c.post(f"{INVITE}/{rep}/enable", headers=owner)).status_code == 200


async def test_lowering_the_limit_removes_nobody(client_for):
    tenant_id, slug = await make_workspace()
    c = client_for(slug)
    _, owner = await login_as(tenant_id, "owner")
    for _ in range(3):
        await login_as(tenant_id, "sales_user")
    out, _ = await _set_limit(tenant_id, 2)
    assert out == {"used": 4, "user_limit": 2}
    me = await c.get("/api/v1/auth/me", headers=owner)
    assert me.status_code == 200  # everyone keeps working


async def test_two_invites_at_once_cannot_both_take_the_last_place(client_for, mailer):
    tenant_id, slug = await make_workspace()
    c = client_for(slug)
    _, owner = await login_as(tenant_id, "owner")
    role = await _role_id(c, owner, "sales_user")
    await _set_limit(tenant_id, 2)
    a, b = await asyncio.gather(
        c.post(INVITE, json=_invite(1, role), headers=owner),
        c.post(INVITE, json=_invite(2, role), headers=owner),
    )
    assert sorted([a.status_code, b.status_code]) == [201, 409]


async def test_each_company_has_its_own_limit(client_for, mailer):
    tenant_a, slug_a = await make_workspace()
    tenant_b, slug_b = await make_workspace()
    _, owner_a = await login_as(tenant_a, "owner")
    _, owner_b = await login_as(tenant_b, "owner")
    for _ in range(3):
        await login_as(tenant_b, "sales_user")
    out, _ = await _set_limit(tenant_a, 2)
    assert out["used"] == 1  # company B's people never counted for A
    a = client_for(slug_a)
    b = client_for(slug_b)
    seen_a = (await a.get(f"{INVITE}/limit", headers=owner_a)).json()
    seen_b = (await b.get(f"{INVITE}/limit", headers=owner_b)).json()
    assert _used(seen_a) == {"used": 1, "limit": 2}
    assert _used(seen_b) == {"used": 4, "limit": None}
    role_b = await _role_id(b, owner_b, "sales_user")
    assert (await b.post(INVITE, json=_invite(9, role_b), headers=owner_b)).status_code == 201


async def test_only_user_managers_see_the_limit_and_only_staff_set_it(client_for):
    tenant_id, slug = await make_workspace()
    c = client_for(slug)
    _, rep = await login_as(tenant_id, "sales_user")
    assert (await c.get(f"{INVITE}/limit", headers=rep)).status_code == 403
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as pc:
        r = await pc.put(
            f"/platform/tenants/{tenant_id}/user-limit", json={"user_limit": 50}, headers=rep
        )
        zero = await pc.put(
            f"/platform/tenants/{tenant_id}/user-limit",
            json={"user_limit": 0},
            headers=await staff_headers(),
        )
    assert r.status_code == 401 and zero.status_code == 422
