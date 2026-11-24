"""CR-02 (docs/plans/zoc-cr-01-02-plan.md): each payment keeps its own amount and currency, plus
the rate of the day the money arrived and its value in the business currency, locked for good.
Rates are faked here (no network)."""

import json
from datetime import date, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import delete, select, update

from app.core.events_model import Event
from app.core.modules import set_module
from app.core.tenancy import platform_session, tenant_session
from app.modules.money import fx
from app.modules.money.models import FxRate, Payment
from tests.factories import login_as, make_workspace
from tests.money.test_money import (  # noqa: F401 (fixtures)
    _customer,
    _draft,
    _issue,
    _pay,
    _today,
    folders,
)


@pytest.fixture
async def ws(client_for):
    tenant_id, slug = await make_workspace()
    async with tenant_session(tenant_id) as db:
        await set_module(db, tenant_id, "money", True)
    return tenant_id, client_for(slug)


@pytest.fixture(autouse=True)
async def no_rates():
    """fx_rates is shared by every company: start and end each test without any."""
    async with platform_session() as db:
        await db.execute(delete(FxRate))
    yield
    async with platform_session() as db:
        await db.execute(delete(FxRate))


async def _seed(rates: dict[date, dict[str, str]]):
    async with platform_session() as db:
        await fx.store(db, {d: {c: Decimal(v) for c, v in r.items()} for d, r in rates.items()})


# ---------- exact conversion ----------
def test_conversion_is_exact_and_rounds_half_up_per_currency():
    assert fx.convert(1_000_000, "INR", "USD", Decimal("0.0107898144")) == 10_790  # 107.898…
    assert fx.convert(1_000, "JPY", "USD", Decimal("0.0064")) == 640  # 0 → 2 digits
    assert fx.convert(10_000, "USD", "KWD", Decimal("0.3075")) == 30_750  # 2 → 3 digits
    assert fx.convert(1, "INR", "USD", Decimal("0.5")) == 1  # .5 goes up
    assert fx.convert(5, "USD", "JPY", Decimal("0.1")) == 0  # 0.005 yen
    assert fx.convert(3, "USD", "USD", Decimal(1)) == 3


async def test_the_gulf_uses_its_fixed_rate_and_a_gap_uses_the_last_day(ws):
    tenant_id, _ = ws
    friday = date(2026, 1, 2)
    await _seed({friday: {"INR": "90"}, friday - timedelta(days=30): {"INR": "50"}})
    async with tenant_session(tenant_id) as db:
        aed = Payment(currency="AED", amount_minor=300_000, paid_on=date(2026, 1, 3))
        assert await fx.lock(db, aed, "USD")
        sunday = Payment(currency="INR", amount_minor=900_000, paid_on=friday + timedelta(days=2))
        assert await fx.lock(db, sunday, "USD")
        cross = Payment(currency="INR", amount_minor=900_000, paid_on=friday)
        assert await fx.lock(db, cross, "AED")
        stale = Payment(currency="INR", amount_minor=1, paid_on=friday + timedelta(days=20))
        assert not await fx.lock(db, stale, "USD")  # a rate older than 14 days is not used
    assert (aed.fx_rate, aed.base_minor) == (Decimal("0.2722940776"), 81_688)
    assert (sunday.fx_rate, sunday.fx_on, sunday.base_minor) == (
        Decimal("0.0111111111"),
        friday,
        10_000,
    )
    assert cross.fx_rate == Decimal("0.0408055556") and cross.base_minor == 36_725
    assert stale.base_minor is None and stale.fx_rate is None


async def test_frankfurter_answers_are_read_exactly(monkeypatch):
    answers = {
        "/v1/2026-11-18..2026-11-20": {
            "base": "USD",
            "rates": {"2026-11-19": {"INR": 93.3, "CAD": 1.43}, "2026-11-20": {"INR": 92.68}},
        },
        "/v1/2026-11-20..2026-11-20": {
            "base": "USD",
            "date": "2026-11-20",
            "rates": {"INR": 92.68},
        },
    }
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(str(req.url))
        return httpx.Response(200, text=json.dumps(answers[req.url.path]))

    monkeypatch.setattr(
        fx, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )
    many = await fx.fetch(date(2026, 11, 18), date(2026, 11, 20))
    one = await fx.fetch(date(2026, 11, 20), date(2026, 11, 20))
    assert many[date(2026, 11, 19)] == {"INR": Decimal("93.3"), "CAD": Decimal("1.43")}
    assert one == {date(2026, 11, 20): {"INR": Decimal("92.68")}}
    assert all("base=USD" in u and u.startswith("https://api.frankfurter.dev/") for u in seen)


# ---------- payments, the dashboard, the business currency ----------
async def test_each_payment_keeps_the_rate_of_its_day_for_good(ws):
    tenant_id, c = ws
    _, h = await login_as(tenant_id, "admin")
    today = await _today(tenant_id)
    early = today - timedelta(days=10)
    await _seed({early: {"INR": "90"}, today: {"INR": "92.68"}})
    r = await c.patch("/api/v1/settings", json={"base_currency": "USD"}, headers=h)
    assert r.status_code == 200 and r.json()["base_currency"] == "USD", r.text
    cust = await _customer(c, h)
    inv = await _draft(
        c, h, cust["id"], [{"description": "Fee", "quantity": 1, "unit_price_minor": 1_000_000}]
    )
    await _issue(c, h, inv["id"])
    first = await _pay(c, h, inv["id"], 600_000, paid_on=str(early + timedelta(days=2)))
    assert first.status_code == 201, first.text
    second = await _pay(c, h, inv["id"], 400_000, paid_on=str(today))
    pays = {p["amount_minor"]: p for p in second.json()["payments"]}
    assert pays[600_000]["currency"] == "INR"  # never changed
    assert pays[600_000]["fx_rate"] == "0.0111111111" and pays[600_000]["fx_on"] == str(early)
    assert (pays[600_000]["base_currency"], pays[600_000]["base_minor"]) == ("USD", 6_667)
    assert pays[400_000]["base_minor"] == 4_316  # 400,000 × 0.0107898144, half up
    # Later rates never move a locked payment.
    async with platform_session() as db:
        await db.execute(update(FxRate).values(per_usd=Decimal("50")))
    after = (await c.get(f"/api/v1/invoices/{inv['id']}", headers=h)).json()["payments"]
    assert {p["base_minor"] for p in after} == {6_667, 4_316}
    async with tenant_session(tenant_id) as db:
        ev = (await db.scalars(select(Event).where(Event.type == "payment.received"))).all()
    assert sorted(e.payload["base_minor"] for e in ev) == [4_316, 6_667]
    assert {e.payload["base_currency"] for e in ev} == {"USD"}

    # The dashboard: collected at the locked values; a reversed payment drops out; money not
    # yet in at today's rate.
    await c.post(
        f"/api/v1/payments/{pays[600_000]['id']}/reverse", json={"reason": "Bounced"}, headers=h
    )
    async with platform_session() as db:  # back to the real rates for "today's rate"
        await db.execute(
            update(FxRate).where(FxRate.on_date == today).values(per_usd=Decimal("92.68"))
        )
    q = {"period": "custom", "from": str(early - timedelta(days=5)), "to": str(today)}
    money = (await c.get("/api/v1/dashboards/money", params=q, headers=h)).json()["current"]
    assert money["collected"] == [{"currency": "INR", "minor": 400_000}]
    assert money["in_base"] == {
        "currency": "USD",
        "collected_minor": 4_316,
        "invoiced_minor": 10_790,
        "due_minor": 6_474,
        "overdue_minor": 0,
        "missing_rates": [],
    }

    # A new business currency: past payments in it, at the same days' rates.
    r = await c.patch("/api/v1/settings", json={"base_currency": "INR"}, headers=h)
    assert r.json()["base_currency"] == "INR"
    after = (await c.get(f"/api/v1/invoices/{inv['id']}", headers=h)).json()["payments"]
    assert {(p["base_currency"], p["base_minor"]) for p in after} == {
        ("INR", 600_000),
        ("INR", 400_000),
    }


async def test_a_payment_without_a_rate_is_never_blocked_and_is_filled_later(ws, monkeypatch):
    tenant_id, c = ws
    _, h = await login_as(tenant_id, "admin")
    today = await _today(tenant_id)
    long_ago = today - timedelta(days=40)
    await c.patch("/api/v1/settings", json={"base_currency": "USD"}, headers=h)
    cust = await _customer(c, h)
    inv = await _draft(
        c, h, cust["id"], [{"description": "Fee", "quantity": 1, "unit_price_minor": 1_000_000}]
    )
    await _issue(c, h, inv["id"], issue_date=str(long_ago))
    r = await _pay(c, h, inv["id"], 1_000_000, paid_on=str(long_ago))
    assert r.status_code == 201, r.text
    assert r.json()["payments"][0]["base_minor"] is None  # no rate yet: saved anyway
    q = {"period": "custom", "from": str(long_ago), "to": str(today)}
    money = (await c.get("/api/v1/dashboards/money", params=q, headers=h)).json()["current"]
    assert money["in_base"]["missing_rates"] == ["INR"]

    asked = []

    def handler(req: httpx.Request) -> httpx.Response:
        start, end = (date.fromisoformat(x) for x in req.url.path.rsplit("/", 1)[1].split(".."))
        asked.append((start, end))
        days = (end - start).days + 1
        rates = {str(start + timedelta(days=i)): {"INR": 80} for i in range(days)}
        return httpx.Response(200, text=json.dumps({"base": "USD", "rates": rates}))

    monkeypatch.setattr(
        fx, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )
    out = await fx.refresh_and_fill([tenant_id])
    assert out["locked"] >= 1
    assert asked[0][0] == date.today() - timedelta(days=fx.LOOKBACK)  # the regular refresh
    assert min(s for s, _ in asked) <= long_ago  # then the older days, once
    pay = (await c.get(f"/api/v1/invoices/{inv['id']}", headers=h)).json()["payments"][0]
    assert (pay["fx_rate"], pay["base_minor"], pay["fx_on"]) == (
        "0.0125000000",
        12_500,
        str(long_ago),
    )
    before = len(asked)
    again = await fx.refresh_and_fill([tenant_id])
    assert again["locked"] == 0
    assert asked[before:] == [asked[0]]  # nothing waiting: only the regular refresh
