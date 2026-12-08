// Data types matching the SSE event table of `POST /ask` and the JSON of the read endpoints (api Task 7–8).
// The browser never receives a raw `N…` code in the chat (see the plan, Global Constraints).

export type BuocId = "hieu_cau_hoi" | "tim_dieu" | "trich_du_kien" | "xac_dinh_van_de" | "tim_bo_sung" | "soan";
export type BuocTrangThai = "bat_dau" | "xong" | "bo_qua" | "loi";

export interface BuocEvent {
  buoc: BuocId;
  trang_thai: BuocTrangThai;
  ms: number | null;
}

export interface LanHoiEvent {
  id: string;
  cau_hoi: string;
  hoi_thoai_id: string;
  thu_tu: number;
}

export interface VietLaiEvent {
  cau_hoi_viet_lai: string | null;
  model: string | null;
  loi: string | null;
}

/** Result of the analysis stage (`phan_tich` event; also `ChiTiet.phan_tich`). */
export interface PhanTich {
  du_kien: string[] | null;
  van_de: string[];
  thieu_du_kien: string[];
  truy_van_bo_sung: string | null;
  model_du_kien?: string | null;
  model_van_de?: string | null;
}

export interface ThuModelEvent {
  /** Usually a BuocId, plus `viet_lai`, `soan`, `phan_tich`; see `BUOC_THU_TEN`. */
  buoc: string;
  model: string;
  ket_qua: string;
  ms: number;
}

export interface ChuEvent {
  text: string;
}

/** Public form of a citation (`CodeRef.to_public`): no raw code. */
export interface TrichDanRef {
  nhan: string;
  nhan_ngan: string;
  /** Abbreviated document name ("TTLT 01/2016"); null for a Law. Older turns in history do not have this field. */
  ten_viet_tat?: string | null;
  dieu_khoan_id: string | null;
  khoan: string | null;
  diem: string | null;
}

export interface TrichDanEvent {
  refs: TrichDanRef[];
  van_xuoi: boolean;
}

export interface DieuItem {
  dieu_khoan_id: string;
  nhan: string;
  tieu_de: string;
  tinh_trang: string;
  diem_rerank: number | null;
  diem_tim: number | null;
  da_trich: boolean;
}

export interface DieuEvent {
  danh_sach: DieuItem[];
  nguong: number;
  diem_cao_nhat: number | null;
}

export interface LoiInfo {
  loai: string;
  thong_bao: string;
  dat_lai_luc: string | null;
}

export interface KiemTraTrichDan {
  hop_le: number;
  tong: number;
  bi_loai: string[];
}

export interface ChiTiet {
  cau_hoi_viet_lai: string | null;
  viet_lai_loi: string | null;
  /** The question actually used to search for Điều (only on a follow-up turn when a rewrite error occurred). */
  truy_van_tim?: string | null;
  nguong: number;
  diem_cao_nhat: number | null;
  lan_thu_model: ThuModelEvent[];
  model_viet_lai: string | null;
  model_soan: string | null;
  thoi_gian_ms: Record<string, number | null>;
  kiem_tra_trich_dan: KiemTraTrichDan;
  dieu: DieuItem[];
  /** Null or absent for turns saved before the analysis stage. */
  phan_tich?: PhanTich | null;
  /** `xong` / `bo_qua` / `loi` per analysis step; absent for turns saved before the analysis stage. */
  trang_thai_buoc?: Record<string, string>;
  /** Only present when the question hit an error (het_luot, loi, ...). */
  loi?: LoiInfo;
}

export interface KetThucEvent {
  lan_hoi_id: string;
  trang_thai: string;
  canh_bao_trich_dan: boolean;
  canh_bao_text: string | null;
  luu_y: string;
  kiem_tra: { hop_le: number; tong: number };
  chi_tiet: ChiTiet;
}

/** Model `tu_model` was cut off midway; `model` rewrites the answer from the start. */
export interface LamLaiEvent {
  tu_model: string;
  model: string;
}

/** SSE event table of `POST /ask`: event name -> data. */
export interface AskEventMap {
  lan_hoi: LanHoiEvent;
  buoc: BuocEvent;
  thu_model: ThuModelEvent;
  lam_lai: LamLaiEvent;
  viet_lai: VietLaiEvent;
  phan_tich: PhanTich;
  dieu: DieuEvent;
  chu: ChuEvent;
  trich_dan: TrichDanEvent;
  canh_bao: Record<string, never>;
  loi: LoiInfo;
  ket_thuc: KetThucEvent;
}

export type AskEventName = keyof AskEventMap;

export type AskEvent = {
  [K in AskEventName]: { event: K; data: AskEventMap[K] };
}[AskEventName];

/** A saved answer segment (`tra_loi_doan` of one question). */
export type Segment =
  | { loai: "chu"; text: string }
  | { loai: "trich_dan"; refs: TrichDanRef[]; van_xuoi: boolean }
  | { loai: "canh_bao" };

/** Item in a history group (`GET /history`): one conversation. */
export interface HistoryItem {
  id: string;
  tieu_de: string;
  so_luot: number;
  trang_thai: string;
  dang_chay: boolean;
  cap_nhat_luc: string;
}

export interface HistoryGroup {
  nhan: string;
  muc: HistoryItem[];
}

export interface HistoryResponse {
  nhom: HistoryGroup[];
}

export interface LanHoiPublic {
  id: string;
  cau_hoi: string;
  thu_tu: number;
  tao_luc: string;
  trang_thai: string;
  loai_loi: string | null;
  canh_bao_trich_dan: boolean;
  canh_bao_text: string | null;
  tra_loi_doan: Segment[];
  luu_y: string;
  model_soan: string | null;
  /** An unfinished turn (still running, or the api died midway) may be `{}`: every field is optional. */
  chi_tiet: Partial<ChiTiet>;
}

/** `GET /history/{hoi_thoai_id}`: the turns in `thu_tu` order. */
export interface HistoryDetail {
  id: string;
  tieu_de: string;
  luot: LanHoiPublic[];
}

/** `GET /articles/{id}`: verbatim text of one Điều, without the raw nguon_url. */
export interface Article {
  dieu_khoan_id: string;
  nhan: string;
  ten_van_ban: string;
  so_hieu: string;
  dieu_so: number | null;
  tieu_de: string | null;
  noi_dung: string;
  cau_truc: unknown;
  tinh_trang: string;
  tinh_trang_hien_thi: string;
  ghi_chu_hieu_luc: string | null;
  tinh_trang_van_ban: string | null;
  link_vbpl: string | null;
}

/** `GET /quota`. The fields follow `counter.summary` in the api. */
export interface QuotaSummary {
  soan: { con_lai: number; tong: number };
  viet_lai: { con_lai: number; tong: number };
  dat_lai_luc: string;
  dat_lai_luc_hien_thi: string;
  models: Array<{
    model: string;
    rpd: number;
    da_dung: number;
    con_lai: number;
    het_ngay: boolean;
    rpm: number;
    dung_60s: number;
  }>;
}

/** `GET /meta`. */
export interface Meta {
  mo_ta_du_lieu: string;
  cau_hoi_mau: string[];
}
