// Vietnamese labels for steps, statuses, model trial results and durations.
// The browser only translates codes returned by the api. Raw citation codes are never displayed.
import type { BuocId } from "@/lib/types";

export const BUOC_THU_TU: BuocId[] = [
  "hieu_cau_hoi",
  "tim_dieu",
  "trich_du_kien",
  "xac_dinh_van_de",
  "tim_bo_sung",
  "soan",
];

/** Steps added by the analysis stage: shown only for turns that have them (`TurnView.coPhanTich`). */
export const BUOC_PHAN_TICH: ReadonlySet<BuocId> = new Set<BuocId>(["trich_du_kien", "xac_dinh_van_de", "tim_bo_sung"]);

export const BUOC_TEN: Record<BuocId, string> = {
  hieu_cau_hoi: "Hiểu câu hỏi",
  tim_dieu: "Tìm Điều luật",
  trich_du_kien: "Trích dữ kiện",
  xac_dinh_van_de: "Xác định vấn đề",
  tim_bo_sung: "Tìm bổ sung",
  soan: "Phân tích và kết luận",
};

/** Names of the model attempts (`thu_model.buoc`), which can be more than the steps above. */
export const BUOC_THU_TEN: Record<string, string> = {
  viet_lai: "Viết lại",
  soan: "Soạn câu trả lời",
  phan_tich: "Phân tích",
  khac: "Khác",
};

const KET_QUA_THU: Record<string, string> = {
  thanh_cong: "thành công",
  loi_503: "model quá tải (503)",
  loi_429_phut: "vượt giới hạn trong một phút (429)",
  loi_429_ngay: "hết lượt trong ngày (429)",
  loi_429_khac: "lỗi 429",
  loi_khac: "lỗi khác",
  loi_giua_chung: "gián đoạn giữa chừng",
  bi_huy: "bị hủy",
  bo_qua_het_ngay: "bỏ qua, đã hết lượt trong ngày",
  bo_qua_du_rpm: "bỏ qua, đang đủ lượt trong một phút",
};

const TRANG_THAI_MUC: Record<string, string> = {
  xong: "Đã trả lời",
  het_luot: "Hết lượt",
  da_dung: "Đã dừng",
  khong_can_cu: "Không có căn cứ",
  loi: "Lỗi",
};

/** Lawyer disclaimer, used when no copy from the api has been received yet. Matches the `LUU_Y_LUAT_SU` constant in the api. */
export const LUU_Y_MAC_DINH = "Thông tin chỉ mang tính tham khảo, không thay thế tư vấn luật sư.";

const VN_TZ = "Asia/Ho_Chi_Minh";

export function tenKetQuaThu(ketQua: string): string {
  return KET_QUA_THU[ketQua] ?? "không rõ";
}

export function tenTrangThaiMuc(trangThai: string): string {
  return TRANG_THAI_MUC[trangThai] ?? "không rõ";
}

/** Vietnam time in the form `dd/MM HH:mm`. */
export function gioVietNam(iso: string): string {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: VN_TZ,
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(iso));
  const lay = (loai: string) => parts.find((p) => p.type === loai)?.value ?? "";
  return `${lay("day")}/${lay("month")} ${lay("hour")}:${lay("minute")}`;
}

/** Step duration, e.g. `1,9 s`. Returns `—` when not available yet. */
export function formatGiay(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "—";
  return `${(ms / 1000).toFixed(1).replace(".", ",")} s`;
}
