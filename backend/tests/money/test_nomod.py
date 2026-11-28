"""CR-06 Nomod payment links (UAE): exact decimal amounts, only Nomod's currencies, Svix-style
signed webhooks, and a `charge.completed` (which does not name the link) settled by asking
Nomod about the open links. Nomod is faked: no network, no real money."""

import base64
import hashlib
import hmac
import json
import time
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select, update

from app.core.tenancy import tenant_session
from app.modules.money import gateways as G
from app.modules.money import links
from app.modules.money.models import GatewayEvent, PaymentLink
from tests.factories import login_as, make_workspace
from tests.money.test_money import _customer, _issue, folders, ws  # noqa: F401

SECRET = "whsec_" + base64.b64encode(b"nomod-test-signing-key-32-bytes!").decode()


class FakeNomod:
    def __init__(self):
        self.links: dict[str, dict] = {}
        self.charges: dict[str, list[dict]] = {}
        self.calls: list[str] = []

    def handler(self, req: httpx.Request) -> httpx.Response:
        assert req.url.host == "api.nomod.com"
        if req.headers.get("x-api-key") != "nomod-key-123":
            return httpx.Response(401, json={"error": {"message": "Invalid API key"}})
        path = req.url.path
        self.calls.append(f"{req.method} {path}")
        if path == "/v1/charges" and "link_id" not in req.url.params:
            return httpx.Response(200, json={"count": 0, "results": []})
        if path == "/v1/charges":
            return httpx.Response(
                200, json={"results": self.charges.get(req.url.params["link_id"], [])}
            )
        if path == "/v1/links" and req.method == "POST":
            n = f"0000000{len(self.links) + 1}-link"
            self.links[n] = json.loads(req.content)
            return httpx.Response(
                201, json={"id": n, "url": f"https://nomod.com/l/{n}", "status": "enabled"}
            )
        if path.endswith("/delete") and req.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(404, json={"error": {"message": "unknown"}})


@pytest.fixture
def nomod(monkeypatch):
    fake = FakeNomod()
    monkeypatch.setattr(
        G, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(fake.handler))
    )
    return fake


def sign(body: bytes, msg_id="msg_1", stamp=None, secret=SECRET) -> dict:
    stamp = str(int(time.time()) if stamp is None else stamp)
    key = base64.b64decode(secret.removeprefix("whsec_"))
    sig = base64.b64encode(
        hmac.new(key, f"{msg_id}.{stamp}.".encode() + body, hashlib.sha256).digest()
    )
    return {
        "svix-id": msg_id,
        "svix-timestamp": stamp,
        "svix-signature": f"v0,xxx v1,{sig.decode()}",
    }


def completed(total: str, currency="AED", event_id="evt-1", charge_id="ch-1") -> bytes:
    return json.dumps(
        {
            "type": "charge.completed",
            "eventId": event_id,
            "objectId": f"ch_{charge_id}",
            "data": {
                "id": charge_id,
                "status": "paid",
                "currency": currency,
                "total": total,
                "serviceFee": "0.000",
                "tip": "0.000",
            },
        }
    ).encode()


async def _aed_entity(c, h):
    r = await c.post(
        "/api/v1/money/entities",
        json={
            "name": "Acme Academy Dubai",
            "legal_name": "Acme Academy FZ-LLC",
            "country": "AE",
            "currency": "AED",
            "invoice_prefix": "DXB-",
        },
        headers=h,
    )
    assert r.status_code == 201, r.text
    return r.json()


async def _connect(c, h, entity_id, key="nomod-key-123"):
    return await c.post(
        "/api/v1/money/gateways",
        json={"entity_id": entity_id, "gateway": "nomod", "secret": key, "webhook_secret": SECRET},
        headers=h,
    )


async def _invoice(c, h, entity_id, price=299_900, phone="98765 43210"):
    cust = await _customer(c, h, phone=phone, email_=f"{phone[-3:]}@example.com")
    r = await c.post(
        "/api/v1/invoices", json={"customer_id": cust["id"], "entity_id": entity_id}, headers=h
    )
    assert r.status_code == 201, r.text
    draft = r.json()
    lines = [{"description": "UI/UX course", "quantity": 1, "unit_price_minor": price}]
    r = await c.patch(
        f"/api/v1/invoices/{draft['id']}",
        json={"version": draft["version"], "lines": lines},
        headers=h,
    )
    assert r.status_code == 200, r.text
    return await _issue(c, h, draft["id"])


def test_decimal_amounts_are_exact():
    assert G.to_decimal(299_900, "AED") == "2999.00"
    assert G.to_decimal(5, "USD") == "0.05"
    assert G.to_decimal(1_500, "KWD") == "1.500"
    assert G.to_minor("2999.00", "AED") == 299_900
    assert G.to_minor("78.860", "AED") == 7_886  # Nomod writes three places
    assert G.to_minor("1.234", "KWD") == 1_234
    with pytest.raises(G.GatewayError):
        G.to_minor("78.865", "AED")  # finer than fils: never rounded silently
    with pytest.raises(G.GatewayError):
        G.to_minor("abc", "AED")


def test_signature_checks():
    nm = G.Nomod(G.Keys("nomod", None, "k", SECRET))
    body = completed("10.00")
    assert nm.webhook(sign(body), body).check_open == ("AED", 1_000)
    with pytest.raises(G.GatewayError):
        nm.webhook(sign(body) | {"svix-signature": "v1,bm9wZQ=="}, body)
    with pytest.raises(G.GatewayError):
        nm.webhook(sign(body, stamp=int(time.time()) - 600), body)  # too old
    with pytest.raises(G.GatewayError):
        nm.webhook({k: v for k, v in sign(body).items() if k != "svix-id"}, body)
    with pytest.raises(G.GatewayError):
        nm.webhook(sign(body), body + b" ")  # body changed after signing
    other = "whsec_" + base64.b64encode(b"another-key").decode()
    with pytest.raises(G.GatewayError):
        nm.webhook(sign(body, secret=other), body)
    failed = json.dumps(
        {"type": "charge.failed", "eventId": "e2", "data": {"status": "failed"}}
    ).encode()
    hook = nm.webhook(sign(failed), failed)
    assert hook.check_open is None and hook.paid is None


async def test_connect_link_webhook_repeat_and_currency(ws, nomod):  # noqa: F811
    tenant_id, c = ws
    _, h = await login_as(tenant_id, "admin")
    entity = await _aed_entity(c, h)
    assert (await _connect(c, h, entity["id"], key="wrong-key-1")).status_code == 422
    r = await _connect(c, h, entity["id"])
    assert r.status_code == 201, r.text
    acct = r.json()
    assert acct["webhook_url"].endswith(f"/api/v1/webhooks/nomod/{acct['id']}")

    inv = await _invoice(c, h, entity["id"])
    assert inv["currency"] == "AED" and inv["total_minor"] == 299_900
    r = await c.post(f"/api/v1/invoices/{inv['id']}/links", json={}, headers=h)
    assert r.status_code == 201, r.text
    link = r.json()
    sent = nomod.links[link["url"].rsplit("/", 1)[1]]
    assert sent["currency"] == "AED" and sent["items"][0]["amount"] == "2999.00"
    assert sent["allow_tip"] is False and sent["allow_service_fee"] is False

    hook = f"/api/v1/webhooks/nomod/{acct['id']}"
    body = completed("2999.000")
    # Not paid on Nomod yet: nothing applied, kept for the nightly check.
    r = await c.post(hook, content=body, headers=sign(body))
    assert r.status_code == 200 and r.json()["result"] == "ignored", r.text
    gw_link = link["url"].rsplit("/", 1)[1]
    nomod.charges[gw_link] = [
        {
            "id": "ch-1",
            "status": "paid",
            "currency": "AED",
            "total": "2999.000",
            "service_fee": "0.000",
            "tip": "0.000",
        }
    ]
    body = completed("2999.000", event_id="evt-2")
    assert (await c.post(hook, content=body, headers=sign(body, "msg_2"))).json()[
        "result"
    ] == "applied"
    assert (await c.post(hook, content=body, headers=sign(body, "msg_2"))).json()[
        "result"
    ] == "duplicate"
    body3 = completed("2999.000", event_id="evt-3")  # same charge, new event: still once
    assert (await c.post(hook, content=body3, headers=sign(body3, "msg_3"))).json()[
        "result"
    ] == "ignored"
    out = (await c.get(f"/api/v1/invoices/{inv['id']}", headers=h)).json()
    assert out["status"] == "paid" and len(out["payments"]) == 1
    assert out["payments"][0]["method"] == "gateway" and out["links"][0]["status"] == "paid"
    bad = await c.post(hook, content=body, headers=sign(body) | {"svix-signature": "v1,AAAA"})
    assert bad.status_code == 403

    # Nomod takes no INR: Nomod on the INR entity refuses the link with a clear message.
    india = next(
        e
        for e in (await c.get("/api/v1/money/entities", headers=h)).json()
        if e["currency"] == "INR"
    )
    assert (await _connect(c, h, india["id"])).status_code == 201
    inr = await _invoice(c, h, india["id"], price=100_000, phone="98111 22233")
    r = await c.post(f"/api/v1/invoices/{inr['id']}/links", json={}, headers=h)
    assert r.status_code == 422 and "Nomod doesn't take INR" in r.json()["detail"], r.text


async def test_nightly_check_and_wrong_amount_flagged(ws, nomod):  # noqa: F811
    tenant_id, c = ws
    _, h = await login_as(tenant_id, "admin")
    entity = await _aed_entity(c, h)
    await _connect(c, h, entity["id"])
    inv = await _invoice(c, h, entity["id"])
    inv2 = await _invoice(c, h, entity["id"], price=100_000, phone="98111 22233")
    l1 = (await c.post(f"/api/v1/invoices/{inv['id']}/links", json={}, headers=h)).json()
    l2 = (await c.post(f"/api/v1/invoices/{inv2['id']}/links", json={}, headers=h)).json()
    nomod.charges[l1["url"].rsplit("/", 1)[1]] = [
        {
            "id": "ch-9",
            "status": "paid",
            "currency": "AED",
            "total": "2999.00",
            "service_fee": "0",
            "tip": "0",
        }
    ]
    nomod.charges[l2["url"].rsplit("/", 1)[1]] = [
        {
            "id": "ch-10",
            "status": "paid",
            "currency": "AED",
            "total": "5.00",
            "service_fee": "0",
            "tip": "0",
        }
    ]
    async with tenant_session(tenant_id) as db:
        await db.execute(
            update(PaymentLink).values(created_at=PaymentLink.created_at - timedelta(hours=1))
        )
    async with tenant_session(tenant_id) as db:
        assert await links.check_open_links(db) == 1
    out = (await c.get(f"/api/v1/invoices/{inv['id']}", headers=h)).json()
    assert out["status"] == "paid"
    out2 = (await c.get(f"/api/v1/invoices/{inv2['id']}", headers=h)).json()
    assert out2["paid_minor"] == 0 and out2["links"][0]["status"] == "flagged"  # never applied


async def test_another_company_cannot_use_these_links(ws, nomod, client_for):  # noqa: F811
    tenant_id, c = ws
    _, h = await login_as(tenant_id, "admin")
    entity = await _aed_entity(c, h)
    acct = (await _connect(c, h, entity["id"])).json()
    body = completed("10.00")
    other_id, other_slug = await make_workspace()
    other = client_for(other_slug)
    r = await other.post(f"/api/v1/webhooks/nomod/{acct['id']}", content=body, headers=sign(body))
    assert r.status_code == 404
    r = await c.post(f"/api/v1/webhooks/stripe/{acct['id']}", content=body, headers=sign(body))
    assert r.status_code == 404  # a Nomod account is not a Stripe address
    async with tenant_session(tenant_id) as db:
        assert (await db.scalars(select(GatewayEvent))).all() == []
