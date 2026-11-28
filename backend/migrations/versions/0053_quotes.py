"""CR-03 quotations (docs/plans/zoc-cr-03-04-plan.md; approved by Suyog Nov 28).

- quotes, quote_lines: a priced offer from a deal (draft, sent, accepted, declined, expired,
  invoiced), lines priced like invoice lines.
- billing_entities: quote_prefix (default "QT-") and next_quote_number, an own series.
- Permissions quotes.read and quotes.create (Admin, Sales Manager, Sales User; Finance reads);
  activity types quote_sent and quote_answered.

Revision ID: 0053
Revises: 0052
Create Date: 2026-11-28
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from migrations.helpers import disable_tenant_rls, enable_tenant_rls

revision = "0053"
down_revision = "0052"
branch_labels = None
depends_on = None

PERMISSIONS = [
    ("quotes.read", "money", "See quotes"),
    ("quotes.create", "money", "Make and send quotes for leads you can see"),
]
GRANTS = {
    "admin": ["quotes.read", "quotes.create"],
    "sales_manager": ["quotes.read", "quotes.create"],
    "sales_user": ["quotes.read", "quotes.create"],
    "finance": ["quotes.read"],
}
SYSTEM_TYPES = [
    ("quote_sent", "Quote sent", "file-text"),
    ("quote_answered", "Quote answered", "file-check"),
]


def _same_tenant(col: str, ref: str, name: str, ondelete: str | None = None):
    return sa.ForeignKeyConstraint(
        ["tenant_id", col], [f"{ref}.tenant_id", f"{ref}.id"], name=name, ondelete=ondelete
    )


def upgrade() -> None:
    now = sa.func.now()
    op.add_column(
        "billing_entities",
        sa.Column("quote_prefix", sa.String(20), nullable=False, server_default="QT-"),
    )
    op.add_column(
        "billing_entities",
        sa.Column("next_quote_number", sa.Integer, nullable=False, server_default="1"),
    )
    op.create_table(
        "quotes",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("lead_id", sa.Uuid, nullable=False),
        sa.Column("deal_id", sa.Uuid),
        sa.Column("entity_id", sa.Uuid, nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("number", sa.String(40)),
        sa.Column("status", sa.String(9), nullable=False, server_default="draft"),
        sa.Column("issue_date", sa.Date),
        sa.Column("valid_until", sa.Date),
        sa.Column("notes", sa.Text),
        sa.Column("subtotal_minor", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("discount_minor", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("tax_minor", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("total_minor", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("tax_breakdown", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("answered_at", sa.DateTime(timezone=True)),
        sa.Column("answer_note", sa.String(500)),
        sa.Column("invoice_id", sa.Uuid),
        sa.Column("created_by_user_id", sa.Uuid),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("brand_id", sa.Uuid),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_quotes_tenant_id_id"),
        _same_tenant("lead_id", "leads", "fk_quotes_lead_same_tenant", "CASCADE"),
        _same_tenant("deal_id", "deals", "fk_quotes_deal_same_tenant", "SET NULL"),
        _same_tenant("entity_id", "billing_entities", "fk_quotes_entity_same_tenant"),
        sa.CheckConstraint(
            "status IN ('draft', 'sent', 'accepted', 'declined', 'expired', 'invoiced')",
            name="status_valid",
        ),
        sa.CheckConstraint("total_minor >= 0", name="total_not_negative"),
    )
    op.create_index("ix_quotes_lead_id", "quotes", ["lead_id"])
    op.create_index(
        "uq_quotes_entity_number",
        "quotes",
        ["tenant_id", "entity_id", "number"],
        unique=True,
        postgresql_where=sa.text("number IS NOT NULL"),
    )
    enable_tenant_rls("quotes")
    op.create_table(
        "quote_lines",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("quote_id", sa.Uuid, nullable=False),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("product_id", sa.Uuid),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("quantity", sa.Integer, nullable=False),
        sa.Column("unit_price_minor", sa.BigInteger, nullable=False),
        sa.Column("discount_minor", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("net_minor", sa.BigInteger, nullable=False),
        sa.Column("tax_rate_id", sa.Uuid),
        sa.Column("tax_name", sa.String(60)),
        sa.Column("tax_parts", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("tax_minor", sa.BigInteger, nullable=False, server_default="0"),
        sa.Column("total_minor", sa.BigInteger, nullable=False),
        sa.UniqueConstraint("tenant_id", "id", name="uq_quote_lines_tenant_id_id"),
        _same_tenant("quote_id", "quotes", "fk_quote_lines_quote_same_tenant", "CASCADE"),
    )
    op.create_index("ix_quote_lines_quote_id", "quote_lines", ["quote_id"])
    enable_tenant_rls("quote_lines")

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
    conn.execute(sa.text("SELECT set_config('app.tenant_id', '', true)"))
    op.execute("DELETE FROM permissions WHERE code IN ('quotes.read', 'quotes.create')")
    disable_tenant_rls("quote_lines")
    op.drop_table("quote_lines")
    disable_tenant_rls("quotes")
    op.drop_table("quotes")
    op.drop_column("billing_entities", "next_quote_number")
    op.drop_column("billing_entities", "quote_prefix")
