"""users: session_version, so logout, password change and reset end every older session

Revision ID: 0032
Revises: 0031
Create Date: 2026-11-02

Rollback: drops the column. Tokens still carry their `sv` claim, which is then ignored.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("session_version", sa.Integer(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("users", "session_version")
