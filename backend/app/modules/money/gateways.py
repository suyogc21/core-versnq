"""Payment gateways behind one interface (Decision log #34). Nothing else in Core talks to a
gateway, so another provider (e.g. an orchestrator such as Hyperswitch) is one more class here.

The customer always pays on the gateway's own hosted page; Core only creates the link, checks
signed webhooks and, nightly, asks about links still open (in case a webhook was missed).

- Razorpay: Payment Links API; webhook `payment_link.paid`, signed with HMAC-SHA256 of the body
  (`X-Razorpay-Signature`), event id in `X-Razorpay-Event-Id`.
- Stripe: a Price plus a Payment Link limited to one completed payment; webhook
  `checkout.session.completed`, signed `Stripe-Signature: t=…,v1=…` over "t.body", 5-minute window.
- Nomod (CR-06, UAE): Links API with decimal-string amounts; AED, USD, EUR, GBP, SAR only.
  Webhooks are signed the Svix way (`svix-id`, `svix-timestamp`, `svix-signature: v1,<base64>`
  over "id.timestamp.body", key = base64 after `whsec_`, 5-minute window). A `charge.completed`
  webhook does not name the link, so Core asks Nomod for the charges of its open links
  (`GET /charges?link_id=`). Built from Nomod's docs; not yet tried live.
- Refunds made on the gateway's own dashboard (CR-07): Razorpay `refund.processed`
  (payload.refund.entity), Stripe `refund.created` / `refund.updated` with status succeeded
  (matched by payment_intent). Nomod's refund payload is not documented, so it is not read.
"""

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

import httpx

from app.core.errors import Invalid
from app.core.money import EXPONENT

TIMEOUT = httpx.Timeout(15.0)
STRIPE_TOLERANCE_S = 300
NOMOD_CURRENCIES = ("AED", "USD", "EUR", "GBP", "SAR")


@dataclass(frozen=True)
class Keys:
    gateway: str
    key_id: str | None
    secret: str
    webhook_secret: str


@dataclass(frozen=True)
class NewLink:
    link_id: str
    url: str


@dataclass(frozen=True)
class Paid:
    """A payment the gateway says was completed for one of our links."""

    event_id: str
    link_id: str
    payment_id: str
    amount_minor: int
    currency: str


@dataclass(frozen=True)
class Refunded:
    """A refund the gateway says it made, of one of its payments (CR-07)."""

    refund_id: str
    payment_id: str
    amount_minor: int
    currency: str


@dataclass(frozen=True)
class Webhook:
    event_id: str
    event_type: str
    payload: dict
    paid: Paid | None  # None: an event we do not act on
    refund: "Refunded | None" = None  # CR-07: a refund made on the gateway's dashboard
    # The gateway says something was paid but not which link (Nomod): ask about open links
    # in this currency and amount.
    check_open: tuple[str, int] | None = None


class GatewayError(Invalid):
    pass


def _client() -> httpx.AsyncClient:
    """Swapped out in tests for a fake gateway (no real money, no network)."""
    return httpx.AsyncClient(timeout=TIMEOUT)


def _fail(resp: httpx.Response, what: str) -> GatewayError:
    try:
        body = resp.json()
        msg = (body.get("error") or {}).get("description") or (body.get("error") or {}).get(
            "message"
        )
    except ValueError:
        msg = None
    return GatewayError(f"{what}: {msg or f'the gateway answered {resp.status_code}'}")


# ---------- Razorpay ----------
class Razorpay:
    BASE = "https://api.razorpay.com/v1"

    def __init__(self, keys: Keys):
        self.keys = keys
        self.auth = (keys.key_id or "", keys.secret)

    async def check(self) -> None:
        async with _client() as c:
            r = await c.get(f"{self.BASE}/payment_links", params={"count": 1}, auth=self.auth)
        if r.status_code != 200:
            raise _fail(r, "Razorpay did not accept these keys")

    async def create(
        self, *, amount: int, currency: str, description: str, reference: str, customer: dict
    ) -> NewLink:
        body = {
            "amount": amount,
            "currency": currency,
            "description": description[:2048],
            "reference_id": reference[:40],
            "customer": {k: v for k, v in customer.items() if v},
            # Core sends the link itself (email / WhatsApp); Razorpay stays quiet.
            "notify": {"sms": False, "email": False},
            "reminder_enable": False,
        }
        async with _client() as c:
            r = await c.post(f"{self.BASE}/payment_links", json=body, auth=self.auth)
        if r.status_code not in (200, 201):
            raise _fail(r, "Razorpay could not create the link")
        data = r.json()
        return NewLink(link_id=data["id"], url=data["short_url"])

    async def cancel(self, link_id: str) -> None:
        async with _client() as c:
            r = await c.post(f"{self.BASE}/payment_links/{link_id}/cancel", auth=self.auth)
        if r.status_code not in (200, 400):  # 400: already paid / cancelled
            raise _fail(r, "Razorpay could not cancel the link")

    async def lookup(self, link_id: str) -> Paid | None:
        async with _client() as c:
            r = await c.get(f"{self.BASE}/payment_links/{link_id}", auth=self.auth)
        if r.status_code != 200:
            raise _fail(r, "Razorpay could not find the link")
        data = r.json()
        if data.get("status") != "paid":
            return None
        pay = next((p for p in data.get("payments") or [] if p.get("status") == "captured"), None)
        if pay is None:
            return None
        return Paid(
            event_id=f"lookup:{pay['payment_id']}",
            link_id=link_id,
            payment_id=pay["payment_id"],
            amount_minor=int(pay["amount"]),
            currency=data["currency"],
        )

    def webhook(self, headers: dict, body: bytes) -> Webhook:
        sig = headers.get("x-razorpay-signature", "")
        good = hmac.new(self.keys.webhook_secret.encode(), body, hashlib.sha256).hexdigest()
        if not sig or not hmac.compare_digest(sig, good):
            raise GatewayError("Bad signature")
        data = json.loads(body)
        event_type = data.get("event", "")
        # The body, not the x-razorpay-event-id header: the signature doesn't cover headers,
        # so a replayed body with a new id would get past the repeat check.
        event_id = hashlib.sha256(body).hexdigest()
        paid = None
        if event_type == "payment_link.paid":
            link = data["payload"]["payment_link"]["entity"]
            pay = data["payload"]["payment"]["entity"]
            paid = Paid(
                event_id=event_id,
                link_id=link["id"],
                payment_id=pay["id"],
                amount_minor=int(pay["amount"]),
                currency=pay["currency"],
            )
        refund = None
        if event_type == "refund.processed":  # CR-07: refunded on Razorpay's dashboard
            r = data["payload"]["refund"]["entity"]
            refund = Refunded(
                refund_id=r["id"],
                payment_id=r["payment_id"],
                amount_minor=int(r["amount"]),
                currency=r["currency"],
            )
        return Webhook(
            event_id=event_id, event_type=event_type, payload=data, paid=paid, refund=refund
        )


# ---------- Stripe ----------
class Stripe:
    BASE = "https://api.stripe.com/v1"

    def __init__(self, keys: Keys):
        self.keys = keys
        self.auth = (keys.secret, "")

    async def check(self) -> None:
        async with _client() as c:
            r = await c.get(f"{self.BASE}/balance", auth=self.auth)
        if r.status_code != 200:
            raise _fail(r, "Stripe did not accept this key")

    async def create(
        self, *, amount: int, currency: str, description: str, reference: str, customer: dict
    ) -> NewLink:
        async with _client() as c:
            price = await c.post(
                f"{self.BASE}/prices",
                auth=self.auth,
                data={
                    "currency": currency.lower(),
                    "unit_amount": str(amount),
                    "product_data[name]": description[:250],
                },
            )
            if price.status_code != 200:
                raise _fail(price, "Stripe could not create the price")
            r = await c.post(
                f"{self.BASE}/payment_links",
                auth=self.auth,
                data={
                    "line_items[0][price]": price.json()["id"],
                    "line_items[0][quantity]": "1",
                    "restrictions[completed_sessions][limit]": "1",
                    "metadata[reference]": reference[:40],
                },
            )
        if r.status_code != 200:
            raise _fail(r, "Stripe could not create the link")
        data = r.json()
        return NewLink(link_id=data["id"], url=data["url"])

    async def cancel(self, link_id: str) -> None:
        async with _client() as c:
            r = await c.post(
                f"{self.BASE}/payment_links/{link_id}", auth=self.auth, data={"active": "false"}
            )
        if r.status_code != 200:
            raise _fail(r, "Stripe could not switch the link off")

    async def lookup(self, link_id: str) -> Paid | None:
        async with _client() as c:
            r = await c.get(
                f"{self.BASE}/checkout/sessions",
                auth=self.auth,
                params={"payment_link": link_id, "limit": 3},
            )
        if r.status_code != 200:
            raise _fail(r, "Stripe could not look up the link")
        s = next((s for s in r.json().get("data", []) if s.get("payment_status") == "paid"), None)
        if s is None:
            return None
        return Paid(
            event_id=f"lookup:{s['id']}",
            link_id=link_id,
            payment_id=s.get("payment_intent") or s["id"],
            amount_minor=int(s["amount_total"]),
            currency=s["currency"].upper(),
        )

    def webhook(self, headers: dict, body: bytes) -> Webhook:
        parts = dict(
            p.split("=", 1) for p in headers.get("stripe-signature", "").split(",") if "=" in p
        )
        stamp, sig = parts.get("t", ""), parts.get("v1", "")
        signed = f"{stamp}.".encode() + body
        good = hmac.new(self.keys.webhook_secret.encode(), signed, hashlib.sha256).hexdigest()
        if not (stamp.isdigit() and sig and hmac.compare_digest(sig, good)):
            raise GatewayError("Bad signature")
        if abs(time.time() - int(stamp)) > STRIPE_TOLERANCE_S:
            raise GatewayError("The webhook is too old")
        data = json.loads(body)
        event_type = data.get("type", "")
        paid = None
        obj = (data.get("data") or {}).get("object") or {}
        if (
            event_type == "checkout.session.completed"
            and obj.get("payment_link")
            and obj.get("payment_status") == "paid"
        ):
            paid = Paid(
                event_id=data["id"],
                link_id=obj["payment_link"],
                payment_id=obj.get("payment_intent") or obj["id"],
                amount_minor=int(obj["amount_total"]),
                currency=obj["currency"].upper(),
            )
        refund = None
        if (
            event_type in ("refund.created", "refund.updated")
            and obj.get("status") == "succeeded"
            and obj.get("payment_intent")
        ):  # CR-07: refunded on Stripe's dashboard
            refund = Refunded(
                refund_id=obj["id"],
                payment_id=obj["payment_intent"],
                amount_minor=int(obj["amount"]),
                currency=obj["currency"].upper(),
            )
        return Webhook(
            event_id=data["id"], event_type=event_type, payload=data, paid=paid, refund=refund
        )


# ---------- Nomod ----------
def to_minor(amount: str | int | float, currency: str) -> int:
    """Nomod's decimal string ("2999.00", "78.860") to exact minor units; refuses anything
    finer than the currency allows."""
    try:
        value = Decimal(str(amount)) * (10 ** EXPONENT[currency])
    except (InvalidOperation, KeyError):
        raise GatewayError(f"Could not read the amount {amount!r} {currency}") from None
    if value != value.to_integral_value():
        raise GatewayError(f"The amount {amount} {currency} is finer than the currency allows")
    return int(value)


def to_decimal(amount_minor: int, currency: str) -> str:
    exp = EXPONENT[currency]
    return str(Decimal(amount_minor).scaleb(-exp).quantize(Decimal(1).scaleb(-exp)))


class Nomod:
    BASE = "https://api.nomod.com/v1"

    def __init__(self, keys: Keys):
        self.keys = keys
        self.headers = {"X-API-KEY": keys.secret}

    async def check(self) -> None:
        async with _client() as c:
            r = await c.get(f"{self.BASE}/charges", params={"page_size": 1}, headers=self.headers)
        if r.status_code != 200:
            raise _fail(r, "Nomod did not accept this API key")

    async def create(
        self, *, amount: int, currency: str, description: str, reference: str, customer: dict
    ) -> NewLink:
        if currency not in NOMOD_CURRENCIES:
            raise GatewayError(
                f"Nomod doesn't take {currency} (only {', '.join(NOMOD_CURRENCIES)}). "
                "Connect Razorpay or Stripe to this billing entity instead."
            )
        body = {
            "currency": currency,
            "items": [
                {"name": description[:100], "amount": to_decimal(amount, currency), "quantity": 1}
            ],  # fmt: skip
            "title": reference[:50],
            "note": description[:280],
            # The customer pays exactly the amount due: no tip, fee or pay-later on top.
            "allow_tip": False,
            "allow_service_fee": False,
            "allow_tabby": False,
            "allow_tamara": False,
            "shipping_address_required": False,
        }
        async with _client() as c:
            r = await c.post(f"{self.BASE}/links", json=body, headers=self.headers)
        if r.status_code not in (200, 201):
            raise _fail(r, "Nomod could not create the link")
        data = r.json()
        return NewLink(link_id=data["id"], url=data["url"])

    async def cancel(self, link_id: str) -> None:
        async with _client() as c:
            r = await c.delete(f"{self.BASE}/links/{link_id}/delete", headers=self.headers)
        if r.status_code not in (200, 204, 400, 404):  # 400 / 404: already archived or gone
            raise _fail(r, "Nomod could not archive the link")

    async def lookup(self, link_id: str) -> Paid | None:
        async with _client() as c:
            r = await c.get(
                f"{self.BASE}/charges", params={"link_id": link_id}, headers=self.headers
            )
        if r.status_code != 200:
            raise _fail(r, "Nomod could not look up the link")
        charge = next((x for x in r.json().get("results") or [] if x.get("status") == "paid"), None)
        if charge is None:
            return None
        currency = charge["currency"].upper()
        return Paid(
            event_id=f"lookup:{charge['id']}",
            link_id=link_id,
            payment_id=str(charge["id"]),
            amount_minor=_nomod_amount(charge, currency),
            currency=currency,
        )

    def webhook(self, headers: dict, body: bytes) -> Webhook:
        msg_id = headers.get("svix-id", "")
        stamp = headers.get("svix-timestamp", "")
        sigs = headers.get("svix-signature", "")
        secret = self.keys.webhook_secret
        try:
            key = base64.b64decode(secret.removeprefix("whsec_"), validate=True)
        except ValueError:
            raise GatewayError("The webhook signing secret is not in Nomod's format") from None
        signed = f"{msg_id}.{stamp}.".encode() + body
        good = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode()
        given = [s.split(",", 1)[1] for s in sigs.split() if s.startswith("v1,")]
        if not (msg_id and stamp.isdigit() and any(hmac.compare_digest(g, good) for g in given)):
            raise GatewayError("Bad signature")
        if abs(time.time() - int(stamp)) > STRIPE_TOLERANCE_S:
            raise GatewayError("The webhook is too old")
        data = json.loads(body)
        event_type = data.get("type", "")
        event_id = data.get("eventId") or msg_id
        check = None
        obj = data.get("data") or {}
        if event_type == "charge.completed" and obj.get("status") == "paid":
            currency = obj["currency"].upper()
            check = (currency, _nomod_amount(obj, currency))
        return Webhook(event_id=event_id, event_type=event_type, payload=data, paid=None,
                       check_open=check)  # fmt: skip


def _nomod_amount(charge: dict, currency: str) -> int:
    """What the customer paid towards the link: the total less any tip or service fee (both
    are switched off on our links, so normally the total). Webhooks use camelCase."""
    fee = charge.get("service_fee", charge.get("serviceFee")) or 0
    return (
        to_minor(charge["total"], currency)
        - to_minor(fee, currency)
        - to_minor(charge.get("tip") or 0, currency)
    )


GATEWAYS = {"razorpay": Razorpay, "stripe": Stripe, "nomod": Nomod}


def gateway(keys: Keys) -> Razorpay | Stripe | Nomod:
    return GATEWAYS[keys.gateway](keys)
