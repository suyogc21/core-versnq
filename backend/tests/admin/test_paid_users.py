"""Paid users (Suyog, Dec 11; docs/plans/seats-plan.md).

A company pays for N users. Up to the staff-set maximum, the Owner may add more after agreeing
to the cost shown, for the exact price shown. Only the Owner may agree. In a trial, users are
free up to the maximum and paid users follow usage. The next bill counts the most paid users
since the last payment. Companies without paid users work exactly as before."""

import asyncio
from datetime import date, timedelta

from httpx import ASGITransport, AsyncClient
from sqlalchemy import update

from app.core.config import get_settings
from app.core.tenancy import platform_session
from app.main import app
from app.modules.users.seats import show
from app.platform.models import Tenant, india_today
from tests.factories import login_as, make_workspace, staff_headers

USERS = "/api/v1/users"
PRICE = 39_900  # ₹399 in paise; any staff-entered price works the same


async def _role(c, headers, key="sales_user"):
    roles = (await c.get("/api/v1/roles", headers=headers)).json()
    return next(r["id"] for r in roles if r["key"] == key)


def _invite(n, role, **agree):
    return {"email": f"p{n}@client.com", "name": f"Person {n}", "role_id": role} | agree


def _yes(price=PRICE):
    return {"confirm_extra_cost": True, "price_seen_minor": price}


async def _set(tenant_id, **values):
    async with platform_session() as s:
        await s.execute(update(Tenant).where(Tenant.id == tenant_id).values(**values))


async def _paid_company(paid=1, limit=5, price=PRICE):
    tenant_id, slug = await make_workspace()
    paid_until = india_today() + timedelta(days=20)
    await _set(
        tenant_id,
        plan="paid",
        paid_until=paid_until,
        price_per_user_minor=price,
        paid_users=paid,
        peak_paid_users=paid,
        user_limit=limit,
    )
    return tenant_id, slug, paid_until


async def _staff(method, path, **kw):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as pc:
        return await getattr(pc, method)(path, headers=await staff_headers(), **kw)


async def test_without_paid_users_nothing_changes(client_for, mailer):
    tenant_id, slug = await make_workspace()
    await _set(tenant_id, plan="paid", price_per_user_minor=PRICE, user_limit=3)
    c = client_for(slug)
    _, owner = await login_as(tenant_id, "owner")
    role = await _role(c, owner)
    assert (await c.post(USERS, json=_invite(1, role), headers=owner)).status_code == 201
    assert (await c.post(USERS, json=_invite(2, role), headers=owner)).status_code == 201
    full = await c.post(USERS, json=_invite(3, role, **_yes()), headers=owner)
    assert full.status_code == 409 and full.json()["code"] == "user_limit_reached"
    seats = (await c.get(f"{USERS}/limit", headers=owner)).json()
    assert seats["paid_users"] is None and seats["can_confirm"] is False


async def test_within_paid_users_there_is_no_question(client_for, mailer):
    tenant_id, slug, _ = await _paid_company(paid=3)
    c = client_for(slug)
    _, owner = await login_as(tenant_id, "owner")
    role = await _role(c, owner)
    assert (await c.post(USERS, json=_invite(1, role), headers=owner)).status_code == 201
    assert (await c.post(USERS, json=_invite(2, role), headers=owner)).status_code == 201


async def test_the_owner_sees_the_cost_and_agrees(client_for, mailer, monkeypatch):
    monkeypatch.setattr(get_settings(), "alert_email", "staff@versync.example")
    tenant_id, slug, paid_until = await _paid_company(paid=1)
    c = client_for(slug)
    _, owner = await login_as(tenant_id, "owner")
    role = await _role(c, owner)

    ask = await c.post(USERS, json=_invite(1, role), headers=owner)
    assert ask.status_code == 409
    body = ask.json()
    assert body["code"] == "seat_needs_confirmation"
    assert body["extra_users"] == 1 and body["price_per_user_minor"] == PRICE
    assert body["new_monthly_minor"] == 2 * PRICE
    assert body["next_bill_on"] == (paid_until + timedelta(days=1)).isoformat()
    assert "₹399/month" in body["detail"] and "₹798" in body["detail"]

    ok = await c.post(USERS, json=_invite(1, role, **_yes()), headers=owner)
    assert ok.status_code == 201, ok.text
    seats = (await c.get(f"{USERS}/limit", headers=owner)).json()
    assert seats["paid_users"] == 2 and seats["billed_users"] == 2
    assert seats["next_bill_minor"] == 2 * PRICE and seats["can_confirm"] is True

    to = sorted(e.to for e in mailer.sent if "paid users" in e.subject)
    assert to == sorted(["staff@versync.example", seats_owner_email(mailer)])
    note = next(e for e in mailer.sent if e.to == "staff@versync.example")
    assert "now 2 paid users" in note.subject and "₹798/month" in note.body

    hist = (await _staff("get", f"/platform/tenants/{tenant_id}/seats")).json()["history"]
    assert hist[0]["action"] == "seats.added"
    assert (hist[0]["before"], hist[0]["after"], hist[0]["price_per_user_minor"]) == (1, 2, PRICE)
    assert hist[0]["by"]


def seats_owner_email(mailer):
    """The Owner's address: the one seat email that isn't staff's."""
    return next(
        e.to for e in mailer.sent if "paid users" in e.subject and e.to != "staff@versync.example"
    )


async def test_a_changed_price_must_be_agreed_again(client_for, mailer):
    tenant_id, slug, _ = await _paid_company(paid=1)
    c = client_for(slug)
    _, owner = await login_as(tenant_id, "owner")
    role = await _role(c, owner)
    stale = await c.post(USERS, json=_invite(1, role, **_yes(29_900)), headers=owner)
    assert stale.status_code == 409 and stale.json()["code"] == "seat_price_changed"
    assert stale.json()["price_per_user_minor"] == PRICE


async def test_only_the_owner_may_agree(client_for, mailer):
    tenant_id, slug, _ = await _paid_company(paid=2)  # owner + admin
    c = client_for(slug)
    await login_as(tenant_id, "owner")
    _, admin = await login_as(tenant_id, "admin")
    role = await _role(c, admin)
    r = await c.post(USERS, json=_invite(1, role, **_yes()), headers=admin)
    assert r.status_code == 409 and r.json()["code"] == "seat_needs_owner"
    assert (await c.get(f"{USERS}/limit", headers=admin)).json()["can_confirm"] is False


async def test_the_maximum_still_stops_everyone(client_for, mailer):
    tenant_id, slug, _ = await _paid_company(paid=1, limit=2)
    c = client_for(slug)
    _, owner = await login_as(tenant_id, "owner")
    role = await _role(c, owner)
    assert (await c.post(USERS, json=_invite(1, role, **_yes()), headers=owner)).status_code == 201
    r = await c.post(USERS, json=_invite(2, role, **_yes()), headers=owner)
    assert r.status_code == 409 and r.json()["code"] == "user_limit_reached"


async def test_no_price_means_ask_versync(client_for, mailer):
    tenant_id, slug, _ = await _paid_company(paid=1)
    await _set(tenant_id, price_per_user_minor=None)
    c = client_for(slug)
    _, owner = await login_as(tenant_id, "owner")
    r = await c.post(USERS, json=_invite(1, await _role(c, owner), **_yes()), headers=owner)
    assert r.status_code == 409 and r.json()["code"] == "seat_needs_versync"


async def test_trial_is_free_up_to_the_maximum_and_counts_who_is_there(client_for, mailer):
    tenant_id, slug = await make_workspace()
    ends = india_today() + timedelta(days=5)
    await _set(
        tenant_id, plan="trial", trial_ends_on=ends, price_per_user_minor=PRICE, paid_users=1,
        peak_paid_users=1, user_limit=4,
    )  # fmt: skip
    c = client_for(slug)
    _, owner = await login_as(tenant_id, "owner")
    rep, _ = await login_as(tenant_id, "sales_user")  # 2 users now, added without the API
    role = await _role(c, owner)
    assert (await c.post(USERS, json=_invite(1, role), headers=owner)).status_code == 201
    seats = (await c.get(f"{USERS}/limit", headers=owner)).json()
    assert seats["paid_users"] == 3 and seats["next_bill_minor"] == 3 * PRICE
    assert seats["next_bill_on"] == (ends + timedelta(days=1)).isoformat()

    assert (await c.post(f"{USERS}/{rep}/disable", headers=owner)).status_code == 200
    seats = (await c.get(f"{USERS}/limit", headers=owner)).json()
    assert seats["paid_users"] == 2 and seats["billed_users"] == 2


async def test_removing_lowers_paid_users_but_not_this_periods_bill(client_for, mailer):
    tenant_id, slug, _ = await _paid_company(paid=1)
    c = client_for(slug)
    _, owner = await login_as(tenant_id, "owner")
    role = await _role(c, owner)
    await c.post(USERS, json=_invite(1, role, **_yes()), headers=owner)  # paid 2
    rep, _ = await login_as(tenant_id, "sales_user")  # someone active to remove
    await _set(tenant_id, paid_users=3, peak_paid_users=3)

    # without asking, the bill stays
    assert (await c.post(f"{USERS}/{rep}/disable", headers=owner)).status_code == 200
    assert (await c.get(f"{USERS}/limit", headers=owner)).json()["paid_users"] == 3
    # enable again (paid 3 covers 3 people), then remove from the bill
    assert (await c.post(f"{USERS}/{rep}/enable", headers=owner)).status_code == 200
    r = await c.post(f"{USERS}/{rep}/disable", json={"remove_from_bill": True}, headers=owner)
    assert r.status_code == 200
    seats = (await c.get(f"{USERS}/limit", headers=owner)).json()
    assert seats["paid_users"] == 2 and seats["billed_users"] == 3  # this period's most
    assert seats["next_bill_minor"] == 3 * PRICE

    # recording a payment starts a new period: the next bill counts 2
    pay = await _staff(
        "post",
        f"/platform/tenants/{tenant_id}/payments",
        json={
            "paid_on": date.today().isoformat(),
            "amount_minor": 3 * PRICE,
            "method": "upi",
            "covers_until": (india_today() + timedelta(days=50)).isoformat(),
        },
    )
    assert pay.status_code == 201, pay.text
    seats = (await c.get(f"{USERS}/limit", headers=owner)).json()
    assert seats["billed_users"] == 2 and seats["next_bill_minor"] == 2 * PRICE


async def test_paid_users_never_go_below_the_people_in_use(client_for, mailer):
    tenant_id, slug, _ = await _paid_company(paid=3)
    c = client_for(slug)
    _, owner = await login_as(tenant_id, "owner")
    a, _ = await login_as(tenant_id, "sales_user")
    await login_as(tenant_id, "sales_user")
    r = await c.post(f"{USERS}/{a}/disable", json={"remove_from_bill": True}, headers=owner)
    assert r.status_code == 200
    assert (await c.get(f"{USERS}/limit", headers=owner)).json()["paid_users"] == 2


async def test_re_enabling_beyond_paid_users_needs_the_same_agreement(client_for, mailer):
    tenant_id, slug, _ = await _paid_company(paid=2)
    c = client_for(slug)
    _, owner = await login_as(tenant_id, "owner")
    rep, _ = await login_as(tenant_id, "sales_user")
    await c.post(f"{USERS}/{rep}/disable", headers=owner)
    await c.post(USERS, json=_invite(1, await _role(c, owner)), headers=owner)  # takes the place
    ask = await c.post(f"{USERS}/{rep}/enable", headers=owner)
    assert ask.status_code == 409 and ask.json()["code"] == "seat_needs_confirmation"
    ok = await c.post(f"{USERS}/{rep}/enable", json=_yes(), headers=owner)
    assert ok.status_code == 200
    assert (await c.get(f"{USERS}/limit", headers=owner)).json()["paid_users"] == 3


async def test_two_agreements_at_once_take_one_place_each(client_for, mailer):
    tenant_id, slug, _ = await _paid_company(paid=1, limit=2)
    c = client_for(slug)
    _, owner = await login_as(tenant_id, "owner")
    role = await _role(c, owner)
    results = await asyncio.gather(
        c.post(USERS, json=_invite(1, role, **_yes()), headers=owner),
        c.post(USERS, json=_invite(2, role, **_yes()), headers=owner),
    )
    assert sorted(r.status_code for r in results) == [201, 409]
    assert (await c.get(f"{USERS}/limit", headers=owner)).json()["paid_users"] == 2


async def test_staff_set_paid_users_and_the_maximum(client_for, mailer):
    tenant_id, slug = await make_workspace()
    bad = await _staff(
        "put", f"/platform/tenants/{tenant_id}/seats", json={"paid_users": 5, "user_limit": 3}
    )
    assert bad.status_code == 422
    ok = await _staff(
        "put", f"/platform/tenants/{tenant_id}/seats", json={"paid_users": 3, "user_limit": 6}
    )
    assert ok.status_code == 200, ok.text
    out = ok.json()
    assert (out["paid_users"], out["user_limit"], out["billed_users"]) == (3, 6, 3)
    assert out["history"][0]["action"] == "seats.staff_changed" and out["history"][0]["by"] is None
    low = await _staff("put", f"/platform/tenants/{tenant_id}/user-limit", json={"user_limit": 2})
    assert low.status_code == 422  # the maximum can't go under paid users
    listed = await _staff("get", "/platform/tenants")
    row = next(t for t in listed.json() if t["id"] == str(tenant_id))
    assert row["paid_users"] == 3


async def test_another_company_never_sees_these_seats(client_for, mailer):
    tenant_id, slug, _ = await _paid_company(paid=1)
    other_id, other_slug = await make_workspace()
    c = client_for(slug)
    _, owner = await login_as(tenant_id, "owner")
    await c.post(USERS, json=_invite(1, await _role(c, owner), **_yes()), headers=owner)
    hist = (await _staff("get", f"/platform/tenants/{other_id}/seats")).json()["history"]
    assert hist == []
    _, other_owner = await login_as(other_id, "owner")
    theirs = (await client_for(other_slug).get(f"{USERS}/limit", headers=other_owner)).json()
    assert theirs["paid_users"] is None


def test_rupees_are_shown_the_indian_way():
    assert show(39_900, "INR") == "₹399"
    assert show(159_600, "INR") == "₹1,596"
    assert show(123_456_750, "INR") == "₹12,34,567.50"
    assert show(39_900, "USD") == "USD 399.00"


def test_the_morning_email_shows_the_next_bill():
    from app.platform.billing import _line

    t = Tenant(
        name="Palm Realty", slug="palm", plan="paid", currency="INR",
        paid_until=india_today() + timedelta(days=2), price_per_user_minor=PRICE,
        paid_users=3, peak_paid_users=4,
    )  # fmt: skip
    assert _line(t).endswith("· next bill ₹1,596 (4 users)")
    t.paid_users = None
    assert "next bill" not in _line(t)
