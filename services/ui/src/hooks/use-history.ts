"use client";

import { useCallback, useState } from "react";
import type { HistoryDetail, HistoryGroup, HistoryResponse } from "@/lib/types";

export type KetQuaTaiMuc =
  | { ok: true; data: HistoryDetail }
  | { ok: false; loi: string; khongTonTai: boolean };

/** Load one conversation by id. */
export async function taiMuc(id: string): Promise<KetQuaTaiMuc> {
  try {
    const res = await fetch(`/api/history/${id}`, { cache: "no-store" });
    if (res.status === 404) return { ok: false, loi: "Không tìm thấy cuộc hội thoại.", khongTonTai: true };
    if (!res.ok) return { ok: false, loi: "Không tải được mục này, thử tải lại trang.", khongTonTai: false };
    return { ok: true, data: (await res.json()) as HistoryDetail };
  } catch {
    return { ok: false, loi: "Không kết nối được máy chủ, thử tải lại trang.", khongTonTai: false };
  }
}

/** History list grouped by day. Keeps the old list if the next load fails. */
export function useHistoryList() {
  const [nhom, setNhom] = useState<HistoryGroup[]>([]);

  const reload = useCallback(async () => {
    try {
      const res = await fetch("/api/history", { cache: "no-store" });
      if (!res.ok) return;
      const data = (await res.json()) as HistoryResponse;
      setNhom(data.nhom);
    } catch {
      // Temporary network loss: keep the list currently shown
    }
  }, []);

  return { nhom, reload };
}
