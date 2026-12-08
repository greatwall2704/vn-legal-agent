// The display model of ONE question, shared by the currently streaming question and a question reviewed from history.
// Every function here is pure (does not touch the DOM or the network).
import { BUOC_THU_TU } from "@/lib/labels";
import type {
  AskEvent,
  BuocId,
  BuocTrangThai,
  ChiTiet,
  DieuItem,
  KiemTraTrichDan,
  LamLaiEvent,
  LanHoiPublic,
  LoiInfo,
  PhanTich,
  Segment,
  ThuModelEvent,
} from "@/lib/types";

export interface BuocState {
  trang_thai: BuocTrangThai | null;
  ms: number | null;
}

export interface TurnView {
  /** Question id (lan_hoi). Null until the `lan_hoi` event is received. */
  id: string | null;
  /** Sequence number of the turn in the conversation (from 1). Null until `lan_hoi` is received. */
  thuTu: number | null;
  /** Conversation id. Null until `lan_hoi` is received. */
  hoiThoaiId: string | null;
  cauHoi: string;
  buoc: Record<BuocId, BuocState>;
  /** Whether the turn has the analysis steps (false for turns saved before the analysis stage). */
  coPhanTich: boolean;
  /** Result of the analysis stage; null if not available. */
  phanTich: PhanTich | null;
  doan: Segment[];
  dieu: DieuItem[];
  nguong: number | null;
  diemCaoNhat: number | null;
  cauHoiVietLai: string | null;
  modelVietLai: string | null;
  vietLaiLoi: string | null;
  /** The question actually used to search for Điều (Articles) when a follow-up turn was rewritten (only available after the turn ends). */
  truyVanTim: string | null;
  modelSoan: string | null;
  lanThu: ThuModelEvent[];
  kiemTra: KiemTraTrichDan | null;
  /** Null while running. */
  trangThai: string | null;
  dung: boolean;
  canhBao: boolean;
  canhBaoText: string | null;
  luuY: string | null;
  loi: LoiInfo | null;
  tongMs: number | null;
  /** Whether a rewrite happened because the previous model was cut off midway (only on the streaming turn). */
  lamLai: LamLaiEvent | null;
}

export function emptyTurn(cauHoi: string): TurnView {
  return {
    id: null,
    thuTu: null,
    hoiThoaiId: null,
    cauHoi,
    buoc: {
      hieu_cau_hoi: { trang_thai: null, ms: null },
      tim_dieu: { trang_thai: null, ms: null },
      trich_du_kien: { trang_thai: null, ms: null },
      xac_dinh_van_de: { trang_thai: null, ms: null },
      tim_bo_sung: { trang_thai: null, ms: null },
      soan: { trang_thai: null, ms: null },
    },
    coPhanTich: true,
    phanTich: null,
    doan: [],
    dieu: [],
    nguong: null,
    diemCaoNhat: null,
    cauHoiVietLai: null,
    modelVietLai: null,
    vietLaiLoi: null,
    truyVanTim: null,
    modelSoan: null,
    lanThu: [],
    kiemTra: null,
    trangThai: null,
    dung: false,
    canhBao: false,
    canhBaoText: null,
    luuY: null,
    loi: null,
    tongMs: null,
    lamLai: null,
  };
}

/** Append text to the last segment if it is also text, so the answer is not split into thousands of segments. */
function noiChu(doan: Segment[], text: string): Segment[] {
  const cuoi = doan[doan.length - 1];
  if (cuoi && cuoi.loai === "chu") {
    return [...doan.slice(0, -1), { loai: "chu", text: cuoi.text + text }];
  }
  return [...doan, { loai: "chu", text }];
}

/** Apply one SSE event of `POST /ask` to the turn being displayed. */
export function applyEvent(turn: TurnView, ev: AskEvent): TurnView {
  switch (ev.event) {
    case "lan_hoi":
      return {
        ...turn,
        id: ev.data.id,
        cauHoi: ev.data.cau_hoi,
        thuTu: ev.data.thu_tu,
        hoiThoaiId: ev.data.hoi_thoai_id,
      };
    case "buoc":
      return {
        ...turn,
        buoc: { ...turn.buoc, [ev.data.buoc]: { trang_thai: ev.data.trang_thai, ms: ev.data.ms } },
      };
    case "phan_tich":
      return { ...turn, phanTich: ev.data };
    case "thu_model":
      return { ...turn, lanThu: [...turn.lanThu, ev.data] };
    case "lam_lai":
      // The previous model was cut off midway: drop the unfinished text and the "đã trích" marks, the new model rewrites from the start
      return {
        ...turn,
        doan: [],
        dieu: turn.dieu.map((d) => ({ ...d, da_trich: false })),
        lamLai: ev.data,
      };
    case "viet_lai":
      return {
        ...turn,
        cauHoiVietLai: ev.data.cau_hoi_viet_lai,
        modelVietLai: ev.data.model,
        vietLaiLoi: ev.data.loi,
      };
    case "dieu":
      return {
        ...turn,
        dieu: ev.data.danh_sach,
        nguong: ev.data.nguong,
        diemCaoNhat: ev.data.diem_cao_nhat,
      };
    case "chu":
      return { ...turn, doan: noiChu(turn.doan, ev.data.text) };
    case "trich_dan": {
      const daTrich = new Set(ev.data.refs.map((r) => r.dieu_khoan_id));
      return {
        ...turn,
        doan: [...turn.doan, { loai: "trich_dan", refs: ev.data.refs, van_xuoi: ev.data.van_xuoi }],
        dieu: turn.dieu.map((d) => (daTrich.has(d.dieu_khoan_id) ? { ...d, da_trich: true } : d)),
      };
    }
    case "canh_bao":
      return { ...turn, doan: [...turn.doan, { loai: "canh_bao" }] };
    case "loi":
      return { ...turn, loi: ev.data };
    case "ket_thuc": {
      const d = ev.data;
      const ct = d.chi_tiet;
      return {
        ...turn,
        id: d.lan_hoi_id,
        trangThai: d.trang_thai,
        dung: false,
        canhBao: d.canh_bao_trich_dan,
        canhBaoText: d.canh_bao_text,
        luuY: d.luu_y,
        kiemTra: ct.kiem_tra_trich_dan,
        dieu: ct.dieu,
        nguong: ct.nguong,
        diemCaoNhat: ct.diem_cao_nhat,
        cauHoiVietLai: ct.cau_hoi_viet_lai,
        modelVietLai: ct.model_viet_lai,
        vietLaiLoi: ct.viet_lai_loi,
        truyVanTim: ct.truy_van_tim ?? null,
        modelSoan: ct.model_soan,
        lanThu: ct.lan_thu_model,
        loi: ct.loi ?? turn.loi,
        tongMs: ct.thoi_gian_ms.tong ?? null,
        phanTich: ct.phan_tich ?? null,
        buoc: gopThoiGian(turn.buoc, ct.thoi_gian_ms),
      };
    }
  }
}

function gopThoiGian(buoc: TurnView["buoc"], thoiGian: ChiTiet["thoi_gian_ms"]): TurnView["buoc"] {
  const ket: TurnView["buoc"] = { ...buoc };
  for (const id of BUOC_THU_TU) {
    ket[id] = { ...buoc[id], ms: thoiGian[id] ?? buoc[id].ms };
  }
  return ket;
}

/** Derive the per-step status of a saved question, from the technical details and the question's status. */
function buocTuLanHoi(lan: LanHoiPublic): TurnView["buoc"] {
  const ct = lan.chi_tiet ?? {};
  const ms = ct.thoi_gian_ms ?? {};
  const hieu = ms.hieu_cau_hoi ?? null;
  const tim = ms.tim_dieu ?? null;
  const soan = ms.soan ?? null;
  const dieu = ct.dieu ?? [];
  // Turns saved before the analysis stage have no trang_thai_buoc: their analysis steps stay null and are hidden
  const trangThaiBuoc = ct.trang_thai_buoc;
  const buocPhanTich = (id: "trich_du_kien" | "xac_dinh_van_de" | "tim_bo_sung") => ({
    ms: ms[id] ?? null,
    trang_thai: (trangThaiBuoc?.[id] as BuocTrangThai | undefined) ?? null,
  });
  return {
    hieu_cau_hoi: {
      ms: hieu,
      trang_thai: hieu === null ? null : ct.viet_lai_loi ? "bo_qua" : "xong",
    },
    tim_dieu: {
      ms: tim,
      trang_thai: tim === null ? null : dieu.length === 0 && lan.trang_thai === "loi" ? "loi" : "xong",
    },
    trich_du_kien: buocPhanTich("trich_du_kien"),
    xac_dinh_van_de: buocPhanTich("xac_dinh_van_de"),
    tim_bo_sung: buocPhanTich("tim_bo_sung"),
    soan: {
      ms: soan,
      trang_thai:
        lan.trang_thai === "khong_can_cu"
          ? "bo_qua"
          : soan === null
            ? null
            : lan.trang_thai === "xong"
              ? "xong"
              : "loi",
    },
  };
}

/** Build a display turn from a saved turn (`GET /history/{hoi_thoai_id}`). */
export function turnTuLanHoi(lan: LanHoiPublic): TurnView {
  // An unfinished turn (running in another tab, or the api died midway) has an empty chi_tiet: every field has a default.
  const ct = lan.chi_tiet ?? {};
  const lanThu = ct.lan_thu_model ?? [];
  return {
    id: lan.id,
    thuTu: lan.thu_tu,
    hoiThoaiId: null,
    cauHoi: lan.cau_hoi,
    buoc: buocTuLanHoi(lan),
    coPhanTich: ct.trang_thai_buoc !== undefined,
    phanTich: ct.phan_tich ?? null,
    doan: lan.tra_loi_doan ?? [],
    dieu: ct.dieu ?? [],
    nguong: ct.nguong ?? null,
    diemCaoNhat: ct.diem_cao_nhat ?? null,
    cauHoiVietLai: ct.cau_hoi_viet_lai ?? null,
    modelVietLai: ct.model_viet_lai ?? null,
    vietLaiLoi: ct.viet_lai_loi ?? null,
    truyVanTim: ct.truy_van_tim ?? null,
    modelSoan: lan.model_soan ?? null,
    lanThu,
    kiemTra: ct.kiem_tra_trich_dan ?? null,
    trangThai: lan.trang_thai,
    dung: lan.trang_thai === "da_dung",
    canhBao: lan.canh_bao_trich_dan ?? false,
    canhBaoText: lan.canh_bao_text ?? null,
    luuY: lan.luu_y ?? null,
    loi: ct.loi ?? null,
    tongMs: ct.thoi_gian_ms?.tong ?? null,
    lamLai: lamLaiTuLanThu(lanThu),
  };
}

/** Saved question: if there is a 'loi_giua_chung' drafting turn and a model later wrote successfully, it counts as rewritten. */
function lamLaiTuLanThu(lanThu: ThuModelEvent[]): LamLaiEvent | null {
  const soan = lanThu.filter((a) => a.buoc === "soan");
  const dut = soan.findLastIndex((a) => a.ket_qua === "loi_giua_chung");
  if (dut < 0) return null;
  const sau = soan.slice(dut + 1).find((a) => a.ket_qua === "thanh_cong");
  return sau ? { tu_model: soan[dut].model, model: sau.model } : null;
}
