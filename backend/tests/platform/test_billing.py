"""Trials and payments in the staff console (Suyog, Dec 11): staff keep each company's plan,
trial end, paid-until date and price per user, and record what it paid. A morning email lists
trials and payments that need attention. Nothing is charged or switched off automatically.
Payments are tenant rows under row-level security: one company never sees another's."""

import uuid
from datetime import timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update

from app.core.config import get_settings
from app.core.mailer import Email
from app.core.tenancy import platform_session, tenant_session
from app.main import app
from app.platform import billing
from app.platform.models import Tenant, TenantPayment, india_today
from tests.factories import make_workspace, staff_headers


class Box:
    def __init__(self):
        self.sent: list[Email] = []

    async def send(self, email: Email) -> None:
        self.sent.append(email)


@pytest.fixture
async def staff():
    return await staff_headers()


@pytest.fixture
async def pc():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


def _company(**over):
    slug = f"co{uuid.uuid4().hex[:8]}"
    return {
        "name": "Palm Realty",
        "slug": slug,
        "industry_pack": "generic",
        "timezone": "Asia/Kolkata",
        "default_country": "IN",
        "owner_name": "Riya Owner",
        "owner_email": f"owner-{slug}@palm.example",
    } | over


async def _set_dates(tenant_id, **values):
    async with platform_session() as s:
        await s.execute(update(Tenant).where(Tenant.id == tenant_id).values(**values))


async def test_a_new_company_starts_a_trial_of_the_chosen_length(pc, staff, mailer):
    r = await pc.post("/platform/tenants", json=_company(trial_days=7), headers=staff)
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["plan"] == "trial" and t["billing_state"] == "trial" and t["days_left"] == 7
    assert t["trial_ends_on"] == (india_today() + timedelta(days=7)).isoformat()

    default = (await pc.post("/platform/tenants", json=_company(), headers=staff)).json()
    assert default["days_left"] == 14
    open_ended = (
        await pc.post("/platform/tenants", json=_company(trial_days=0), headers=staff)
    ).json()
    assert open_ended["trial_ends_on"] is None and open_ended["billing_state"] == "trial"


async def test_staff_set_plan_dates_and_price_and_it_is_audited(pc, staff):
    tenant_id, _ = await make_workspace()
    ended = (india_today() - timedelta(days=1)).isoformat()
    r = await pc.put(
        f"/platform/tenants/{tenant_id}/billing",
        json={"plan": "trial", "trial_ends_on": ended, "price_per_user_minor": 39900},
        headers=staff,
    )
    assert r.status_code == 200, r.text
    assert r.json()["billing_state"] == "trial_ended" and r.json()["price_per_user_minor"] == 39900
    audit = await pc.get("/platform/audit", params={"target_id": str(tenant_id)}, headers=staff)
    assert "tenant.billing_changed" in [a["action"] for a in audit.json()]


async def test_a_payment_makes_the_company_paid_until_its_date(pc, staff):
    tenant_id, _ = await make_workspace()
    until = india_today() + timedelta(days=30)
    r = await pc.post(
        f"/platform/tenants/{tenant_id}/payments",
        json={
            "paid_on": india_today().isoformat(),
            "amount_minor": 199500,  # 5 users x 399
            "method": "upi",
            "covers_until": until.isoformat(),
            "note": "5 users, December",
        },
        headers=staff,
    )
    assert r.status_code == 201, r.text
    assert r.json()["currency"] == "INR"
    t = (await pc.get(f"/platform/tenants/{tenant_id}", headers=staff)).json()
    assert t["plan"] == "paid" and t["paid_until"] == until.isoformat()
    assert t["billing_state"] == "paid" and t["days_left"] == 30

    older = await pc.post(  # recorded late: doesn't move the date back
        f"/platform/tenants/{tenant_id}/payments",
        json={
            "paid_on": (india_today() - timedelta(days=40)).isoformat(),
            "amount_minor": 199500,
            "method": "bank",
            "covers_until": (india_today() - timedelta(days=10)).isoformat(),
        },
        headers=staff,
    )
    assert older.status_code == 201
    t = (await pc.get(f"/platform/tenants/{tenant_id}", headers=staff)).json()
    assert t["paid_until"] == until.isoformat()
    listed = (await pc.get(f"/platform/tenants/{tenant_id}/payments", headers=staff)).json()
    assert [p["method"] for p in listed] == ["upi", "bank"]  # newest first
    audit = await pc.get("/platform/audit", params={"target_id": str(tenant_id)}, headers=staff)
    assert [a["action"] for a in audit.json()].count("tenant.payment_recorded") == 2


async def test_a_paid_company_past_its_date_is_overdue(pc, staff):
    tenant_id, _ = await make_workspace()
    await _set_dates(tenant_id, plan="paid", paid_until=india_today() - timedelta(days=2))
    t = (await pc.get(f"/platform/tenants/{tenant_id}", headers=staff)).json()
    assert t["billing_state"] == "overdue" and t["days_left"] == -2


async def test_payments_stay_with_their_company(pc, staff):
    a, _ = await make_workspace()
    b, _ = await make_workspace()
    body = {
        "paid_on": india_today().isoformat(),
        "amount_minor": 39900,
        "method": "cash",
        "covers_until": (india_today() + timedelta(days=30)).isoformat(),
    }
    assert (
        await pc.post(f"/platform/tenants/{a}/payments", json=body, headers=staff)
    ).status_code == 201
    assert (await pc.get(f"/platform/tenants/{b}/payments", headers=staff)).json() == []
    async with tenant_session(b) as s:  # row-level security, not only the endpoint
        assert (await s.scalars(select(TenantPayment))).all() == []


async def test_only_staff_see_or_change_billing(pc):
    tenant_id, _ = await make_workspace()
    for method, path, body in (
        ("GET", f"/platform/tenants/{tenant_id}/payments", None),
        ("PUT", f"/platform/tenants/{tenant_id}/billing", {"plan": "paid"}),
    ):
        assert (await pc.request(method, path, json=body)).status_code == 401


async def test_morning_email_lists_what_needs_attention(monkeypatch):
    soon, _ = await make_workspace()
    later, _ = await make_workspace()
    overdue, _ = await make_workspace()
    paused, _ = await make_workspace()
    today = india_today()
    await _set_dates(soon, trial_ends_on=today + timedelta(days=2))
    await _set_dates(later, trial_ends_on=today + timedelta(days=10))
    await _set_dates(overdue, plan="paid", paid_until=today - timedelta(days=1))
    await _set_dates(paused, status="suspended", trial_ends_on=today)
    async with platform_session() as s:
        slugs = {t.id: t.slug for t in await s.scalars(select(Tenant))}

    box = Box()
    monkeypatch.setattr(billing, "get_mailer", lambda: box)
    monkeypatch.setattr(get_settings(), "alert_email", "staff@versync.example")
    assert await billing.send_digest() >= 2
    body = box.sent[0].body
    assert box.sent[0].to == "staff@versync.example"
    assert f"({slugs[soon]}): trial ends in 2 day(s)" in body
    assert f"({slugs[overdue]}): paid period ran out" in body
    assert slugs[later] not in body and slugs[paused] not in body
