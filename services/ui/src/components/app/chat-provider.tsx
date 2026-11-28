"use client";

import { usePathname } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useAsk } from "@/hooks/use-ask";
import { taiMuc, useHistoryList } from "@/hooks/use-history";
import { turnTuLanHoi, type TurnView } from "@/lib/turn";
import type { HistoryDetail, HistoryGroup } from "@/lib/types";

/** The Điều (Article) shown in the details column. `khoan` and `diem` highlight the exact Khoản (Clause) and Điểm (Point) cited. */
export interface CiteRef {
  dieuKhoanId: string;
  khoan: string | null;
  diem: string | null;
}

interface DetailState {
  hoiThoaiId: string;
  data: HistoryDetail | null;
  loi: string | null;
  /** True only when the api returns 404 (the conversation was deleted), not for a network error or 5xx. */
  khongTonTai: boolean;
}

interface ChonState {
  /** Conversation id at the time of selection. When the conversation changes, the old selection is no longer valid. */
  key: string;
  luotId: string;
}

interface CiteState {
  key: string;
  luotId: string;
  ref: CiteRef;
}

export interface ChatContextValue {
  /** Conversation id in the URL `/hoi-thoai/[id]`, null on the empty page. */
  dangXemId: string | null;
  nhom: HistoryGroup[];
  running: boolean;
  /** Displayed turns, oldest → newest, including the one currently streaming. */
  luot: TurnView[];
  /** Id of the selected turn (null while the streaming turn has no id yet). */
  luotChonId: string | null;
  /** Selected turn, shown in the technical details column. Null when there are no turns. */
  turn: TurnView | null;
  dangTaiMuc: boolean;
  loiMuc: string | null;
  /** Incremented after each question finishes or is stopped, so the quota bar reloads. */
  quotaTick: number;
  trichDanChon: CiteRef | null;
  hoi: (cauHoi: string) => void;
  dungLai: () => void;
  chonLuot: (id: string) => void;
  /** `luotId`: the turn containing the citation (if clicked from the chat panel). Without it, attached to the selected turn. */
  chonTrichDan: (ref: CiteRef, luotId?: string) => void;
  /** Whether the "Chi tiết kỹ thuật" slide-over drawer is open (screens narrower than 1280px). */
  chiTietMo: boolean;
  /** Whether the "Chi tiết kỹ thuật" column is hidden (screens 1280px and up). Remembered in localStorage. */
  chiTietAn: boolean;
  /** Show/hide the details column: on wide screens show/hide the column, on narrow screens open/close the drawer. */
  batTatChiTiet: () => void;
  dongChiTiet: () => void;
  moHoiThoai: (id: string) => void;
  moiCauHoi: () => void;
  xoaHoiThoai: (id: string) => Promise<void>;
}

const ChatContext = createContext<ChatContextValue | null>(null);

const KHOA_AN_CHI_TIET = "an-chi-tiet-ky-thuat";

/** Screens from 1280px (Tailwind's `xl` breakpoint): the details column is a fixed column, not a slide-over drawer. */
function laManRong(): boolean {
  return window.matchMedia("(min-width: 1280px)").matches;
}

/** Conversation id from the path `/hoi-thoai/<uuid>`, or null if the path does not match. */
export function hoiThoaiIdTuDuongDan(path: string): string | null {
  const m = /^\/hoi-thoai\/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\/?$/i.exec(path);
  return m ? m[1] : null;
}

function cho(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/**
 * State for the whole page, placed in the `(chat)` group layout so it is not lost when the URL changes.
 * The URL is changed with `window.history` (not `router.push`) so the running stream is not remounted.
 */
export function ChatProvider({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  // The provider manages the URL itself through window.history. usePathname does not update after replaceState,
  // so it is only used for the initial value (identical between server and client).
  const [dangXemId, setDangXemId] = useState<string | null>(() => hoiThoaiIdTuDuongDan(pathname));
  const { nhom, reload: taiLaiDanhSach } = useHistoryList();
  const { turn: liveTurn, running, start, stop, clear } = useAsk();

  const [detailState, setDetailState] = useState<DetailState | null>(null);
  const [chonState, setChonState] = useState<ChonState | null>(null);
  const [citeState, setCiteState] = useState<CiteState | null>(null);
  /** The conversation the streaming turn was sent to (null = new conversation). Needed because `lan_hoi` arrives later. */
  const [dichHoi, setDichHoi] = useState<string | null>(null);
  const [quotaTick, setQuotaTick] = useState(0);
  const [chiTietMo, datChiTietMo] = useState(false);
  const [chiTietAn, datChiTietAnState] = useState(false);

  // Read the saved hide-column choice (after mounting, so it does not differ from the pre-rendered HTML)
  useEffect(() => {
    try {
      if (localStorage.getItem(KHOA_AN_CHI_TIET) === "1") datChiTietAnState(true);
    } catch {
      // localStorage may be blocked: fall back to the default, which shows the column
    }
  }, []);

  const datChiTietAn = useCallback((an: boolean) => {
    datChiTietAnState(an);
    try {
      localStorage.setItem(KHOA_AN_CHI_TIET, an ? "1" : "0");
    } catch {
      // ignore: this is only a convenience memory
    }
  }, []);

  const batTatChiTiet = useCallback(() => {
    if (laManRong()) datChiTietAn(!chiTietAn);
    else datChiTietMo((v) => !v);
  }, [chiTietAn, datChiTietAn]);

  const dongChiTiet = useCallback(() => {
    if (laManRong()) datChiTietAn(true);
    else datChiTietMo(false);
  }, [datChiTietAn]);

  // Refs to read the latest values inside effects and callbacks without creating dependency loops.
  const dangXemIdRef = useRef<string | null>(dangXemId);
  const liveRef = useRef<TurnView | null>(liveTurn);
  const detailRef = useRef<DetailState | null>(detailState);

  useEffect(() => {
    dangXemIdRef.current = dangXemId;
  }, [dangXemId]);

  useEffect(() => {
    liveRef.current = liveTurn;
  }, [liveTurn]);

  useEffect(() => {
    detailRef.current = detailState;
  }, [detailState]);

  useEffect(() => {
    void taiLaiDanhSach();
  }, [taiLaiDanhSach]);

  // Browser Back/Forward buttons: re-sync the conversation id from the URL.
  useEffect(() => {
    const onPop = () => setDangXemId(hoiThoaiIdTuDuongDan(window.location.pathname));
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  /**
   * Load a conversation. `giuCu`: when loading fails (not a 404), keep the existing data instead of overwriting it with the error.
   * Returns true if the new data has been put into state.
   */
  const napHoiThoai = useCallback(async (id: string, giuCu = false): Promise<boolean> => {
    const r = await taiMuc(id);
    // Store by id, so a late result from another conversation does not overwrite the one being viewed.
    if (r.ok) {
      setDetailState({ hoiThoaiId: id, data: r.data, loi: null, khongTonTai: false });
      return true;
    }
    const cu = detailRef.current;
    if (giuCu && !r.khongTonTai && cu?.hoiThoaiId === id && cu.data !== null) return false;
    setDetailState({ hoiThoaiId: id, data: null, loi: r.loi, khongTonTai: r.khongTonTai });
    return false;
  }, []);

  // Open the right conversation on page load (F5) or when switching conversations. Always load if the cached detail
  // does not match the conversation being viewed (even if that conversation has a streaming turn: the live turn replaces the saved copy when merged).
  useEffect(() => {
    if (dangXemId === null) return;
    if (detailRef.current?.hoiThoaiId === dangXemId) return;
    void napHoiThoai(dangXemId);
  }, [dangXemId, napHoiThoai]);

  /**
   * Change the URL and the id of the conversation being viewed. "them" (push) creates a browser history entry (so Back works), "thay" (replace) does not.
   * router.push is not used to avoid a remount, and because Next does not keep up with the replaceState calls we make.
   */
  const dieuHuong = useCallback((id: string | null, kieu: "them" | "thay") => {
    const url = id === null ? "/" : `/hoi-thoai/${id}`;
    if (kieu === "them") {
      window.history.pushState(null, "", url);
    } else {
      window.history.replaceState(window.history.state, "", url);
    }
    setDangXemId(id);
  }, []);

  const moHoiThoai = useCallback(
    (id: string) => {
      dieuHuong(id, "them");
    },
    [dieuHuong],
  );

  const moiCauHoi = useCallback(() => {
    clear();
    dieuHuong(null, "them");
  }, [clear, dieuHuong]);

  const detailKhop = detailState !== null && detailState.hoiThoaiId === dangXemId ? detailState : null;

  // The streaming turn is shown in the conversation being viewed (or on the empty page when there is no id yet)
  const liveHienThi =
    liveTurn !== null && (liveTurn.hoiThoaiId ?? dichHoi) === dangXemId;

  // Saved turns; the streaming turn replaces the saved one with the same id (placeholder), or is appended at the end if there is none
  // A saved placeholder has an empty chi_tiet, so it is not built through turnTuLanHoi: the live turn replaces it in place.
  const daLuu = detailKhop?.data?.luot ?? [];
  const live = liveHienThi ? liveTurn : null;
  let luot: TurnView[];
  if (live !== null && live.id !== null && daLuu.some((l) => l.id === live.id)) {
    luot = daLuu.map((l) => (l.id === live.id ? live : turnTuLanHoi(l)));
  } else {
    luot = daLuu.map(turnTuLanHoi);
    if (live !== null) luot.push(live);
  }

  const khoaCuoc = dangXemId ?? "";
  const cuoi = luot.length > 0 ? luot[luot.length - 1] : null;
  const turnChon: TurnView | null =
    (chonState !== null && chonState.key === khoaCuoc
      ? luot.find((t) => t.id === chonState.luotId)
      : undefined) ?? cuoi;
  const luotChonId = turnChon?.id ?? null;

  const dangTaiMuc = dangXemId !== null && !liveHienThi && detailKhop === null;

  const trichDanChon =
    citeState !== null && citeState.key === khoaCuoc && citeState.luotId === (luotChonId ?? "")
      ? citeState.ref
      : null;

  const hoi = useCallback(
    (cauHoi: string) => {
      const q = cauHoi.trim();
      if (!q || running) return;
      // The conversation being viewed does not exist (404): the question opens a new conversation
      const det = detailRef.current;
      if (dangXemIdRef.current !== null && det?.hoiThoaiId === dangXemIdRef.current && det.khongTonTai) {
        dieuHuong(null, "thay");
        dangXemIdRef.current = null;
      }
      const dich = dangXemIdRef.current;
      let cuocId = dich;
      setDichHoi(dich);
      setChonState(null); // always select the new turn
      void start(q, dich, {
        onLanHoi: (ev) => {
          cuocId = ev.hoi_thoai_id;
          // Change the URL only if the user is still on the empty page; do not pull them out of another conversation they just opened
          if (dich === null && dangXemIdRef.current === null) dieuHuong(ev.hoi_thoai_id, "thay");
          // Every turn: the conversation jumps to the top of the list and shows the running state
          void taiLaiDanhSach();
        },
        onKetThuc: async ({ id, dung }) => {
          if (dung) await cho(1000); // Wait for the api to save the stopped question before reloading
          setQuotaTick((t) => t + 1);
          await taiLaiDanhSach();
          let daNap = true;
          if (id !== null && cuocId !== null) {
            if (dangXemIdRef.current === cuocId) {
              daNap = await napHoiThoai(cuocId, true);
            } else {
              // The user is somewhere else: drop the cached detail so the next visit loads a fresh copy
              const huy = cuocId;
              setDetailState((s) => (s?.hoiThoaiId === huy ? null : s));
            }
          }
          // If the error came before `lan_hoi` (id null) or the reload failed, keep the turn on screen so the answer is not lost
          if (id !== null && daNap) clear();
        },
      });
    },
    [running, start, clear, taiLaiDanhSach, napHoiThoai, dieuHuong],
  );

  const chonLuot = useCallback(
    (id: string) => {
      setChonState({ key: dangXemId ?? "", luotId: id });
    },
    [dangXemId],
  );

  const chonTrichDan = useCallback(
    (ref: CiteRef, luotId?: string) => {
      const id = luotId ?? luotChonId ?? "";
      if (luotId !== undefined) setChonState({ key: khoaCuoc, luotId });
      setCiteState({ key: khoaCuoc, luotId: id, ref });
      // Clicking a citation always shows the verbatim text: open the drawer (narrow screens) or show the column again (wide screens)
      if (laManRong()) datChiTietAn(false);
      else datChiTietMo(true);
    },
    [khoaCuoc, luotChonId, datChiTietAn],
  );

  const xoaHoiThoai = useCallback(
    async (id: string) => {
      const dangXem = id === dangXemId;
      try {
        const res = await fetch(`/api/history/${id}`, { method: "DELETE" });
        if (!res.ok) return;
      } catch {
        return;
      }
      if (dangXem) {
        clear();
        dieuHuong(null, "thay");
      }
      await taiLaiDanhSach();
    },
    [clear, dieuHuong, dangXemId, taiLaiDanhSach],
  );

  const value: ChatContextValue = {
    dangXemId,
    nhom,
    running,
    luot,
    luotChonId,
    turn: turnChon,
    dangTaiMuc,
    loiMuc: detailKhop?.loi ?? null,
    quotaTick,
    trichDanChon,
    hoi,
    dungLai: stop,
    chonLuot,
    chonTrichDan,
    chiTietMo,
    chiTietAn,
    batTatChiTiet,
    dongChiTiet,
    moHoiThoai,
    moiCauHoi,
    xoaHoiThoai,
  };

  return <ChatContext.Provider value={value}>{children}</ChatContext.Provider>;
}

export function useChat(): ChatContextValue {
  const ctx = useContext(ChatContext);
  if (ctx === null) throw new Error("useChat must be used inside ChatProvider");
  return ctx;
}
