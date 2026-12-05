import uuid

from sqlalchemy import BigInteger, Boolean, ForeignKey, Integer, String, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.models import TimestampMixin

# Frozen copy in migration 0028.
WHATSAPP_DEFAULTS = {
    "create_leads": True,
    "source_id": None,
    "stop_words": ["STOP", "UNSUBSCRIBE", "STOP ALL", "बंद"],
    "welcome": {"on": False, "text": ""},
    "away": {"on": False, "text": ""},
}


class TenantSettings(TimestampMixin, Base):
    """One row per tenant: labels, locale and defaults."""

    __tablename__ = "tenant_settings"

    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("tenants.id"), primary_key=True)
    labels: Mapped[dict] = mapped_column(JSONB)
    timezone: Mapped[str] = mapped_column(String(64))
    locale: Mapped[str] = mapped_column(String(10), default="en")
    default_country: Mapped[str] = mapped_column(String(2))  # ISO 3166, for phone normalization
    default_currency: Mapped[str] = mapped_column(
        String(3), default="USD"
    )  # ISO 4217, new pipelines
    # CR-02: the business currency for the one-currency view (None: default_currency)
    base_currency: Mapped[str | None] = mapped_column(String(3))
    branding: Mapped[dict] = mapped_column(JSONB, default=dict)
    # sequences (step 9a): quiet hours, sending days (0 = Monday) and the daily email cap
    engage: Mapped[dict] = mapped_column(
        JSONB,
        default=lambda: {
            "from": "09:00",
            "to": "20:00",
            "days": [0, 1, 2, 3, 4, 5],
            "daily_cap": 200,
        },  # fmt: skip
    )
    # Connected inboxes (step 9b-3): addresses and @domains never synced from anyone's mailbox.
    mail_exclusions: Mapped[list] = mapped_column(JSONB, default=list)
    # Copy-in address (step 9b-2): does an email with an unknown person create a lead, and how.
    # Security (finishing plan, batch 1): idle_minutes, ip_allowlist, alert_failed_sign_ins.
    security: Mapped[dict] = mapped_column(JSONB, default=dict)
    copy_in: Mapped[dict] = mapped_column(
        JSONB, default=lambda: {"create_leads": False, "source_id": None}
    )
    # Official WhatsApp number (step 10b): unknown number → lead, STOP words, autoresponder.
    whatsapp: Mapped[dict] = mapped_column(JSONB, default=lambda: dict(WHATSAPP_DEFAULTS))
    # calls (0035): record or not, days recordings are kept, unknown incoming → new lead
    calls: Mapped[dict] = mapped_column(
        JSONB, default=lambda: {"record": True, "keep_days": 30, "new_leads": False}
    )
    # Anti-leakage rule: open leads must get a next follow-up when worked (Decision log #21).
    follow_up_required: Mapped[bool] = mapped_column(Boolean, default=True)
    # Duplicates on automatic capture (R5): update the existing lead / flag / always create.
    duplicate_policy: Mapped[str] = mapped_column(String(12), default="update")
    org_grouping: Mapped[str] = mapped_column(String(10), default="off")  # off / suggest / auto
    leakage_hours: Mapped[int | None] = mapped_column(Integer)  # None = leakage guard off
    leakage_action: Mapped[str] = mapped_column(String(14), default="alert")  # alert / reassign
    # Lead scoring (step 4): engagement counts activities of the last N days; bands by score.
    engagement_days: Mapped[int] = mapped_column(Integer, default=30)
    hot_score: Mapped[int] = mapped_column(Integer, default=50)
    warm_score: Mapped[int] = mapped_column(Integer, default=20)
    # Customers and documents (step 5, Decision log #32).
    customer_prefix: Mapped[str] = mapped_column(String(10), default="C-")
    next_customer_number: Mapped[int] = mapped_column(Integer, default=1)
    document_reminder_days: Mapped[int] = mapped_column(Integer, default=3)
    storage_quota_bytes: Mapped[int] = mapped_column(BigInteger, default=2 * 1024**3)
    # Money (step 6, Decision log #34).
    money_reminder_before_days: Mapped[int] = mapped_column(Integer, default=3)
    # CR-07: new payment links expire after this many days (None: never).
    money_link_expiry_days: Mapped[int | None] = mapped_column(Integer, default=7)
    # CR-09: reminders make (or reuse) a payment link for the instalment first.
    money_reminder_links: Mapped[bool] = mapped_column(Boolean, default=True)
    money_overdue_every_days: Mapped[int] = mapped_column(Integer, default=7)
    money_default_pay: Mapped[str] = mapped_column(String(6), default="both")  # link/direct/both
    money_emails: Mapped[dict] = mapped_column(
        JSONB, default=lambda: {"invoice": True, "receipt": True, "reminder": True, "void": True}
    )
