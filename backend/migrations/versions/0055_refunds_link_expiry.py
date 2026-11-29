"""CR-07 refunds and payment-link expiry (docs/plans/zoc-cr-07-refunds-plan.md; approved by
Suyog Nov 29; Decision log #48).

- refunds: money that came in and went back, against one payment (partly or fully, never more
  than paid). It does not make the money due again; a mistake is still a reversal.
- payments.refunded_minor / refunded_base_minor and invoices.refunded_minor: running totals.
- payment_links.expires_at and status 'expired'; tenant_settings.money_link_expiry_days
  (default 7, empty = never). Links made before this migration never expire.
- money_messages: kind 'refund' and refund_id (the customer's refund email).
- Permission refunds.create (Admin, Finance; the Owner has everything); activity types
  payment_refunded and payment_link_expired.

Revision ID: 0055
Revises: 0054
Create Date: 2026-11-29
"""

import sqlalchemy as sa
from alembic import op

from migrations.helpers import disable_tenant_rls, enable_tenant_rls

revision = "0055"
down_revision = "0054"
branch_labels = None
depends_on = None

PERMISSIONS = [("refunds.create", "money", "Record refunds of payments")]
GRANTS = {"admin": ["refunds.create"], "finance": ["refunds.create"]}
SYSTEM_TYPES = [
    ("payment_refunded", "Payment refunded", "undo-2"),
    ("payment_link_expired", "Payment link expired", "link-2-off"),
]


def _same_tenant(col: str, ref: str, name: str, ondelete: str | None = None):
    return sa.ForeignKeyConstraint(
        ["tenant_id", col], [f"{ref}.tenant_id", f"{ref}.id"], name=name, ondelete=ondelete
    )


def upgrade() -> None:
    now = sa.func.now()
    op.create_table(
        "refunds",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("payment_id", sa.Uuid, nullable=False),
        sa.Column("invoice_id", sa.Uuid, nullable=False),
        sa.Column("lead_id", sa.Uuid, nullable=False),
        sa.Column("entity_id", sa.Uuid, nullable=False),
        sa.Column("amount_minor", sa.BigInteger, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("method", sa.String(10), nullable=False),
        sa.Column("refunded_on", sa.Date, nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("reference", sa.String(120)),
        sa.Column("gateway_account_id", sa.Uuid),
        sa.Column("gateway_refund_id", sa.String(100)),
        sa.Column("status", sa.String(9), nullable=False, server_default="ok"),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.Column("cancelled_by_user_id", sa.Uuid),
        sa.Column("cancel_reason", sa.String(500)),
        sa.Column("recorded_by_user_id", sa.Uuid),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_refunds_tenant_id_id"),
        sa.UniqueConstraint(
            "tenant_id", "gateway_account_id", "gateway_refund_id", name="uq_refunds_gateway_id"
        ),
        _same_tenant("payment_id", "payments", "fk_refunds_payment_same_tenant"),
        _same_tenant("invoice_id", "invoices", "fk_refunds_invoice_same_tenant"),
        _same_tenant("lead_id", "leads", "fk_refunds_lead_same_tenant"),
        _same_tenant("entity_id", "billing_entities", "fk_refunds_entity_same_tenant"),
        _same_tenant("recorded_by_user_id", "users", "fk_refunds_recorder_same_tenant"),
        _same_tenant("cancelled_by_user_id", "users", "fk_refunds_canceller_same_tenant"),
        sa.CheckConstraint("amount_minor > 0", name="amount_positive"),
        sa.CheckConstraint("status IN ('ok', 'cancelled')", name="status_valid"),
        sa.CheckConstraint(
            "method IN ('gateway', 'bank', 'upi', 'cash', 'cheque', 'card', 'other')",
            name="method_valid",
        ),
    )
    op.execute(
        "ALTER TABLE refunds ADD CONSTRAINT fk_refunds_gateway_same_tenant FOREIGN KEY "
        "(tenant_id, gateway_account_id) REFERENCES gateway_accounts (tenant_id, id) "
        "ON DELETE SET NULL (gateway_account_id)"
    )
    op.create_index("ix_refunds_payment", "refunds", ["payment_id"])
    op.create_index("ix_refunds_refunded_on", "refunds", ["tenant_id", "refunded_on"])
    enable_tenant_rls("refunds")

    op.add_column(
        "payments",
        sa.Column("refunded_minor", sa.BigInteger, nullable=False, server_default="0"),
    )
    op.add_column("payments", sa.Column("refunded_base_minor", sa.BigInteger))
    op.create_check_constraint(
        "refund_within_payment",
        "payments",
        "refunded_minor >= 0 AND refunded_minor <= amount_minor",
    )
    op.add_column(
        "invoices",
        sa.Column("refunded_minor", sa.BigInteger, nullable=False, server_default="0"),
    )
    op.create_check_constraint(
        "refund_within_paid", "invoices", "refunded_minor >= 0 AND refunded_minor <= paid_minor"
    )
    op.add_column("payment_links", sa.Column("expires_at", sa.DateTime(timezone=True)))
    op.drop_constraint("status_valid", "payment_links", type_="check")
    op.create_check_constraint(
        "status_valid",
        "payment_links",
        "status IN ('active', 'paid', 'cancelled', 'flagged', 'expired')",
    )
    op.add_column(
        "tenant_settings",
        sa.Column("money_link_expiry_days", sa.Integer, server_default="7"),
    )
    op.add_column("money_messages", sa.Column("refund_id", sa.Uuid))
    op.create_foreign_key(
        "fk_money_messages_refund_same_tenant",
        "money_messages",
        "refunds",
        ["tenant_id", "refund_id"],
        ["tenant_id", "id"],
        ondelete="CASCADE",
    )
    op.drop_constraint("kind_valid", "money_messages", type_="check")
    op.create_check_constraint(
        "kind_valid",
        "money_messages",
        "kind IN ('invoice', 'receipt', 'reminder', 'void', 'refund')",
    )

    op.bulk_insert(
        sa.table("permissions", sa.column("code"), sa.column("module"), sa.column("description")),
        [dict(zip(("code", "module", "description"), p, strict=True)) for p in PERMISSIONS],
    )
    conn = op.get_bind()
    for tenant_id in conn.execute(sa.text("SELECT id FROM tenants")).scalars().all():
        conn.execute(sa.text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)})
        for role, codes in GRANTS.items():
            for code in codes:
                conn.execute(
                    sa.text(
                        "INSERT INTO role_permissions (tenant_id, role_id, permission_code) "
                        "SELECT tenant_id, id, :code FROM roles WHERE key = :key "
                        "ON CONFLICT DO NOTHING"
                    ),
                    {"code": code, "key": role},
                )
        for key, label, icon in SYSTEM_TYPES:
            conn.execute(
                sa.text(
                    "INSERT INTO activity_types (id, tenant_id, key, label, icon, is_system, "
                    "is_loggable, is_active, fields, position) "
                    "SELECT gen_random_uuid(), :t, :key, :label, :icon, true, false, true, "
                    "'[]'::jsonb, COALESCE(MAX(position), 0) + 1 FROM activity_types "
                    "WHERE tenant_id = :t HAVING COUNT(*) > 0 ON CONFLICT DO NOTHING"
                ),
                {"t": str(tenant_id), "key": key, "label": label, "icon": icon},
            )
    conn.execute(sa.text("SELECT set_config('app.tenant_id', '', true)"))


def downgrade() -> None:
    conn = op.get_bind()
    codes = [c for c, _, _ in PERMISSIONS]
    keys = [k for k, _, _ in SYSTEM_TYPES]
    for tenant_id in conn.execute(sa.text("SELECT id FROM tenants")).scalars().all():
        conn.execute(sa.text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)})
        conn.execute(
            sa.text("DELETE FROM role_permissions WHERE permission_code = ANY(:c)"), {"c": codes}
        )
        conn.execute(sa.text("DELETE FROM activities WHERE type_key = ANY(:k)"), {"k": keys})
        conn.execute(sa.text("DELETE FROM activity_types WHERE key = ANY(:k)"), {"k": keys})
        conn.execute(sa.text("DELETE FROM money_messages WHERE kind = 'refund'"))
        conn.execute(
            sa.text("UPDATE payment_links SET status = 'cancelled' WHERE status = 'expired'")
        )
    conn.execute(sa.text("SELECT set_config('app.tenant_id', '', true)"))
    op.execute("DELETE FROM permissions WHERE code = 'refunds.create'")
    op.drop_constraint("kind_valid", "money_messages", type_="check")
    op.create_check_constraint(
        "kind_valid", "money_messages", "kind IN ('invoice', 'receipt', 'reminder', 'void')"
    )
    op.drop_constraint("fk_money_messages_refund_same_tenant", "money_messages", type_="foreignkey")
    op.drop_column("money_messages", "refund_id")
    op.drop_column("tenant_settings", "money_link_expiry_days")
    op.drop_constraint("status_valid", "payment_links", type_="check")
    op.create_check_constraint(
        "status_valid", "payment_links", "status IN ('active', 'paid', 'cancelled', 'flagged')"
    )
    op.drop_column("payment_links", "expires_at")
    op.drop_constraint("refund_within_paid", "invoices", type_="check")
    op.drop_column("invoices", "refunded_minor")
    op.drop_constraint("refund_within_payment", "payments", type_="check")
    op.drop_column("payments", "refunded_base_minor")
    op.drop_column("payments", "refunded_minor")
    disable_tenant_rls("refunds")
    op.drop_table("refunds")
