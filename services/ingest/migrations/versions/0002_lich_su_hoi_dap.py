"""Q&A history (lan_hoi) and LLM call log (nhat_ky_goi_llm).

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-28

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Each statement (CREATE TABLE / CREATE INDEX) is a separate element, executed one statement at a time.
STATEMENTS: list[str] = [
    """CREATE TABLE lan_hoi (
  id uuid PRIMARY KEY,
  cau_hoi text NOT NULL,                       -- NFC, stripped
  cau_hoi_chuan_hoa text NOT NULL,             -- grouping key (normalize_question)
  tao_luc timestamptz NOT NULL DEFAULT now(),
  xong_luc timestamptz,                        -- NULL = still running or interrupted
  trang_thai text NOT NULL,
  loai_loi text,                               -- het_luot_ngay|qua_tai|gioi_han_phut|embedder|cau_hinh|loi_giua_chung|gian_doan|khac
  canh_bao_trich_dan boolean NOT NULL DEFAULT false,
  tra_loi text NOT NULL DEFAULT '',            -- filtered text (visible_text), including the note to consult a lawyer
  tra_loi_doan jsonb NOT NULL DEFAULT '[]',    -- passages sent out (to redraw clickable citations)
  tra_loi_goc text NOT NULL DEFAULT '',        -- raw model output (contains N… codes), NOT returned through the API
  model_soan text,
  chi_tiet jsonb NOT NULL DEFAULT '{}',
  CONSTRAINT lan_hoi_trang_thai_chk CHECK (trang_thai IN ('xong','het_luot','da_dung','khong_can_cu','loi')),
  CONSTRAINT lan_hoi_chuan_hoa_chk CHECK (cau_hoi_chuan_hoa <> '')
)""",
    "CREATE INDEX lan_hoi_chuan_hoa_idx ON lan_hoi (cau_hoi_chuan_hoa, tao_luc DESC)",
    "CREATE INDEX lan_hoi_tao_luc_idx ON lan_hoi (tao_luc DESC)",
    """CREATE TABLE nhat_ky_goi_llm (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  provider text NOT NULL, model text NOT NULL,
  buoc text NOT NULL, nguon text NOT NULL,
  lan_hoi_id uuid REFERENCES lan_hoi(id) ON DELETE SET NULL,   -- deleting history does NOT delete the log
  bat_dau_luc timestamptz NOT NULL,
  ngay_quota date NOT NULL,                    -- America/Los_Angeles date when the call started
  ket_thuc_luc timestamptz,
  ket_qua text NOT NULL DEFAULT 'dang_goi',
  ma_http int, quota_id text, thong_diep_loi text, thoi_gian_ms int,
  CONSTRAINT nhat_ky_ket_qua_chk CHECK (ket_qua IN ('dang_goi','thanh_cong','loi_503','loi_429_phut',
    'loi_429_ngay','loi_429_khac','loi_khac','loi_giua_chung','bi_huy')),
  CONSTRAINT nhat_ky_buoc_chk CHECK (buoc IN ('viet_lai','soan','khac')),
  CONSTRAINT nhat_ky_nguon_chk CHECK (nguon IN ('web','cli'))
)""",
    "CREATE INDEX nhat_ky_model_ngay_idx ON nhat_ky_goi_llm (model, ngay_quota)",
    "CREATE INDEX nhat_ky_model_bat_dau_idx ON nhat_ky_goi_llm (model, bat_dau_luc DESC)",
]


def upgrade() -> None:
    for sql in STATEMENTS:
        op.execute(sql)


def downgrade() -> None:
    # Referencing table (nhat_ky_goi_llm) is dropped first, then the base table (lan_hoi)
    op.execute("DROP TABLE nhat_ky_goi_llm")
    op.execute("DROP TABLE lan_hoi")
