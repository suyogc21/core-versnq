"""Paid users (Suyog, Dec 11; docs/plans/seats-plan.md).

A company may have two numbers, both kept on its tenant row:
- the user limit: the ceiling, set by Versync staff (Decision log #50);
- paid users: what it is billed for (paid users x the price per user staff entered).

Paid users empty = off: only the limit applies, as before. When it is set:
- in a trial, paid users simply follow the users in use (no prompt), so the first bill is right;
- on a paid plan, adding someone beyond paid users needs the Owner to agree to the cost shown,
  for the exact price shown; paid users then go up and the agreement is in the audit log;
- removing someone lowers paid users only if the Owner asks, and the next bill still counts the
  most paid users since the last payment (peak_paid_users).
No pro-rata and no GST (Suyog, Dec 11): an added user is charged from the next bill.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict
from app.modules.audit.models import record
from app.modules.auth.deps import CurrentUser
from app.platform.models import Tenant


class UserLimitReached(Conflict):
    code = "user_limit_reached"

    def __init__(self, limit: int):
        super().__init__(
            f"Your plan has {limit} users. To add someone, disable a user who has left, "
            "or ask Versync for more users."
        )


class SeatNeedsConfirmation(Conflict):
    """The Owner must agree to the extra cost first. The answer carries what to show."""

    code = "seat_needs_confirmation"


class SeatNeedsOwner(Conflict):
    code = "seat_needs_owner"


class SeatNeedsVersync(Conflict):
    code = "seat_needs_versync"


@dataclass
class Confirm:
    """What the Owner agreed to: the price per user they were shown."""

    price_seen_minor: int


@dataclass
class SeatChange:
    """A confirmed increase, for the emails sent after the commit."""

    company: str
    confirmed_by: str
    added: int
    paid_users: int
    monthly: str
    next_bill_on: str | None


def show(minor: int, currency: str) -> str:
    """₹1,596 or ₹12,34,567.50 for rupees (Indian grouping); 'USD 1,596.00' otherwise."""
    whole, part = divmod(minor, 100)
    paise = f".{part:02d}" if part else ""
    if currency != "INR":
        return f"{currency} {whole:,}.{part:02d}"
    s = str(whole)
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        s = ",".join([head, *groups, tail]) if head else ",".join([*groups, tail])
    return f"₹{s}{paise}"


def _when(t: Tenant) -> str | None:
    return f"{t.next_bill_on:%-d %b %Y}" if t.next_bill_on else None


async def users_used(db: AsyncSession) -> int:
    """People using the company: active users and pending invites (API-key users don't count)."""
    from app.modules.users.models import User

    return (
        await db.scalar(
            select(func.count()).select_from(User).where(User.status.in_(("active", "invited")))
        )
        or 0
    )


async def _locked_tenant(db: AsyncSession, tenant_id: uuid.UUID) -> Tenant:
    # one change at a time per company, so two invites at once can't both take the last place
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"user-limit:{tenant_id}"))))
    return await db.get(Tenant, tenant_id, populate_existing=True)


def _extra(t: Tenant, added: int) -> dict:
    """What the Owner is shown before agreeing."""
    price, cur = t.price_per_user_minor, t.currency
    paid_after = t.paid_users + added
    return {
        "extra_users": added,
        "paid_users": t.paid_users,
        "price_per_user_minor": price,
        "currency": cur,
        "new_monthly_minor": paid_after * price,
        "next_bill_on": t.next_bill_on.isoformat() if t.next_bill_on else None,
    }


async def take_seat(
    db: AsyncSession, actor: CurrentUser, tenant_id: uuid.UUID, confirm: Confirm | None
) -> SeatChange | None:
    """Room for one more person (an invite or re-enabling someone), or a clear refusal."""
    t = await _locked_tenant(db, tenant_id)
    used = await users_used(db)
    if t.user_limit is not None and used >= t.user_limit:
        raise UserLimitReached(t.user_limit)
    if t.paid_users is None:
        return None
    if t.plan == "trial":  # free during the trial; the first bill counts who is there
        t.paid_users = max(t.paid_users, used + 1)
        t.peak_paid_users = t.paid_users
        return None
    added = used + 1 - t.paid_users
    if added <= 0:
        return None
    if t.price_per_user_minor is None:
        raise SeatNeedsVersync(
            f"Your plan pays for {t.paid_users} users. Contact Versync to add more users."
        )
    if actor.role.key != "owner":
        raise SeatNeedsOwner(
            f"Your plan pays for {t.paid_users} users. Ask your owner to add more users."
        )
    facts = _extra(t, added)
    each = show(t.price_per_user_minor, t.currency)
    total = show(facts["new_monthly_minor"], t.currency)
    when = _when(t) or "your next bill"
    if confirm is None:
        raise SeatNeedsConfirmation(
            f"You're using all {t.paid_users} paid users. Adding {added} more adds {each}/month "
            f"per user to your bill from {when}. New monthly total: {total}.",
            facts,
        )
    if confirm.price_seen_minor != t.price_per_user_minor:
        raise SeatNeedsConfirmation(
            f"The price changed: it is now {each}/month per user. New monthly total: {total}.",
            facts,
            code="seat_price_changed",
        )
    before = {"paid_users": t.paid_users, "peak_paid_users": t.peak_paid_users}
    t.paid_users += added
    t.peak_paid_users = max(t.peak_paid_users or 0, t.paid_users)
    await record(
        db,
        tenant_id=t.id,
        actor_id=actor.user.id,
        action="seats.added",
        entity_type="seats",
        entity_id=t.id,
        before=before,
        after={
            "paid_users": t.paid_users,
            "peak_paid_users": t.peak_paid_users,
            "price_per_user_minor": t.price_per_user_minor,
            "currency": t.currency,
            "monthly_minor": t.paid_users * t.price_per_user_minor,
            "next_bill_on": facts["next_bill_on"],
            "confirmed_by": actor.user.email,
        },
    )
    return SeatChange(
        company=t.name,
        confirmed_by=f"{actor.user.name} ({actor.user.email})",
        added=added,
        paid_users=t.paid_users,
        monthly=total,
        next_bill_on=_when(t),
    )


async def release_seat(
    db: AsyncSession, actor: CurrentUser, tenant_id: uuid.UUID, remove_from_bill: bool
) -> None:
    """After someone is disabled. The next bill still counts this period's most users."""
    t = await _locked_tenant(db, tenant_id)
    if t.paid_users is None:
        return
    used = await users_used(db)
    if t.plan == "trial":
        t.paid_users = t.peak_paid_users = max(1, used)
        return
    if not remove_from_bill or actor.role.key != "owner":
        return
    new = max(1, used, t.paid_users - 1)
    if new == t.paid_users:
        return
    before = {"paid_users": t.paid_users}
    t.paid_users = new
    await record(
        db,
        tenant_id=t.id,
        actor_id=actor.user.id,
        action="seats.removed",
        entity_type="seats",
        entity_id=t.id,
        before=before,
        after={
            "paid_users": new,
            "peak_paid_users": t.peak_paid_users,
            "confirmed_by": actor.user.email,
        },
    )
