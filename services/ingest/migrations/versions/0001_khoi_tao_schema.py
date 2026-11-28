"""Initial schema: van_ban, dieu_khoan, chunk, quan_he_van_ban.

Revision ID: 0001
Revises:
Create Date: 2026-11-27

"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Each statement (CREATE TABLE / CREATE INDEX) is a separate element, executed one statement at a time.
STATEMENTS: list[str] = [
    """CREATE TABLE van_ban (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  vbpl_id text NOT NULL UNIQUE,              -- vbpl.vn id (number or UUID)
  so_hieu text, ten text, ten_ngan text, loai text, loai_goc text, co_quan_ban_hanh text,
  ngay_ban_hanh date, ngay_hieu_luc date, ngay_het_hieu_luc date,
  tinh_trang text NOT NULL DEFAULT 'chua_xac_dinh',
  tinh_trang_goc text,                        -- 'CHL','HHL1P'... or a dataset label
  nguon_metadata text NOT NULL,               -- 'vbpl' | 'hf_dataset'
  trong_pham_vi boolean NOT NULL DEFAULT false,
  linh_vuc text[] NOT NULL DEFAULT '{}',
  nguon_url text, raw_path text, raw_sha256 text, loi_mo_dau text,
  vbpl_cap_nhat_luc timestamp, crawl_luc timestamptz,
  cap_nhat_luc timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT van_ban_tinh_trang_chk CHECK (tinh_trang IN ('con_hieu_luc','het_hieu_luc','het_hieu_luc_mot_phan',
    'chua_co_hieu_luc','ngung_hieu_luc','ngung_hieu_luc_mot_phan','khong_con_phu_hop','chua_xac_dinh','khac')),
  CONSTRAINT van_ban_nguon_chk CHECK (nguon_metadata IN ('vbpl','hf_dataset'))
)""",
    # NOT unique: document numbers can repeat across issuing agencies
    "CREATE INDEX van_ban_so_hieu_idx ON van_ban (so_hieu)",
    "CREATE INDEX van_ban_linh_vuc_idx ON van_ban USING gin (linh_vuc)",
    """CREATE TABLE dieu_khoan (                     -- ONE row = ONE Điều
  id uuid PRIMARY KEY,
  van_ban_id bigint NOT NULL REFERENCES van_ban(id) ON DELETE CASCADE,
  thu_tu int NOT NULL, phan text, chuong text, muc text,
  dieu_so text NOT NULL, lan_xuat_hien smallint NOT NULL DEFAULT 1,
  dieu_tieu_de text NOT NULL DEFAULT '',
  noi_dung text NOT NULL,                     -- verbatim full Điều; the first line is the heading
  cau_truc jsonb NOT NULL,                    -- {"mo_dau":[...],"khoan":[{"so","prov_id","noi_dung","diem":[...]}]}
  trich_dan text NOT NULL, vbpl_prov_id text, co_bang boolean NOT NULL DEFAULT false,
  tinh_trang text NOT NULL, tinh_trang_nguon text NOT NULL, ghi_chu_hieu_luc text,
  noi_dung_sha256 text NOT NULL, cap_nhat_luc timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT dieu_khoan_vi_tri_uq UNIQUE (van_ban_id, dieu_so, lan_xuat_hien),
  CONSTRAINT dieu_khoan_tinh_trang_chk CHECK (tinh_trang IN ('con_hieu_luc','het_hieu_luc','da_sua_doi','ngung_hieu_luc','chua_co_hieu_luc','chua_xac_dinh')),
  CONSTRAINT dieu_khoan_tt_nguon_chk CHECK (tinh_trang_nguon IN ('theo_van_ban','thu_cong','trong_van_ban'))
)""",
    "CREATE INDEX dieu_khoan_van_ban_thu_tu_idx ON dieu_khoan (van_ban_id, thu_tu)",
    """CREATE TABLE chunk (                          -- retrieval unit; Qdrant point id = chunk.id
  id uuid PRIMARY KEY,
  dieu_khoan_id uuid NOT NULL REFERENCES dieu_khoan(id) ON DELETE CASCADE,
  van_ban_id bigint NOT NULL REFERENCES van_ban(id) ON DELETE CASCADE,
  vi_tri smallint NOT NULL,                   -- 0 = whole Điều / preamble; i = the i-th Khoản (clause)
  khoan_so text, thu_tu int NOT NULL, noi_dung text NOT NULL, trich_dan text NOT NULL,
  so_token_uoc_tinh int NOT NULL, noi_dung_sha256 text NOT NULL,
  cap_nhat_luc timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT chunk_vi_tri_uq UNIQUE (dieu_khoan_id, vi_tri)
)""",
    "CREATE INDEX chunk_van_ban_idx ON chunk (van_ban_id, thu_tu)",
    """CREATE TABLE quan_he_van_ban (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  nguon_id bigint NOT NULL REFERENCES van_ban(id) ON DELETE CASCADE,   -- affecting document
  dich_id bigint NOT NULL REFERENCES van_ban(id) ON DELETE CASCADE,    -- affected document
  loai text NOT NULL, nhan_goc text[] NOT NULL DEFAULT '{}',
  pham_vi text, ngay_hieu_luc date,
  nguon_du_lieu text NOT NULL,                -- 'hf_relationships' | 'thu_cong'
  da_xac_minh boolean NOT NULL DEFAULT false, ghi_chu text,
  cap_nhat_luc timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT quan_he_uq UNIQUE (nguon_id, dich_id, loai, nguon_du_lieu),
  CONSTRAINT quan_he_khac_nhau_chk CHECK (nguon_id <> dich_id),
  CONSTRAINT quan_he_nguon_chk CHECK (nguon_du_lieu IN ('hf_relationships','thu_cong'))
)""",
    "CREATE INDEX quan_he_dich_idx ON quan_he_van_ban (dich_id, loai)",
    "CREATE INDEX quan_he_nguon_idx ON quan_he_van_ban (nguon_id, loai)",
]


def upgrade() -> None:
    for sql in STATEMENTS:
        op.execute(sql)


def downgrade() -> None:
    # Drop in foreign-key dependency order: referencing tables first, then the base table
    op.execute("DROP TABLE quan_he_van_ban")
    op.execute("DROP TABLE chunk")
    op.execute("DROP TABLE dieu_khoan")
    op.execute("DROP TABLE van_ban")
