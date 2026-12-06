"""CR-07 refunds and payment-link expiry. A refund is money sent back against one payment: never
more than paid, never due again, net on the dashboard, at the payment's own locked rate, and
cancelled (not deleted) when entered by mistake. Refunds made on Razorpay's or Stripe's own
dashboard arrive by signed webhook. Old links expire and the rep hears. Gateways are faked."""

import hashlib
import hmac
import json
import time
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select, update

from app.core.tenancy import platform_session, tenant_session
from app.modules.crm.models import Activity, Notification
from app.modules.money import fx, links
from app.modules.money.models import MoneyMessage, PaymentLink
from tests.factories import login_as, make_workspace
from tests.money.test_money import (  # noqa: F401 (fixtures)
    _connect_razorpay,
    _customer,
    _draft,
    _issue,
    _mailbox,
    _pay,
    _today,
    fake,
    folders,
    rzp_paid,
    rzp_sign,
    ws,
)

FEE = [{"description": "Fee", "quantity": 1, "unit_price_minor": 1_000_000}]


async def _paid_invoice(c, h, tenant_id, amount=1_000_000, phone="98765 43210"):
    cust = await _customer(c, h, phone=phone, email_=f"{phone[-3:]}@example.com")
    inv = await _issue(c, h, (await _draft(c, h, cust["id"], FEE))["id"])
    r = await _pay(c, h, inv["id"], amount, paid_on=str(await _today(tenant_id)))
    assert r.status_code == 201, r.text
    return r.json()


def _refund(c, h, payment_id, amount, reason="Course changed", method="bank"):
    return c.post(
        f"/api/v1/payments/{payment_id}/refunds",
        json={"amount_minor": amount, "method": method, "reason": reason},
        headers=h,
    )


async def test_partial_then_full_refund_never_more_and_never_due_again(ws, folders):  # noqa: F811
    tenant_id, c = ws
    _, h = await login_as(tenant_id, "finance")
    _, admin = await login_as(tenant_id, "admin")
    await _mailbox(c, admin)
    inv = await _paid_invoice(c, admin, tenant_id)
    assert inv["status"] == "paid"
    pay = inv["payments"][0]

    r = await _refund(c, h, pay["id"], 250_000)
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["status"] == "paid" and out["paid_minor"] == 1_000_000  # nothing due again
    assert out["refunded_minor"] == 250_000
    assert out["payments"][0]["refunded_minor"] == 250_000
    assert [x["amount_minor"] for x in out["payments"][0]["refunds"]] == [250_000]
    assert (await _refund(c, h, pay["id"], 750_001)).status_code == 422  # more than is left
    assert (await _refund(c, h, pay["id"], 100, reason=" ")).status_code == 422
    r = await _refund(c, h, pay["id"], 750_000)
    assert r.status_code == 201 and r.json()["refunded_minor"] == 1_000_000
    assert (await _refund(c, h, pay["id"], 1)).status_code == 422  # nothing left

    # The customer got a refund note; the lead's timeline says so.
    async with tenant_session(tenant_id) as db:
        kinds = (await db.scalars(select(MoneyMessage.kind))).all()
    assert kinds.count("refund") == 2
    async with tenant_session(tenant_id) as db:
        summaries = (
            await db.scalars(
                select(Activity.summary).where(Activity.type_key == "payment_refunded")
            )
        ).all()
    assert any(x.startswith("Refund of INR 2,500.00") for x in summaries), summaries
    assert any("(in full)" in x for x in summaries)

    # A refunded payment cannot be reversed until its refunds are cancelled.
    rev = await c.post(f"/api/v1/payments/{pay['id']}/reverse", json={"reason": "x"}, headers=h)
    assert rev.status_code == 409
    for x in r.json()["payments"][0]["refunds"]:
        cr = await c.post(f"/api/v1/refunds/{x['id']}/cancel", json={"reason": "typo"}, headers=h)
        assert cr.status_code == 200, cr.text
    again = await c.post(f"/api/v1/refunds/{x['id']}/cancel", json={"reason": "y"}, headers=h)
    assert again.status_code == 409
    out = (await c.get(f"/api/v1/invoices/{inv['id']}", headers=h)).json()
    assert out["refunded_minor"] == 0 and out["payments"][0]["refunded_minor"] == 0
    assert {x["status"] for x in out["payments"][0]["refunds"]} == {"cancelled"}  # kept
    rev = await c.post(f"/api/v1/payments/{pay['id']}/reverse", json={"reason": "x"}, headers=h)
    assert rev.status_code == 200
    assert (await _refund(c, h, pay["id"], 100)).status_code == 409  # reversed: no refund


async def test_who_can_refund_and_another_company(ws, client_for):  # noqa: F811
    tenant_id, c = ws
    rep_id, rep = await login_as(tenant_id, "sales_user")
    _, mgr = await login_as(tenant_id, "sales_manager")
    _, fin = await login_as(tenant_id, "finance")
    inv = await _paid_invoice(c, rep, tenant_id)  # the rep's own customer
    pay = inv["payments"][0]
    assert (await _refund(c, rep, pay["id"], 100)).status_code == 403
    assert (await _refund(c, mgr, pay["id"], 100)).status_code == 404  # not their team
    assert (await _refund(c, fin, pay["id"], 100)).status_code == 201
    assert [r["amount_minor"] for r in (await c.get("/api/v1/refunds", headers=rep)).json()] == [
        100
    ]  # reps see refunds on their own customers
    other_id, other_slug = await make_workspace()
    from app.core.modules import set_module

    async with tenant_session(other_id) as db:
        await set_module(db, other_id, "money", True)
    _, other_fin = await login_as(other_id, "finance")
    other = client_for(other_slug)
    assert (await _refund(other, other_fin, pay["id"], 100)).status_code == 404
    assert (await other.get("/api/v1/refunds", headers=other_fin)).json() == []


async def test_dashboard_is_net_and_the_base_currency_uses_the_payments_rate(ws):  # noqa: F811
    tenant_id, c = ws
    _, h = await login_as(tenant_id, "admin")
    today = await _today(tenant_id)
    async with platform_session() as db:
        await fx.store(db, {today: {"INR": Decimal("90")}})
    await c.patch("/api/v1/settings", json={"base_currency": "USD"}, headers=h)
    inv = await _paid_invoice(c, h, tenant_id)
    pay = inv["payments"][0]
    assert pay["base_minor"] == 11_111  # 10,000 INR at 1/90
    r = await _refund(c, h, pay["id"], 1_000_000, method="upi")  # in full
    assert r.json()["payments"][0]["refunded_base_minor"] == 11_111  # exactly back
    inv2 = await _paid_invoice(c, h, tenant_id, phone="98111 22233")
    r = await _refund(c, h, inv2["payments"][0]["id"], 300_000)
    assert r.json()["payments"][0]["refunded_base_minor"] == 3_333
    q = {"period": "custom", "from": str(today - timedelta(days=1)), "to": str(today)}
    money = (await c.get("/api/v1/dashboards/money", params=q, headers=h)).json()["current"]
    assert money["collected"] == [{"currency": "INR", "minor": 700_000}]
    assert money["refunded"] == [{"currency": "INR", "minor": 1_300_000}]
    assert money["in_base"]["collected_minor"] == 11_111 * 2 - 11_111 - 3_333


async def test_refunds_made_on_razorpay_and_stripe_dashboards(ws, fake):  # noqa: F811
    tenant_id, c = ws
    _, h = await login_as(tenant_id, "admin")
    acct = await _connect_razorpay(c, h, fake)
    cust = await _customer(c, h)
    inv = await _issue(c, h, (await _draft(c, h, cust["id"], FEE))["id"])
    await c.post(f"/api/v1/invoices/{inv['id']}/links", json={}, headers=h)
    hook = f"/api/v1/webhooks/razorpay/{acct['id']}"
    body = rzp_paid("plink_1", 1_000_000, pay_id="pay_7")
    sig = {"X-Razorpay-Signature": rzp_sign("whsec-abcdefgh", body), "X-Razorpay-Event-Id": "e1"}
    assert (await c.post(hook, content=body, headers=sig)).json()["result"] == "applied"

    def refund(rid, amount, evt, pay_id="pay_7"):
        b = json.dumps(
            {
                "event": "refund.processed",
                "payload": {
                    "refund": {
                        "entity": {
                            "id": rid,
                            "payment_id": pay_id,
                            "amount": amount,
                            "currency": "INR",
                            "status": "processed",
                        }
                    },
                    "payment": {"entity": {"id": pay_id}},
                },
            }
        ).encode()
        return b, {
            "X-Razorpay-Signature": rzp_sign("whsec-abcdefgh", b),
            "X-Razorpay-Event-Id": evt,
        }

    b, s = refund("rfnd_1", 200_000, "e2")
    assert (await c.post(hook, content=b, headers=s)).json()["result"] == "applied"
    b, s = refund("rfnd_1", 200_000, "e3")  # same body, new unsigned event id: a repeat
    assert (await c.post(hook, content=b, headers=s)).json()["result"] == "duplicate"
    b, s = refund("rfnd_2", 900_000, "e4")  # more than is left: kept for Finance
    assert (await c.post(hook, content=b, headers=s)).json()["result"] == "flagged"
    b, s = refund("rfnd_3", 5, "e5", pay_id="pay_unknown")
    assert (await c.post(hook, content=b, headers=s)).json()["result"] == "ignored"
    b, s = refund("rfnd_4", 5, "e6")
    bad = await c.post(hook, content=b, headers=s | {"X-Razorpay-Signature": "nope"})
    assert bad.status_code == 403
    out = (await c.get(f"/api/v1/invoices/{inv['id']}", headers=h)).json()
    assert out["refunded_minor"] == 200_000
    assert out["payments"][0]["refunds"][0]["method"] == "gateway"
    async with tenant_session(tenant_id) as db:
        assert await db.scalar(select(Notification.id).where(Notification.kind == "refund_flagged"))


async def test_a_refund_made_on_stripes_dashboard(ws, fake):  # noqa: F811
    """Stripe: refund.updated with status succeeded, matched by the payment intent."""
    tenant_id, c = ws
    _, h = await login_as(tenant_id, "admin")
    cust = await _customer(c, h)
    entity = (await c.get("/api/v1/money/entities", headers=h)).json()[0]
    s_acct = (
        await c.post(
            "/api/v1/money/gateways",
            json={
                "entity_id": entity["id"],
                "gateway": "stripe",
                "secret": "sk_test_12345678",
                "webhook_secret": "whsec_stripe1",
            },
            headers=h,
        )
    ).json()

    def stripe(evt, obj):
        b = json.dumps({"id": evt, "type": obj.pop("_type"), "data": {"object": obj}}).encode()
        t = int(time.time())
        v1 = hmac.new(b"whsec_stripe1", f"{t}.".encode() + b, hashlib.sha256).hexdigest()
        return b, {"Stripe-Signature": f"t={t},v1={v1}"}

    inv2 = await _issue(c, h, (await _draft(c, h, cust["id"], FEE))["id"])
    await c.post(f"/api/v1/invoices/{inv2['id']}/links", json={}, headers=h)
    link_id = "plink_1"
    sh = f"/api/v1/webhooks/stripe/{s_acct['id']}"
    b, s = stripe(
        "evt_1",
        {
            "_type": "checkout.session.completed",
            "id": "cs_1",
            "payment_link": link_id,
            "payment_status": "paid",
            "amount_total": 1_000_000,
            "currency": "inr",
            "payment_intent": "pi_1",
        },
    )
    assert (await c.post(sh, content=b, headers=s)).json()["result"] == "applied"
    b, s = stripe(
        "evt_2",
        {
            "_type": "refund.created",
            "id": "re_1",
            "payment_intent": "pi_1",
            "amount": 400_000,
            "currency": "inr",
            "status": "pending",
        },
    )
    assert (await c.post(sh, content=b, headers=s)).json()["result"] == "ignored"  # not yet
    b, s = stripe(
        "evt_3",
        {
            "_type": "refund.updated",
            "id": "re_1",
            "payment_intent": "pi_1",
            "amount": 400_000,
            "currency": "inr",
            "status": "succeeded",
        },
    )
    assert (await c.post(sh, content=b, headers=s)).json()["result"] == "applied"
    out2 = (await c.get(f"/api/v1/invoices/{inv2['id']}", headers=h)).json()
    assert out2["refunded_minor"] == 400_000


async def test_links_expire_the_rep_hears_and_a_paid_one_is_applied(ws, fake):  # noqa: F811
    tenant_id, c = ws
    rep_id, rep = await login_as(tenant_id, "sales_user")
    _, h = await login_as(tenant_id, "admin")
    await _connect_razorpay(c, h, fake)
    cust = await _customer(c, rep)
    inv = await _issue(c, rep, (await _draft(c, rep, cust["id"], FEE))["id"])
    link = (await c.post(f"/api/v1/invoices/{inv['id']}/links", json={}, headers=rep)).json()
    assert link["expires_at"]  # 7 days by default
    cust2 = await _customer(c, rep, phone="98111 22233", email_="asha@example.com")
    inv2 = await _issue(c, rep, (await _draft(c, rep, cust2["id"], FEE))["id"])
    await c.post(f"/api/v1/invoices/{inv2['id']}/links", json={}, headers=rep)
    fake.links["plink_2"] |= {  # paid, but its webhook was missed
        "status": "paid",
        "payments": [{"payment_id": "pay_9", "amount": 1_000_000, "status": "captured"}],
    }
    async with tenant_session(tenant_id) as db:
        await db.execute(
            update(PaymentLink).values(expires_at=PaymentLink.created_at - timedelta(minutes=1))
        )
    async with tenant_session(tenant_id) as db:
        assert await links.expire_links(db) == 1
    async with tenant_session(tenant_id) as db:
        assert await links.expire_links(db) == 0  # once only
    out = (await c.get(f"/api/v1/invoices/{inv['id']}", headers=rep)).json()
    assert out["links"][0]["status"] == "expired" and out["status"] == "issued"
    assert "POST /v1/payment_links/plink_1/cancel" in fake.calls  # closed on the gateway too
    assert (await c.get(f"/api/v1/invoices/{inv2['id']}", headers=rep)).json()["status"] == "paid"
    async with tenant_session(tenant_id) as db:
        notes = (
            await db.scalars(
                select(Notification).where(Notification.kind == "payment_link_expired")
            )
        ).all()
    assert [n.user_id for n in notes] == [rep_id] and "expired unpaid" in notes[0].title
    # A new link can be sent at once.
    again = await c.post(f"/api/v1/invoices/{inv['id']}/links", json={}, headers=rep)
    assert again.status_code == 201 and again.json()["id"] != link["id"]

    # "Never": no expiry on new links.
    s = (await c.get("/api/v1/money/settings", headers=h)).json()
    assert s["money_link_expiry_days"] == 7
    r = await c.put("/api/v1/money/settings", json=s | {"money_link_expiry_days": None}, headers=h)
    assert r.status_code == 200, r.text
    cust3 = await _customer(c, rep, phone="98111 44455", email_="dev@example.com")
    inv3 = await _issue(c, rep, (await _draft(c, rep, cust3["id"], FEE))["id"])
    l3 = (await c.post(f"/api/v1/invoices/{inv3['id']}/links", json={}, headers=rep)).json()
    assert l3["expires_at"] is None
