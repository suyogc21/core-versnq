"""Platform tables: no tenant_id, managed by Versnq staff."""

import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.models import IdMixin, TimestampMixin


class Tenant(IdMixin, TimestampMixin, Base):
    """A client company. Its users reach Core at <slug>.<BASE_DOMAIN>."""

    __tablename__ = "tenants"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'suspended')", name="status_valid"),
        CheckConstraint("user_limit IS NULL OR user_limit >= 1", name="user_limit_valid"),
        CheckConstraint("plan IN ('trial', 'paid')", name="plan_valid"),
        CheckConstraint(
            "(paid_users IS NULL OR paid_users >= 1)"
            " AND (peak_paid_users IS NULL OR peak_paid_users >= 1)"
            " AND (paid_users IS NULL OR user_limit IS NULL OR paid_users <= user_limit)",
            name="paid_users_valid",
        ),
    )

    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(30), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="active")
    industry_pack: Mapped[str] = mapped_column(String(40))
    created_by_staff_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    # How many people may use the company (active users + pending invites, the Owner included;
    # API-key users don't count). Set by Versync staff per company; None = no limit.
    user_limit: Mapped[int | None] = mapped_column(Integer)
    # Versync's own billing of the company (Suyog, Dec 11), kept by staff; nothing is charged
    # automatically. Dates are India dates. Price per user per month in minor units (paise).
    plan: Mapped[str] = mapped_column(String(10), default="trial")
    trial_ends_on: Mapped[date | None] = mapped_column(Date)
    paid_until: Mapped[date | None] = mapped_column(Date)
    price_per_user_minor: Mapped[int | None] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    # Paid users (Suyog, Dec 11; docs/plans/seats-plan.md): what the company is billed for. Empty
    # = off, and the user limit alone applies. The Owner may go above it up to the user limit
    # after agreeing to the cost. peak_paid_users = the most since the last payment (the next
    # bill counts it).
    paid_users: Mapped[int | None] = mapped_column(Integer)
    peak_paid_users: Mapped[int | None] = mapped_column(Integer)

    @property
    def billing_state(self) -> str:
        """trial, trial_ended, paid or overdue, on today's India date."""
        today = india_today()
        if self.plan == "trial":
            ended = self.trial_ends_on is not None and self.trial_ends_on < today
            return "trial_ended" if ended else "trial"
        return "overdue" if self.paid_until is None or self.paid_until < today else "paid"

    @property
    def days_left(self) -> int | None:
        """Days until the trial ends or the paid period runs out (negative = past)."""
        end = self.trial_ends_on if self.plan == "trial" else self.paid_until
        return None if end is None else (end - india_today()).days

    @property
    def next_bill_on(self) -> date | None:
        """The day after the trial or the paid period ends."""
        end = self.trial_ends_on if self.plan == "trial" else self.paid_until
        return None if end is None else end + timedelta(days=1)

    @property
    def billed_users(self) -> int | None:
        """How many users the next bill counts: the most paid users since the last payment."""
        if self.paid_users is None:
            return None
        return max(self.paid_users, self.peak_paid_users or 0)

    @property
    def next_bill_minor(self) -> int | None:
        if self.billed_users is None or self.price_per_user_minor is None:
            return None
        return self.billed_users * self.price_per_user_minor


def india_today() -> date:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


class TenantPayment(IdMixin, Base):
    """A payment a company made to Versync, recorded by staff (UPI, bank…). Platform data: only
    staff endpoints read it, inside that company's context (row-level security)."""

    __tablename__ = "tenant_payments"
    __table_args__ = (
        CheckConstraint("amount_minor > 0", name="amount_positive"),
        CheckConstraint("method IN ('upi', 'bank', 'card', 'cash', 'other')", name="method_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"), index=True)
    paid_on: Mapped[date] = mapped_column(Date)
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3))
    method: Mapped[str] = mapped_column(String(10))
    covers_until: Mapped[date] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(Text)
    staff_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class GoogleOAuthAccount(IdMixin, Base):
    """Each Google account that ever connected a mailbox by one-click Gmail. Kept after
    disconnecting: Google's 100-user cap for unverified apps counts over the app's lifetime."""

    __tablename__ = "google_oauth_accounts"

    google_sub: Mapped[str] = mapped_column(String(64), unique=True)
    first_tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("tenants.id", ondelete="SET NULL")
    )
    first_connected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
