"""Store a generated SHA-256 ETag on photo so 304 checks skip reading the blob

Revision ID: 0011
Revises: 0010
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"


def upgrade() -> None:
    op.add_column(
        "photo",
        sa.Column(
            "etag",
            sa.Text(),
            sa.Computed("substring(encode(sha256(content), 'hex') from 1 for 32)", persisted=True),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("photo", "etag")
