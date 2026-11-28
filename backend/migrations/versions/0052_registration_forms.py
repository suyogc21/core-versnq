"""CR-04 registration form (docs/plans/zoc-cr-03-04-plan.md; approved by Suyog Nov 28, with
Decision log #47 replacing #33).

- registration_templates: what a customer is asked after a sale (fields, documents to upload),
  per sales role.
- registrations: one link per sale; token hashed (lookup) and encrypted (copy again); expires,
  works once.
- Permission registrations.manage (Owner, Admin); activity types registration_sent and
  registration_submitted.

Revision ID: 0052
Revises: 0051
Create Date: 2026-11-28
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from migrations.helpers import disable_tenant_rls, enable_tenant_rls

revision = "0052"
down_revision = "0051"
branch_labels = None
depends_on = None

PERMISSIONS = [("registrations.manage", "crm", "Set up registration forms")]
GRANTS = {"admin": ["registrations.manage"]}
SYSTEM_TYPES = [
    ("registration_sent", "Registration form sent", "clipboard-list"),
    ("registration_submitted", "Registration form submitted", "clipboard-check"),
]


def _ts() -> list:
    now = sa.func.now()
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=now, nullable=False),
    ]


def _same_tenant(col: str, ref: str, name: str, ondelete: str | None = None):
    return sa.ForeignKeyConstraint(
        ["tenant_id", col], [f"{ref}.tenant_id", f"{ref}.id"], name=name, ondelete=ondelete
    )


def upgrade() -> None:
    op.create_table(
        "registration_templates",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("role_ids", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("fields", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("requirement_ids", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("intro", sa.Text),
        sa.Column("valid_days", sa.Integer, nullable=False, server_default="7"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("position", sa.Integer, nullable=False),
        *_ts(),
        sa.UniqueConstraint("tenant_id", "id", name="uq_registration_templates_tenant_id_id"),
        sa.CheckConstraint("valid_days BETWEEN 1 AND 60", name="valid_days_range"),
    )
    enable_tenant_rls("registration_templates")
    op.create_table(
        "registrations",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("tenant_id", sa.Uuid, sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("template_id", sa.Uuid, nullable=False),
        sa.Column("lead_id", sa.Uuid, nullable=False),
        sa.Column("deal_id", sa.Uuid),
        sa.Column("customer_id", sa.Uuid),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("token_enc", sa.Text, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(9), nullable=False, server_default="sent"),
        sa.Column("sent_by_user_id", sa.Uuid),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("answers", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("uploads", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("submitted_ip", sa.String(64)),
        *_ts(),
        sa.UniqueConstraint("tenant_id", "id", name="uq_registrations_tenant_id_id"),
        _same_tenant("lead_id", "leads", "fk_registrations_lead_same_tenant", "CASCADE"),
        _same_tenant("deal_id", "deals", "fk_registrations_deal_same_tenant", "CASCADE"),
        _same_tenant(
            "template_id", "registration_templates", "fk_registrations_template_same_tenant"
        ),
        sa.CheckConstraint(
            "status IN ('sent', 'submitted', 'cancelled', 'expired')", name="status_valid"
        ),
    )
    op.create_index("ix_registrations_lead_id", "registrations", ["lead_id"])
    enable_tenant_rls("registrations")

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
    op.execute("DELETE FROM permissions WHERE code = 'registrations.manage'")
    disable_tenant_rls("registrations")
    op.drop_table("registrations")
    disable_tenant_rls("registration_templates")
    op.drop_table("registration_templates")
