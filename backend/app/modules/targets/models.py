"""Sales and activity targets (CR-10, migration 0058)."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Date,
    DateTime,
    ForeignKeyConstraint,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.modules.crm.models import TenantScoped


class Target(TenantScoped, Base):
    """One person's target for one metric, from a day (daily metrics) or a month (monthly).
    A change is a new row, so earlier days and months keep the target they had."""

    __tablename__ = "targets"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_targets_tenant_id_id"),
        UniqueConstraint(
            "tenant_id", "user_id", "metric", "effective_from", name="uq_targets_user_metric_from"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "user_id"],
            ["users.tenant_id", "users.id"],
            name="fk_targets_user_same_tenant",
            ondelete="CASCADE",
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    metric: Mapped[str] = mapped_column(String(12))
    value: Mapped[int | None] = mapped_column(BigInteger)  # None: no target from then on
    effective_from: Mapped[date] = mapped_column(Date)
    set_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=func.now())
