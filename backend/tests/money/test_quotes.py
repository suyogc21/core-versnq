"""CR-03 quotations: a quote from a deal, priced like an invoice, its own number series, sent
(and emailed with its PDF), answered by the rep, and an accepted quote becomes a draft
invoice. Only drafts change; expired nightly; reps see their own leads' quotes only."""

import asyncio
import email
from datetime import timedelta

import pytest
from sqlalchemy import update

from app.core.modules import set_module
from app.core.tenancy import tenant_session
from app.modules.money import quotes as Q
from app.modules.money import service as S
from app.modules.money.models import Quote
from tests.crm.helpers import new_lead, setup_ids
from tests.factories import login_as, make_workspace
from tests.money.test_money import _mailbox, _rates, folders  # noqa: F401 (fixture)


@pytest.fixture
async def ws(client_for):
    tenant_id, slug = await make_workspace()
    async with tenant_session(tenant_id) as db:
        await set_module(db, tenant_id, "money", True)
    return tenant_id, client_for(slug)


async def _deal(c, h, phone="98765 43210", email_="rahul@example.com"):
    _, sources = await setup_ids(c, h)
    extra = {"identities": [{"type": "phone", "value": phone}, {"type": "email", "value": email_}]}
    lead = (await new_lead(c, h, sources["Website"], phone=phone, **extra)).json()
    deal = (await c.post("/api/v1/deals", json={"lead_id": lead["id"], "name": "Data Science"},
                         headers=h)).json()  # fmt: skip
    lines = [{"name": "Data Science", "quantity": 2, "unit_price_minor": 5_000_000,
              "discount_minor": 1_000_000}]  # fmt: skip
    r = await c.put(f"/api/v1/deals/{deal['id']}/products",
                    json={"version": deal["version"], "lines": lines}, headers=h)  # fmt: skip
    assert r.status_code == 200, r.text
    return lead, deal


async def _new(c, h, deal_id):
    r = await c.post(f"/api/v1/deals/{deal_id}/quotes", headers=h)
    assert r.status_code == 201, r.text
    return r.json()


async def test_a_quote_from_a_deal_sent_accepted_and_invoiced(ws, folders):  # noqa: F811
    tenant_id, c = ws
    rep_id, rep = await login_as(tenant_id, "sales_user")
    _, admin = await login_as(tenant_id, "admin")
    lead, deal = await _deal(c, rep)
    q = await _new(c, rep, deal["id"])
    assert q["status"] == "draft" and q["number"] is None and q["currency"] == "INR"
    assert [ln["total_minor"] for ln in q["lines"]] == [
        q["lines"][0]["net_minor"] + q["lines"][0]["tax_minor"]
    ]
    assert q["lines"][0]["net_minor"] == 9_000_000  # 2 × 50,000 − 10,000, exact

    # A draft changes: lines with tax, notes; the totals are worked out again.
    gst = (await _rates(c, admin))["GST 18%"]
    body = {"version": q["version"], "notes": "Includes placement support",
            "lines": [{"description": "Data Science", "quantity": 1, "unit_price_minor": 1_000_000,
                       "tax_rate_id": gst}]}  # fmt: skip
    r = await c.patch(f"/api/v1/quotes/{q['id']}", json=body, headers=rep)
    assert r.status_code == 200, r.text
    q = r.json()
    assert (q["subtotal_minor"], q["tax_minor"], q["total_minor"]) == (
        1_000_000,
        180_000,
        1_180_000,
    )
    stale = await c.patch(f"/api/v1/quotes/{q['id']}", json={**body, "version": 1}, headers=rep)
    assert stale.status_code == 409

    # Sent: a number from its own series; the PDF; emailing needs the mailbox.
    r = await c.post(f"/api/v1/quotes/{q['id']}/send", json={"email": True}, headers=rep)
    assert r.status_code == 422 and "mailbox" in r.json()["detail"]
    await _mailbox(c, admin)
    r = await c.post(f"/api/v1/quotes/{q['id']}/send", json={"email": True}, headers=rep)
    assert r.status_code == 200, r.text
    q = r.json()
    assert q["status"] == "sent" and q["number"].startswith("QT-")
    pdf = await c.get(f"/api/v1/quotes/{q['id']}/pdf", headers=rep)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    mail = email.message_from_bytes(sorted((folders / "outbox").glob("*.eml"))[-1].read_bytes())
    assert mail["To"] == "rahul@example.com" and q["number"] in mail["Subject"]
    assert any(p.get_filename() for p in mail.walk())  # the PDF is attached
    # A sent quote no longer changes.
    body["version"] = q["version"]
    assert (await c.patch(f"/api/v1/quotes/{q['id']}", json=body, headers=rep)).status_code == 409
    assert (await c.post(f"/api/v1/quotes/{q['id']}/invoice", headers=rep)).status_code == 409

    # Accepted, then a draft invoice with the same lines; the lead became a customer.
    r = await c.post(f"/api/v1/quotes/{q['id']}/answer", json={"accepted": True,
                     "note": "Paying in 2 EMIs"}, headers=rep)  # fmt: skip
    assert r.json()["status"] == "accepted"
    r = await c.post(f"/api/v1/quotes/{q['id']}/invoice", headers=rep)
    assert r.status_code == 200, r.text
    q = r.json()
    assert q["status"] == "invoiced" and q["invoice_id"]
    inv = (await c.get(f"/api/v1/invoices/{q['invoice_id']}", headers=rep)).json()
    assert inv["status"] == "draft" and inv["total_minor"] == 1_180_000
    assert [ln["description"] for ln in inv["lines"]] == ["Data Science"]
    assert (await c.get(f"/api/v1/leads/{lead['id']}/customer", headers=rep)).json()

    # A copy is a new draft with the same lines.
    r = await c.post(f"/api/v1/quotes/{q['id']}/copy", headers=rep)
    assert r.status_code == 201 and r.json()["status"] == "draft"
    assert r.json()["total_minor"] == 1_180_000


async def test_numbers_never_repeat_and_old_quotes_expire(ws):
    tenant_id, c = ws
    _, h = await login_as(tenant_id, "admin")
    _, deal = await _deal(c, h)
    ids = [(await _new(c, h, deal["id"]))["id"] for _ in range(4)]
    sent = await asyncio.gather(
        *(c.post(f"/api/v1/quotes/{i}/send", json={}, headers=h) for i in ids)
    )
    numbers = [r.json()["number"] for r in sent]
    assert len(set(numbers)) == 4
    async with tenant_session(tenant_id) as db:
        today = await S.company_today(db)
        await db.execute(update(Quote).values(valid_until=today - timedelta(days=1)))
        assert await Q.expire_tenant(db) == 4
    r = await c.post(f"/api/v1/quotes/{ids[0]}/answer", json={"accepted": False}, headers=h)
    assert r.json()["status"] == "declined"  # a late answer is still recorded


async def test_who_sees_and_makes_quotes(ws, client_for):
    tenant_id, c = ws
    _, rep = await login_as(tenant_id, "sales_user")
    _, other_rep = await login_as(tenant_id, "sales_user")
    _, fin = await login_as(tenant_id, "finance")
    _, deal = await _deal(c, rep)
    q = await _new(c, rep, deal["id"])
    assert (await c.get(f"/api/v1/quotes/{q['id']}", headers=other_rep)).status_code == 404
    assert (await c.get("/api/v1/quotes", headers=other_rep)).json() == []
    assert (await c.get(f"/api/v1/quotes/{q['id']}", headers=fin)).status_code == 200
    r = await c.post(f"/api/v1/quotes/{q['id']}/send", json={}, headers=fin)
    assert r.status_code == 403  # finance reads quotes, the sales team makes them
    other_id, other_slug = await make_workspace()
    async with tenant_session(other_id) as db:
        await set_module(db, other_id, "money", True)
    _, other_admin = await login_as(other_id, "admin")
    other = client_for(other_slug)
    assert (await other.get(f"/api/v1/quotes/{q['id']}", headers=other_admin)).status_code == 404
