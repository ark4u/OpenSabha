"""Indexes for the read API's lookups: a Ministry's Questions by Session, and Bills
by Ministry, by Person in charge and by date

Revision ID: 0010
Revises: 0009
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade() -> None:
    op.create_index(
        "question_ministry_session", "question", ["lok_sabha", "ministry_id", "session", sa.text("answer_date DESC")]
    )
    op.create_index("bill_ministry", "bill", ["ministry_id"])
    op.create_index("bill_in_charge_person", "bill", ["in_charge_person_id"])
    op.create_index("bill_introduced_date", "bill", ["introduced_date"])
    op.create_index("bill_passed_lok_sabha_date", "bill", ["passed_lok_sabha_date"])


def downgrade() -> None:
    op.drop_index("bill_passed_lok_sabha_date", "bill")
    op.drop_index("bill_introduced_date", "bill")
    op.drop_index("bill_in_charge_person", "bill")
    op.drop_index("bill_ministry", "bill")
    op.drop_index("question_ministry_session", "question")
