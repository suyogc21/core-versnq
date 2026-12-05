"""CR-09 reminders carry their own payment link (docs/plans/zoc-cr-09-reminder-link-plan.md;
approved by Suyog Dec 5).

tenant_settings.money_reminder_links: before a payment reminder goes, Core makes (or reuses) a
payment link for the instalment, on invoices paid by link with a gateway connected. On by
default; a company that only takes bank transfers turns it off.

Revision ID: 0056
Revises: 0055
Create Date: 2026-12-05
"""

import sqlalchemy as sa
from alembic import op

revision = "0056"
down_revision = "0055"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "tenant_settings",
        sa.Column("money_reminder_links", sa.Boolean, nullable=False, server_default="true"),
    )


def downgrade() -> None:
    op.drop_column("tenant_settings", "money_reminder_links")
