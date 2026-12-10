"""Platform tables: no tenant_id, managed by Versnq staff."""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.models import IdMixin, TimestampMixin


class Tenant(IdMixin, TimestampMixin, Base):
    """A client company. Its users reach Core at <slug>.<BASE_DOMAIN>."""

    __tablename__ = "tenants"
    __table_args__ = (
        CheckConstraint("status IN ('active', 'suspended')", name="status_valid"),
        CheckConstraint("user_limit IS NULL OR user_limit >= 1", name="user_limit_valid"),
    )

    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(30), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="active")
    industry_pack: Mapped[str] = mapped_column(String(40))
    created_by_staff_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    # How many people may use the company (active users + pending invites, the Owner included;
    # API-key users don't count). Set by Versync staff per company; None = no limit.
    user_limit: Mapped[int | None] = mapped_column(Integer)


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
