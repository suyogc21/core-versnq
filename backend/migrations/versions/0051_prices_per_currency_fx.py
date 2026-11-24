"""CR-01 prices per currency + CR-02 the exchange rate locked on each payment
(docs/plans/zoc-cr-01-02-plan.md; approved by Suyog Nov 24).

- product_prices: a product's set price in another currency (never converted).
- fx_rates: public daily rates, units per 1 USD. Shared by every company, so no tenant_id and
  no row-level security (like `permissions`); only the rates job writes to it.
- payments: the rate, the business currency and the amount in it, locked when the money arrives.
- tenant_settings.base_currency: the business currency for the one-currency view (empty: the
  company's default currency).

Revision ID: 0051
Revises: 0050
Create Date: 2026-11-24
"""

import sqlalchemy as sa
from alembic import op

from migrations.helpers import disable_tenant_rls, enable_tenant_rls

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None


def upgrade() -> None:
    now = sa.func.now()
    op.create_table(
        "product_prices",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("product_id", sa.Uuid, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("price_minor", sa.BigInteger, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_product_prices_tenant_id_id"),
        sa.UniqueConstraint(
            "tenant_id", "product_id", "currency", name="uq_product_prices_product_currency"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "product_id"],
            ["products.tenant_id", "products.id"],
            name="fk_product_prices_product_same_tenant",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("price_minor >= 0", name="price_not_negative"),
    )
    enable_tenant_rls("product_prices")

    op.create_table(
        "fx_rates",
        sa.Column("on_date", sa.Date, primary_key=True),
        sa.Column("currency", sa.String(3), primary_key=True),
        sa.Column("per_usd", sa.Numeric(24, 10), nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        sa.CheckConstraint("per_usd > 0", name="rate_positive"),
    )

    op.add_column("payments", sa.Column("fx_rate", sa.Numeric(24, 10)))
    op.add_column("payments", sa.Column("base_currency", sa.String(3)))
    op.add_column("payments", sa.Column("base_minor", sa.BigInteger))
    op.add_column("payments", sa.Column("fx_on", sa.Date))
    op.add_column("tenant_settings", sa.Column("base_currency", sa.String(3)))


def downgrade() -> None:
    op.drop_column("tenant_settings", "base_currency")
    for col in ("fx_on", "base_minor", "base_currency", "fx_rate"):
        op.drop_column("payments", col)
    op.drop_table("fx_rates")
    disable_tenant_rls("product_prices")
    op.drop_table("product_prices")
