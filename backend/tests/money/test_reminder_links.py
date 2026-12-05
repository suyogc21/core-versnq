"""CR-09: a payment reminder carries its own link. Before the reminder goes, Core makes (or reuses)
a link for the instalment being reminded about, on invoices paid by link with a gateway
connected; the email and the WhatsApp reminder then carry it. Gateway and WhatsApp are faked."""

import uuid
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select, update

from app.core.tenancy import tenant_session
from app.modules.crm.models import Activity
from app.modules.engage import whatsapp as WA
from app.modules.money import gateways, messages, nightly
from app.modules.money.models import BillingEntity, Installment, Invoice, PaymentLink
from tests.factories import login_as
from tests.money.test_money import (  # noqa: F401 (fixtures)
    _connect_razorpay,
    _customer,
    _draft,
    _issue,
    _today,
    fake,
    folders,
    ws,
)

FEE = [{"description": "Course fee", "quantity": 1, "unit_price_minor": 3_000_000}]


@pytest.fixture
def wa_sent(monkeypatch):
    """What the WhatsApp reminder would carry: the newest open link at the moment it is sent."""
    sent: list[str | None] = []

    async def fake_reminder(db, lead, *, number, amount_due, due_date, invoice_id):
        url = await db.scalar(
            select(PaymentLink.url)
            .where(PaymentLink.invoice_id == invoice_id, PaymentLink.status == "active")
            .order_by(PaymentLink.created_at.desc())
            .limit(1)
        )
        sent.append(url)

    monkeypatch.setattr(WA, "payment_reminder", fake_reminder)
    return sent


async def _invoice(c, h, tenant_id, parts=3):
    cust = await _customer(c, h)
    draft = await _draft(c, h, cust["id"], FEE)
    if parts > 1:
        day = await _today(tenant_id)
        r = await c.put(
            f"/api/v1/invoices/{draft['id']}/installments",
            json={"count": parts, "first_due_date": str(day + timedelta(days=30))},
            headers=h,
        )
        assert r.status_code == 200, r.text
    return await _issue(c, h, draft["id"])


async def _due_in(tenant_id, inv_id, days, position=0):
    day = await _today(tenant_id)
    async with tenant_session(tenant_id) as db:
        await db.execute(
            update(Installment)
            .where(Installment.invoice_id == uuid.UUID(inv_id), Installment.position == position)
            .values(due_date=day + timedelta(days=days))
        )


async def _remind(tenant_id):
    async with tenant_session(tenant_id) as db:
        return await nightly.remind(db)


async def _email_body(tenant_id, inv_id):
    async with tenant_session(tenant_id) as db:
        inv = await db.get(Invoice, uuid.UUID(inv_id))
        entity = await db.get(BillingEntity, inv.entity_id)
        return await messages._body(db, "reminder", inv, entity, None)


async def _links(c, h, inv_id):
    return (await c.get(f"/api/v1/invoices/{inv_id}", headers=h)).json()["links"]


async def test_reminder_makes_a_link_for_the_instalment_and_reuses_it(ws, fake, wa_sent):  # noqa: F811
    tenant_id, c = ws
    _, h = await login_as(tenant_id, "admin")
    await _connect_razorpay(c, h, fake)
    inv = await _invoice(c, h, tenant_id)
    first = inv["installments"][0]
    await _due_in(tenant_id, inv["id"], 3)  # 3 days before: the "due soon" reminder

    assert await _remind(tenant_id) == 1
    links = await _links(c, h, inv["id"])
    assert len(links) == 1 and links[0]["installment_id"] == first["id"]
    assert links[0]["amount_minor"] == first["amount_minor"] == 1_000_000
    assert links[0]["status"] == "active" and links[0]["expires_at"]
    assert wa_sent == [links[0]["url"]]  # WhatsApp carried it
    assert links[0]["url"] in await _email_body(tenant_id, inv["id"])  # and the email
    async with tenant_session(tenant_id) as db:
        summaries = (
            await db.scalars(
                select(Activity.summary).where(Activity.type_key == "payment_link_sent")
            )
        ).all()
    assert any(s.endswith("made for the reminder") for s in summaries), summaries
    async with tenant_session(tenant_id) as db:
        made = await db.get(PaymentLink, uuid.UUID(links[0]["id"]))
        assert made.created_by_user_id is None  # made by Core, not a person

    # Due today: the same open link is sent again, not a new one.
    await _due_in(tenant_id, inv["id"], 0)
    assert await _remind(tenant_id) == 1
    assert [x["id"] for x in await _links(c, h, inv["id"])] == [links[0]["id"]]
    assert wa_sent[-1] == links[0]["url"]

    # It expired unpaid: the overdue reminder makes a fresh one.
    async with tenant_session(tenant_id) as db:
        await db.execute(update(PaymentLink).values(status="expired"))
    await _due_in(tenant_id, inv["id"], -1)
    assert await _remind(tenant_id) == 1
    now = await _links(c, h, inv["id"])
    assert len(now) == 2 and now[-1]["status"] == "active" and now[-1]["id"] != links[0]["id"]
    assert wa_sent[-1] == now[-1]["url"]


async def test_one_instalment_gets_a_link_for_the_whole_balance(ws, fake, wa_sent):  # noqa: F811
    tenant_id, c = ws
    _, h = await login_as(tenant_id, "admin")
    await _connect_razorpay(c, h, fake)
    inv = await _invoice(c, h, tenant_id, parts=1)
    await _due_in(tenant_id, inv["id"], 2)
    assert await _remind(tenant_id) == 1
    links = await _links(c, h, inv["id"])
    assert len(links) == 1 and links[0]["installment_id"] is None
    assert links[0]["amount_minor"] == 3_000_000


async def test_no_link_when_switched_off_paid_directly_or_no_gateway(ws, fake, wa_sent):  # noqa: F811
    tenant_id, c = ws
    _, h = await login_as(tenant_id, "admin")
    # No gateway yet: the reminder still goes, without a link.
    inv = await _invoice(c, h, tenant_id, parts=1)
    await _due_in(tenant_id, inv["id"], 2)
    assert await _remind(tenant_id) == 1
    assert await _links(c, h, inv["id"]) == [] and wa_sent == [None]

    await _connect_razorpay(c, h, fake)
    # The company switched it off.
    s = (await c.get("/api/v1/money/settings", headers=h)).json()
    assert s["money_reminder_links"] is True  # on by default
    r = await c.put("/api/v1/money/settings", json=s | {"money_reminder_links": False}, headers=h)
    assert r.status_code == 200 and r.json()["money_reminder_links"] is False
    await _due_in(tenant_id, inv["id"], 0)
    assert await _remind(tenant_id) == 1
    assert await _links(c, h, inv["id"]) == []
    await c.put("/api/v1/money/settings", json=s, headers=h)

    # An invoice paid directly only never gets a link.
    cust = await _customer(c, h, phone="98111 22233", email_="asha@example.com")
    d = await _draft(c, h, cust["id"], FEE)
    r = await c.patch(
        f"/api/v1/invoices/{d['id']}",
        json={"version": d["version"], "pay_link": False, "pay_direct": True},
        headers=h,
    )
    assert r.status_code == 200, r.text
    direct = await _issue(c, h, d["id"])
    await _due_in(tenant_id, direct["id"], 2)
    await _remind(tenant_id)
    assert await _links(c, h, direct["id"]) == []


async def test_a_gateway_error_never_stops_the_reminders(ws, fake, wa_sent, monkeypatch):  # noqa: F811
    tenant_id, c = ws
    _, h = await login_as(tenant_id, "admin")
    await _connect_razorpay(c, h, fake)
    inv = await _invoice(c, h, tenant_id, parts=1)
    cust2 = await _customer(c, h, phone="98111 44455", email_="dev@example.com")
    inv2 = await _issue(c, h, (await _draft(c, h, cust2["id"], FEE))["id"])
    await _due_in(tenant_id, inv["id"], 2)
    await _due_in(tenant_id, inv2["id"], 2)

    def down(req: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": {"description": "Server down"}})

    monkeypatch.setattr(
        gateways, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(down))
    )
    assert await _remind(tenant_id) == 2  # both reminders still went
    assert wa_sent == [None, None]
    assert await _links(c, h, inv["id"]) == []
    async with tenant_session(tenant_id) as db:
        notes = (
            await db.scalars(
                select(Activity.summary).where(Activity.type_key == "payment_link_sent")
            )
        ).all()
    assert sum("Could not make a payment link" in n for n in notes) == 2
