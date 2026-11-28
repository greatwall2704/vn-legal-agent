"""Conversation (hoi_thoai): groups questions (lan_hoi) into conversations with multiple turns.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-28

Existing data: each cau_hoi_chuan_hoa group becomes one conversation; thu_tu is numbered by tao_luc.
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Each statement is a separate element, executed one statement at a time (same style as 0002).
STATEMENTS: list[str] = [
    """CREATE TABLE hoi_thoai (
  id uuid PRIMARY KEY,
  tieu_de text NOT NULL,                       -- first question of the conversation
  tao_luc timestamptz NOT NULL DEFAULT now(),
  cap_nhat_luc timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT hoi_thoai_tieu_de_chk CHECK (tieu_de <> '')
)""",
    "ALTER TABLE lan_hoi ADD COLUMN hoi_thoai_id uuid",
    "ALTER TABLE lan_hoi ADD COLUMN thu_tu int",
    # Migrate existing data: one cau_hoi_chuan_hoa group = one conversation
    """CREATE TEMP TABLE _nhom AS
SELECT cau_hoi_chuan_hoa, gen_random_uuid() AS id,
       (array_agg(cau_hoi ORDER BY tao_luc ASC))[1] AS tieu_de,
       min(tao_luc) AS tao_luc, max(tao_luc) AS cap_nhat_luc
FROM lan_hoi GROUP BY cau_hoi_chuan_hoa""",
    """INSERT INTO hoi_thoai (id, tieu_de, tao_luc, cap_nhat_luc)
SELECT id, tieu_de, tao_luc, cap_nhat_luc FROM _nhom""",
    """UPDATE lan_hoi l SET hoi_thoai_id = n.id
FROM _nhom n WHERE n.cau_hoi_chuan_hoa = l.cau_hoi_chuan_hoa""",
    """UPDATE lan_hoi l SET thu_tu = x.rn FROM (
  SELECT id, row_number() OVER (PARTITION BY hoi_thoai_id ORDER BY tao_luc, id) AS rn
  FROM lan_hoi
) x WHERE x.id = l.id""",
    "DROP TABLE _nhom",
    # Constraints added after the data is in place
    "ALTER TABLE lan_hoi ALTER COLUMN hoi_thoai_id SET NOT NULL",
    "ALTER TABLE lan_hoi ALTER COLUMN thu_tu SET NOT NULL",
    """ALTER TABLE lan_hoi ADD CONSTRAINT lan_hoi_hoi_thoai_fk
  FOREIGN KEY (hoi_thoai_id) REFERENCES hoi_thoai(id) ON DELETE CASCADE""",
    """ALTER TABLE lan_hoi ADD CONSTRAINT lan_hoi_hoi_thoai_thu_tu_key
  UNIQUE (hoi_thoai_id, thu_tu)""",
    "CREATE INDEX hoi_thoai_cap_nhat_idx ON hoi_thoai (cap_nhat_luc DESC)",
]


def upgrade() -> None:
    for sql in STATEMENTS:
        op.execute(sql)


def downgrade() -> None:
    # Drop the constraints and columns of lan_hoi first, then drop the hoi_thoai table
    op.execute("ALTER TABLE lan_hoi DROP CONSTRAINT lan_hoi_hoi_thoai_thu_tu_key")
    op.execute("ALTER TABLE lan_hoi DROP CONSTRAINT lan_hoi_hoi_thoai_fk")
    op.execute("ALTER TABLE lan_hoi DROP COLUMN thu_tu")
    op.execute("ALTER TABLE lan_hoi DROP COLUMN hoi_thoai_id")
    op.execute("DROP TABLE hoi_thoai")
