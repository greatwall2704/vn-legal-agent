"""Ledger step value `phan_tich` (case-analysis agent): widens the nhat_ky_buoc_chk check on nhat_ky_goi_llm.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-08

No data change: existing rows already satisfy the wider check.
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Each statement is a separate element, executed one statement at a time (same style as 0002).
STATEMENTS: list[str] = [
    "ALTER TABLE nhat_ky_goi_llm DROP CONSTRAINT nhat_ky_buoc_chk",
    """ALTER TABLE nhat_ky_goi_llm ADD CONSTRAINT nhat_ky_buoc_chk
  CHECK (buoc IN ('viet_lai','soan','khac','phan_tich'))""",
]


def upgrade() -> None:
    for sql in STATEMENTS:
        op.execute(sql)


def downgrade() -> None:
    # Fails while 'phan_tich' rows exist: the quota log is not deleted to make the downgrade pass
    op.execute("ALTER TABLE nhat_ky_goi_llm DROP CONSTRAINT nhat_ky_buoc_chk")
    op.execute("""ALTER TABLE nhat_ky_goi_llm ADD CONSTRAINT nhat_ky_buoc_chk
  CHECK (buoc IN ('viet_lai','soan','khac'))""")
