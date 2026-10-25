"""public job listings as a free requirement source (adapter public_site, provider scrapling)

Revision ID: 0030
Revises: 0029
Create Date: 2026-10-25

Rollback: sources with the new kind must be removed or switched to a paid adapter first, or the
narrower constraints below refuse the rollback. Nothing else changes.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_ADAPTERS = "('email_inbox', 'dice', 'indeed', 'linkedin')"
NEW_ADAPTERS = "('email_inbox', 'dice', 'indeed', 'linkedin', 'public_site')"
OLD_PROVIDERS = "('imap', 'apify', 'theirstack')"
NEW_PROVIDERS = "('imap', 'apify', 'theirstack', 'scrapling')"


def upgrade() -> None:
    op.drop_constraint("ck_sources_source_adapter", "sources", type_="check")
    op.create_check_constraint("ck_sources_source_adapter", "sources", f"adapter IN {NEW_ADAPTERS}")
    op.drop_constraint("ck_sources_source_provider", "sources", type_="check")
    op.create_check_constraint(
        "ck_sources_source_provider", "sources", f"provider IN {NEW_PROVIDERS}"
    )


def downgrade() -> None:
    op.drop_constraint("ck_sources_source_provider", "sources", type_="check")
    op.create_check_constraint(
        "ck_sources_source_provider", "sources", f"provider IN {OLD_PROVIDERS}"
    )
    op.drop_constraint("ck_sources_source_adapter", "sources", type_="check")
    op.create_check_constraint("ck_sources_source_adapter", "sources", f"adapter IN {OLD_ADAPTERS}")
