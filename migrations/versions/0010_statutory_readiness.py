"""Statutory readiness fields on the company profile.

Additive. ``tax_policy_ref`` names the accountant-approved tax policy (for example the advisor's
memo reference); ``cutover_date`` is the first business date recorded in MASARA OS. Neither value
is invented here: both stay empty until the founders enter them, and production invoice issuing
is refused until they do (see backend/billing.py ``statutory_gate``).
"""

from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009"


def has_column(table, column):
    return bool(op.get_bind().execute(
        sa.text("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=:t AND column_name=:c"),
        {"t": table, "c": column},
    ).scalar())


def upgrade():
    if not has_column("company_profile", "tax_policy_ref"):
        op.add_column("company_profile", sa.Column("tax_policy_ref", sa.String(200), nullable=False, server_default=""))
    if not has_column("company_profile", "cutover_date"):
        op.add_column("company_profile", sa.Column("cutover_date", sa.Date, nullable=True))


def downgrade():
    op.drop_column("company_profile", "cutover_date")
    op.drop_column("company_profile", "tax_policy_ref")
