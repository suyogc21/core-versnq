"""One-click Gmail connect (docs/plans/mailbox-oauth-plan.md; approved by Suyog Dec 5).

- mailboxes.auth: password (today) or google (later microsoft); mailboxes.oauth_refresh_enc:
  the encrypted refresh token (access tokens are short-lived and kept only in memory).
- google_oauth_accounts (platform, no tenant): each Google account that ever connected, kept
  after disconnecting, because Google's 100-user cap for unverified apps counts that way.

Revision ID: 0059
Revises: 0058
Create Date: 2026-12-05
"""

import sqlalchemy as sa
from alembic import op

revision = "0059"
down_revision = "0058"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "mailboxes", sa.Column("auth", sa.String(10), nullable=False, server_default="password")
    )
    op.add_column("mailboxes", sa.Column("oauth_refresh_enc", sa.Text))
    op.create_check_constraint(
        "auth_valid", "mailboxes", "auth IN ('password', 'google', 'microsoft')"
    )
    op.create_table(
        "google_oauth_accounts",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("google_sub", sa.String(64), nullable=False, unique=True),
        sa.Column("first_tenant_id", sa.Uuid, sa.ForeignKey("tenants.id", ondelete="SET NULL")),
        sa.Column(
            "first_connected_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_table("google_oauth_accounts")
    op.drop_constraint("auth_valid", "mailboxes", type_="check")
    op.drop_column("mailboxes", "oauth_refresh_enc")
    op.drop_column("mailboxes", "auth")
