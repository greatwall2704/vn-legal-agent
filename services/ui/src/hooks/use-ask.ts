"use client";

import { createParser } from "eventsource-parser";
import { useCallback, useRef, useState } from "react";
import type { AskEvent, AskEventName, LanHoiEvent, LoiInfo } from "@/lib/types";
import { applyEvent, emptyTurn, type TurnView } from "@/lib/turn";

export interface AskCallbacks {
  /** Called as soon as `lan_hoi` arrives, before the stream finishes. */
  onLanHoi: (ev: LanHoiEvent) => void;
  /** Called when the stream ends (done, stopped, or error). `id` is null if `lan_hoi` has not arrived. */
  onKetThuc: (info: { id: string | null; dung: boolean }) => void;
}

const TEN_SU_KIEN: ReadonlySet<string> = new Set<AskEventName>([
  "lan_hoi",
  "buoc",
  "thu_model",
  "lam_lai",
  "viet_lai",
  "phan_tich",
  "dieu",
  "chu",
  "trich_dan",
  "canh_bao",
  "loi",
  "ket_thuc",
]);

const LOI_MAT_KET_NOI: LoiInfo = {
  loai: "mat_ket_noi",
  thong_bao: "Mất kết nối giữa chừng. Lần hỏi đã được lưu, đang tải lại lịch sử.",
  dat_lai_luc: null,
};

async function loiTuHttp(res: Response): Promise<LoiInfo> {
  let thongBao = "Không gửi được câu hỏi, thử lại sau.";
  if (res.status === 422) {
    thongBao = "Câu hỏi trống hoặc quá dài (tối đa 2000 ký tự).";
  } else if (res.status === 404) {
    thongBao = "Không tìm thấy cuộc hội thoại.";
  } else {
    try {
      const body = (await res.json()) as { thong_bao?: unknown };
      if (typeof body.thong_bao === "string") thongBao = body.thong_bao;
    } catch {
      // Response is not JSON: keep the generic message
    }
  }
  return { loai: "http", thong_bao: thongBao, dat_lai_luc: null };
}

/**
 * Asks via `POST /api/ask` and reads the SSE stream event by event.
 * The Stop button calls `stop()`, which cancels the fetch. The browser disconnects, and the api saves the question itself with status `da_dung`.
 */
export function useAsk() {
  const [turn, setTurn] = useState<TurnView | null>(null);
  const [running, setRunning] = useState(false);
  const controllerRef = useRef<AbortController | null>(null);

  const start = useCallback(async (cauHoi: string, hoiThoaiId: string | null, callbacks: AskCallbacks) => {
    if (controllerRef.current) return;
    const controller = new AbortController();
    controllerRef.current = controller;
    let current = emptyTurn(cauHoi);
    let idLanHoi: string | null = null;
    let ketThuc = false;
    setTurn(current);
    setRunning(true);

    try {
      const res = await fetch("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ cau_hoi: cauHoi, hoi_thoai_id: hoiThoaiId }),
        signal: controller.signal,
      });

      if (!res.ok || !res.body) {
        current = { ...current, loi: await loiTuHttp(res) };
      } else {
        const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
        const parser = createParser({
          onEvent: (ev) => {
            const ten = ev.event ?? "message";
            if (!TEN_SU_KIEN.has(ten)) return;
            let ev2: AskEvent;
            try {
              ev2 = { event: ten, data: JSON.parse(ev.data) } as AskEvent;
            } catch {
              return; // Malformed event data: ignore it, do not crash the question turn
            }
            if (ev2.event === "lan_hoi") {
              idLanHoi = ev2.data.id;
              callbacks.onLanHoi(ev2.data);
            }
            if (ev2.event === "ket_thuc") ketThuc = true;
            current = applyEvent(current, ev2);
            setTurn(current);
          },
        });
        for (;;) {
          const { value, done } = await reader.read();
          if (done) break;
          parser.feed(value);
        }
        if (!ketThuc && !current.loi) {
          current = { ...current, loi: LOI_MAT_KET_NOI };
        }
      }
    } catch {
      if (controller.signal.aborted) {
        current = { ...current, dung: true, trangThai: "da_dung", loi: null };
      } else {
        current = { ...current, loi: LOI_MAT_KET_NOI };
      }
    } finally {
      controllerRef.current = null;
      setRunning(false);
      setTurn(current);
      callbacks.onKetThuc({ id: idLanHoi, dung: current.dung });
    }
  }, []);

  const stop = useCallback(() => {
    controllerRef.current?.abort();
  }, []);

  const clear = useCallback(() => {
    if (!controllerRef.current) setTurn(null);
  }, []);

  return { turn, running, start, stop, clear };
}
