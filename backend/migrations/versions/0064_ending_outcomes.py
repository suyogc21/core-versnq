"""Call outcomes that end the conversation ask for no follow-up (Suyog, Dec 12).

Data only (no schema change): in every company's Call activity type, the outcomes
"Not interested" and "Wrong number" get no_follow_up = true, as new companies get them.
A company that renamed or removed them keeps its own list; it can tick others in Settings.

Revision ID: 0064
Revises: 0063
Create Date: 2026-12-12
"""

import sqlalchemy as sa
from alembic import op

revision = "0064"
down_revision = "0063"
branch_labels = None
depends_on = None

_SET = """
UPDATE activity_types SET fields = (
  SELECT jsonb_agg(
    CASE WHEN f->>'key' = 'disposition' THEN jsonb_set(f, '{options}', (
      SELECT jsonb_agg(
        CASE WHEN o->>'value' IN ('not_interested', 'wrong_number')
             THEN o || '{"no_follow_up": true}'::jsonb ELSE o END)
      FROM jsonb_array_elements(f->'options') o))
    ELSE f END)
  FROM jsonb_array_elements(fields) f)
WHERE key = 'call' AND jsonb_array_length(fields) > 0
"""

_UNSET = """
UPDATE activity_types SET fields = (
  SELECT jsonb_agg(
    CASE WHEN f->>'key' = 'disposition' THEN jsonb_set(f, '{options}', (
      SELECT jsonb_agg(o - 'no_follow_up') FROM jsonb_array_elements(f->'options') o))
    ELSE f END)
  FROM jsonb_array_elements(fields) f)
WHERE key = 'call' AND jsonb_array_length(fields) > 0
"""


def _each_company(sql: str) -> None:
    """activity_types is under row-level security (forced): one company at a time."""
    conn = op.get_bind()
    for tenant_id in conn.execute(sa.text("SELECT id FROM tenants")).scalars().all():
        conn.execute(sa.text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)})
        conn.execute(sa.text(sql))
    conn.execute(sa.text("SELECT set_config('app.tenant_id', '', true)"))


def upgrade() -> None:
    _each_company(_SET)


def downgrade() -> None:
    _each_company(_UNSET)
