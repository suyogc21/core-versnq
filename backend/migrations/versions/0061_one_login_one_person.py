"""One login is one person (Suyog, Dec 11): one web session and one phone-app session per user.

user_sessions.kind: web or app (the Android app's user agent has VersnqCoreApp/).
user_sessions.revoked_reason: "replaced" when a sign-in on another device ended it, so the old
device is told why instead of being treated as a stolen token.

Revision ID: 0061
Revises: 0060
Create Date: 2026-12-11
"""

import sqlalchemy as sa
from alembic import op

revision = "0061"
down_revision = "0060"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "user_sessions", sa.Column("kind", sa.String(10), nullable=False, server_default="web")
    )
    op.add_column("user_sessions", sa.Column("revoked_reason", sa.String(20)))
    op.execute("UPDATE user_sessions SET kind = 'app' WHERE user_agent LIKE '%VersnqCoreApp/%'")
    op.create_check_constraint("kind_valid", "user_sessions", "kind IN ('web', 'app')")


def downgrade() -> None:
    op.drop_constraint("kind_valid", "user_sessions", type_="check")
    op.drop_column("user_sessions", "revoked_reason")
    op.drop_column("user_sessions", "kind")
