"""Versync's own billing of companies (Suyog, Dec 11): a morning email to staff listing trials
that end within 3 days (or ended) and paid companies whose period runs out within 3 days (or
ran out). Only a reminder: nothing is charged, emailed to the company or switched off."""

from datetime import timedelta

from sqlalchemy import and_, or_, select

from app.core.config import get_settings
from app.core.mailer import Email, get_mailer
from app.core.tenancy import platform_session
from app.platform.models import Tenant, india_today

SOON = timedelta(days=3)


async def due() -> list[Tenant]:
    """Active companies needing attention, soonest first."""
    limit = india_today() + SOON
    async with platform_session() as s:
        rows = await s.scalars(
            select(Tenant).where(
                Tenant.status == "active",
                or_(
                    and_(Tenant.plan == "trial", Tenant.trial_ends_on <= limit),
                    and_(
                        Tenant.plan == "paid",
                        or_(Tenant.paid_until.is_(None), Tenant.paid_until <= limit),
                    ),
                ),
            )
        )
        return sorted(rows, key=lambda t: t.days_left if t.days_left is not None else -9999)


def _bill(t: Tenant) -> str:
    """' · next bill ₹1,596 (4 users)' when the company is on paid users and has a price."""
    from app.modules.users.seats import show

    if t.next_bill_minor is None:
        return ""
    return f" · next bill {show(t.next_bill_minor, t.currency)} ({t.billed_users} users)"


def _line(t: Tenant) -> str:
    return _what(t) + _bill(t)


def _what(t: Tenant) -> str:
    days = t.days_left
    if t.plan == "trial":
        when = "ended" if days is not None and days < 0 else f"ends in {days} day(s)"
        return f"- {t.name} ({t.slug}): trial {when} ({t.trial_ends_on:%d %b})"
    if t.paid_until is None:
        return f"- {t.name} ({t.slug}): paid plan with no paid-until date"
    when = "ran out" if days < 0 else f"runs out in {days} day(s)"
    return f"- {t.name} ({t.slug}): paid period {when} ({t.paid_until:%d %b})"


async def send_digest() -> int:
    """Email staff (ALERT_EMAIL) the list. Returns how many companies were listed."""
    to = get_settings().alert_email
    rows = await due()
    if not rows or not to:
        return len(rows)
    await get_mailer().send(
        Email(
            to=to,
            subject=f"[Versync] {len(rows)} trial(s) or payment(s) need attention",
            body="Good morning,\n\n"
            + "\n".join(_line(t) for t in rows)
            + "\n\nOpen the staff console to extend a trial, record a payment or suspend.\n",
        )
    )
    return len(rows)
