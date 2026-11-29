"""Exchange rates (CR-02, docs/plans/zoc-cr-01-02-plan.md).

Money stays in the currency it was charged in. For the one-currency business view, each payment
gets the rate of the day the money arrived, locked for good, with its value in the company's
business currency. Nothing stored is ever converted or overwritten.

Rates: the European Central Bank's daily rates through Frankfurter (free, no key), as units per
1 USD. Currencies with an official fixed rate to the US dollar (the Gulf) use that rate. A day
without a rate (weekends, holidays) uses the last one before it, at most STALE days old.
Conversion is exact: Decimal arithmetic, rounded half up to the target currency's minor units.
"""

import json
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

import httpx
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.money import EXPONENT
from app.modules.money.models import FxRate, Payment
from app.modules.settings.models import TenantSettings

URL = "https://api.frankfurter.dev/v1"
USD = "USD"
# Official fixed rates to the US dollar (units per 1 USD), set by each central bank.
PEGGED = {
    "AED": Decimal("3.6725"),
    "SAR": Decimal("3.75"),
    "QAR": Decimal("3.64"),
    "OMR": Decimal("0.3845"),
    "BHD": Decimal("0.376"),
}
STALE = 14  # days: an older rate is not used
LOOKBACK = 10  # days fetched by each regular refresh
CHUNK = 90  # days per request when filling old payments
RATE_PLACES = Decimal("0.0000000001")  # 10 decimal places, as stored
FILL_BATCH = 2000


def _client() -> httpx.AsyncClient:  # swapped out in tests (no network)
    return httpx.AsyncClient(timeout=20)


async def fetch(start: date, end: date) -> dict[date, dict[str, Decimal]]:
    """Units per 1 USD for each published day in [start, end]."""
    async with _client() as http:
        r = await http.get(f"{URL}/{start.isoformat()}..{end.isoformat()}", params={"base": USD})
    r.raise_for_status()
    data = json.loads(r.text, parse_float=Decimal, parse_int=Decimal)
    rates = data.get("rates") or {}
    if rates and not all(isinstance(v, dict) for v in rates.values()):
        rates = {data["date"]: rates}  # a one-day answer
    return {
        date.fromisoformat(d): {c: Decimal(v) for c, v in day.items() if Decimal(v) > 0}
        for d, day in rates.items()
    }


async def store(db: AsyncSession, rates: dict[date, dict[str, Decimal]]) -> int:
    n = 0
    for day, by_currency in rates.items():
        for cur, per_usd in by_currency.items():
            if cur not in EXPONENT or cur in PEGGED:
                continue
            stmt = insert(FxRate).values(on_date=day, currency=cur, per_usd=per_usd, source="ecb")
            await db.execute(
                stmt.on_conflict_do_update(
                    index_elements=["on_date", "currency"],
                    set_={"per_usd": stmt.excluded.per_usd, "source": stmt.excluded.source},
                )
            )
            n += 1
    return n


async def per_usd(db: AsyncSession, cur: str, day: date) -> tuple[Decimal, date] | None:
    """Units of `cur` per 1 USD on `day` (or the last published day before it)."""
    if cur == USD:
        return Decimal(1), day
    if cur in PEGGED:
        return PEGGED[cur], day
    row = (
        await db.execute(
            select(FxRate.per_usd, FxRate.on_date)
            .where(
                FxRate.currency == cur,
                FxRate.on_date <= day,
                FxRate.on_date > day - timedelta(days=STALE),
            )
            .order_by(FxRate.on_date.desc())
            .limit(1)
        )
    ).first()
    return (row[0], row[1]) if row else None


def convert(amount_minor: int, frm: str, to: str, rate: Decimal) -> int:
    """`amount_minor` of `frm` at `rate` (1 frm = rate to) in `to`'s minor units, half up."""
    scaled = Decimal(amount_minor) * rate * (Decimal(10) ** (EXPONENT[to] - EXPONENT[frm]))
    return int(scaled.quantize(Decimal(1), rounding=ROUND_HALF_UP))


async def rate(db: AsyncSession, frm: str, to: str, day: date) -> tuple[Decimal, date] | None:
    """1 `frm` = x `to` on `day`, to 10 places; the date is the older of the two rates used."""
    if frm == to:
        return Decimal(1), day
    a, b = await per_usd(db, frm, day), await per_usd(db, to, day)
    if a is None or b is None:
        return None
    return (b[0] / a[0]).quantize(RATE_PLACES, rounding=ROUND_HALF_UP), min(a[1], b[1])


async def base_currency(db: AsyncSession) -> str:
    s = await db.scalar(select(TenantSettings))
    return s.base_currency or s.default_currency


async def lock(db: AsyncSession, payment: Payment, base: str | None = None) -> bool:
    """Lock the rate of the day the money arrived onto the payment. False if no rate yet."""
    base = base or await base_currency(db)
    found = await rate(db, payment.currency, base, payment.paid_on)
    if found is None:
        payment.fx_rate = payment.base_currency = payment.base_minor = payment.fx_on = None
        payment.refunded_base_minor = None
        return False
    payment.fx_rate, payment.fx_on = found
    payment.base_currency = base
    payment.base_minor = convert(payment.amount_minor, payment.currency, base, found[0])
    # CR-07: refunds at the same rate, so a full refund takes back exactly base_minor.
    payment.refunded_base_minor = convert(
        payment.refunded_minor or 0, payment.currency, base, found[0]
    )
    return True


async def fill(db: AsyncSession) -> tuple[int, date | None]:
    """Lock payments that have no rate yet, or one in an old business currency. Returns how
    many were locked and the earliest day still without a rate."""
    base = await base_currency(db)
    todo = (
        await db.scalars(
            select(Payment)
            .where(or_(Payment.base_minor.is_(None), Payment.base_currency != base))
            .order_by(Payment.paid_on)
            .limit(FILL_BATCH)
        )
    ).all()
    done, missing = 0, None
    for p in todo:
        if await lock(db, p, base):
            done += 1
        elif missing is None:
            missing = p.paid_on
    return done, missing


async def refresh_and_fill(tenant_ids) -> dict:
    """The rates job: fetch recent rates, lock waiting payments, and fetch older rates once
    when old payments need them (the first run after this went live)."""
    from app.core.tenancy import platform_session, tenant_session

    today = date.today()
    stored = 0
    async with platform_session() as db:
        stored += await store(db, await fetch(today - timedelta(days=LOOKBACK), today))
    locked, earliest = 0, None
    for t in tenant_ids:
        async with tenant_session(t) as db:
            n, missing = await fill(db)
        locked += n
        if missing and (earliest is None or missing < earliest):
            earliest = missing
    if earliest and earliest < today - timedelta(days=LOOKBACK):
        start = earliest - timedelta(days=STALE // 2)
        async with platform_session() as db:
            while start < today:
                end = min(start + timedelta(days=CHUNK), today)
                stored += await store(db, await fetch(start, end))
                start = end + timedelta(days=1)
        for t in tenant_ids:
            async with tenant_session(t) as db:
                locked += (await fill(db))[0]
    return {"rates": stored, "locked": locked}
