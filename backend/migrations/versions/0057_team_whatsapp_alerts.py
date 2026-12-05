"""CR-08 WhatsApp alerts to reps and managers (docs/plans/zoc-cr-08-whatsapp-alerts-plan.md;
approved by Suyog Dec 5).

- notifications.whatsapp_at / whatsapp_status / whatsapp_error: an alert goes to the person's
  WhatsApp once; the result (sent, failed, quiet, capped, summary, skipped) is kept for admins.
- users.whatsapp_alerts: each person's own switch (on by default).
The company's choices (on/off, kinds, quiet hours, template) live in tenant_settings.whatsapp.

Revision ID: 0057
Revises: 0056
Create Date: 2026-12-05
"""

import sqlalchemy as sa
from alembic import op

revision = "0057"
down_revision = "0056"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("notifications", sa.Column("whatsapp_at", sa.DateTime(timezone=True)))
    op.add_column("notifications", sa.Column("whatsapp_status", sa.String(8)))
    op.add_column("notifications", sa.Column("whatsapp_error", sa.String(300)))
    op.add_column(
        "users",
        sa.Column("whatsapp_alerts", sa.Boolean, nullable=False, server_default="true"),
    )


def downgrade() -> None:
    op.drop_column("users", "whatsapp_alerts")
    op.drop_column("notifications", "whatsapp_error")
    op.drop_column("notifications", "whatsapp_status")
    op.drop_column("notifications", "whatsapp_at")
