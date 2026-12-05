"""Targets and progress (CR-10, Decision log #49).

Daily activity targets (calls, follow-ups done) and monthly sales targets (deals won, booked
value, collected money). Actuals are the dashboards' own numbers (`reports.numbers.headline`).
Money targets are in the business currency: collected at the rate locked on each payment
(CR-02, net of refunds), booked at the rate of the day each deal was won. A currency with no
rate is shown apart, never guessed. A target change applies from that day / month on."""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.crm.models import Deal, Lead
from app.modules.money import fx
from app.modules.money.models import Payment
from app.modules.reports import numbers as N
from app.modules.targets.models import Target

METRICS = {  # metric -> period
    "calls": "day",
    "follow_ups": "day",
    "deals_won": "month",
    "booked": "month",
    "collected": "month",
}
MONEY = ("booked", "collected")
WORK_START, WORK_END = time(9, 0), time(19, 0)


def anchor(metric: str, today: date) -> date:
    """The day a change made today applies from."""
    return today if METRICS[metric] == "day" else today.replace(day=1)


async def current(
    db: AsyncSession, user_ids: set[uuid.UUID], today: date
) -> dict[tuple[uuid.UUID, str], int | None]:
    """(user, metric) -> the target that holds today (latest change on or before its anchor)."""
    if not user_ids:
        return {}
    rows = (
        await db.scalars(
            select(Target)
            .where(Target.user_id.in_(user_ids), Target.effective_from <= today)
            .order_by(Target.effective_from)
        )
    ).all()
    out: dict[tuple[uuid.UUID, str], int | None] = {}
    for t in rows:
        if t.effective_from <= anchor(t.metric, today):
            out[(t.user_id, t.metric)] = t.value
    return out


@dataclass
class Actual:
    value: int = 0
    unconverted: dict[str, int] = field(default_factory=dict)  # currency -> minor


async def _collected(db: AsyncSession, uid: uuid.UUID, p: N.Period, base: str) -> Actual:
    rows = (
        await db.execute(
            select(
                Payment.currency,
                Payment.base_currency,
                func.sum(Payment.base_minor - func.coalesce(Payment.refunded_base_minor, 0)),
                func.sum(Payment.amount_minor - Payment.refunded_minor),
            )
            .join(Lead, Lead.id == Payment.lead_id)
            .where(
                Payment.status == "ok",
                Payment.paid_on >= p.start_day,
                Payment.paid_on < p.end_day,
                Lead.owner_user_id == uid,
            )
            .group_by(Payment.currency, Payment.base_currency)
        )
    ).all()
    out = Actual()
    for cur, base_cur, in_base, own in rows:
        if base_cur == base and in_base is not None:
            out.value += int(in_base)
        elif own:
            out.unconverted[cur] = out.unconverted.get(cur, 0) + int(own)
    return out


async def _booked(db: AsyncSession, uid: uuid.UUID, p: N.Period, base: str) -> Actual:
    deals = (
        await db.execute(
            select(Deal.currency, Deal.amount_minor, Deal.closed_at).where(
                Deal.status == "won",
                Deal.closed_at >= p.start,
                Deal.closed_at < p.end,
                Deal.owner_user_id == uid,
            )
        )
    ).all()
    out = Actual()
    for cur, amount, closed in deals:
        if not amount:
            continue
        if cur == base:
            out.value += int(amount)
            continue
        day = closed.astimezone(ZoneInfo(p.tz)).date()
        found = await fx.rate(db, cur, base, day)
        if found is None:
            out.unconverted[cur] = out.unconverted.get(cur, 0) + int(amount)
        else:
            out.value += fx.convert(int(amount), cur, base, found[0])
    return out


async def actuals(
    db: AsyncSession, uid: uuid.UUID, today: date, tz: str, base: str
) -> dict[str, Actual]:
    day, month = N.period("today", tz, today), N.period("month", tz, today)
    d = await N.headline(db, {uid}, day)
    m = await N.headline(db, {uid}, month)
    return {
        "calls": Actual(d["calls"]),
        "follow_ups": Actual(d["follow_ups_done"]),
        "deals_won": Actual(m["deals_won"]),
        "booked": await _booked(db, uid, month, base),
        "collected": await _collected(db, uid, month, base),
    }


def pace(metric: str, now: datetime, tz: str) -> float:
    """How far through its day (working hours) or month we are: 0.0 to 1.0."""
    local = now.astimezone(ZoneInfo(tz))
    if METRICS[metric] == "day":
        start = datetime.combine(local.date(), WORK_START, local.tzinfo)
        end = datetime.combine(local.date(), WORK_END, local.tzinfo)
    else:
        start = datetime.combine(local.date().replace(day=1), time.min, local.tzinfo)
        nxt = (local.date().replace(day=28) + timedelta(days=4)).replace(day=1)
        end = datetime.combine(nxt, time.min, local.tzinfo)
    return min(1.0, max(0.0, (local - start) / (end - start)))


def status(target: int, actual: int, fraction: float) -> str:
    if actual >= target:
        return "hit"
    if actual == 0 and fraction == 0:
        return "not_started"
    return "on_track" if actual >= target * fraction else "behind"


def now() -> datetime:  # patched in tests
    return datetime.now(UTC)
