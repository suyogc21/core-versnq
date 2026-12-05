"""CR-10 sales targets (docs/plans/zoc-cr-10-targets-plan.md; approved by Suyog Dec 5).

targets: one person's target for one metric from a day (daily: calls, follow_ups) or a month
(monthly: deals_won, booked, collected; money in minor units of the business currency). A
change is a new row from that day or month on, so the past keeps its target. value NULL: no
target from then on. Permission targets.manage (Admin, Sales Manager; the Owner has all).

Revision ID: 0058
Revises: 0057
Create Date: 2026-12-05
"""

import sqlalchemy as sa
from alembic import op

from migrations.helpers import disable_tenant_rls, enable_tenant_rls

revision = "0058"
down_revision = "0057"
branch_labels = None
depends_on = None

PERMISSIONS = [("targets.manage", "crm", "Set sales and activity targets for your team")]
GRANTS = {"admin": ["targets.manage"], "sales_manager": ["targets.manage"]}


def upgrade() -> None:
    op.create_table(
        "targets",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("user_id", sa.Uuid, nullable=False),
        sa.Column("metric", sa.String(12), nullable=False),
        sa.Column("value", sa.BigInteger),
        sa.Column("effective_from", sa.Date, nullable=False),
        sa.Column("set_by_user_id", sa.Uuid),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("tenant_id", "id", name="uq_targets_tenant_id_id"),
        sa.UniqueConstraint(
            "tenant_id", "user_id", "metric", "effective_from", name="uq_targets_user_metric_from"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "user_id"],
            ["users.tenant_id", "users.id"],
            name="fk_targets_user_same_tenant",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "metric IN ('calls', 'follow_ups', 'deals_won', 'booked', 'collected')",
            name="metric_valid",
        ),
        sa.CheckConstraint("value IS NULL OR value >= 0", name="value_not_negative"),
    )
    enable_tenant_rls("targets")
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
    conn.execute(sa.text("SELECT set_config('app.tenant_id', '', true)"))


def downgrade() -> None:
    conn = op.get_bind()
    for tenant_id in conn.execute(sa.text("SELECT id FROM tenants")).scalars().all():
        conn.execute(sa.text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)})
        conn.execute(
            sa.text("DELETE FROM role_permissions WHERE permission_code = 'targets.manage'")
        )
    conn.execute(sa.text("SELECT set_config('app.tenant_id', '', true)"))
    op.execute("DELETE FROM permissions WHERE code = 'targets.manage'")
    disable_tenant_rls("targets")
    op.drop_table("targets")
