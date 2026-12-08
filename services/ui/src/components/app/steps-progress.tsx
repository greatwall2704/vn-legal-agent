"use client";

import { Check, Circle, LoaderCircle, Minus, X } from "lucide-react";
import { BUOC_PHAN_TICH, BUOC_TEN, BUOC_THU_TU, formatGiay } from "@/lib/labels";
import type { BuocState } from "@/lib/turn";
import type { BuocId } from "@/lib/types";
import { cn } from "@/lib/utils";

/** The pipeline steps; each step shows ✓ when done, plus its time. `data-status` is the contract with the tests. */
export function StepsProgress({ buoc, coPhanTich }: { buoc: Record<BuocId, BuocState>; coPhanTich: boolean }) {
  return (
    <ol className="flex flex-col gap-1.5 text-sm">
      {BUOC_THU_TU.filter((id) => coPhanTich || !BUOC_PHAN_TICH.has(id)).map((id) => {
        const { trang_thai: trangThai, ms } = buoc[id];
        const status = trangThai ?? "cho";
        return (
          <li
            key={id}
            data-testid={`buoc-${id}`}
            data-status={status}
            className={cn(
              "flex items-center gap-2",
              status === "cho" && "text-muted-foreground",
              status === "bo_qua" && "text-muted-foreground",
              status === "loi" && "text-destructive",
            )}
          >
            <BieuTuongBuoc trangThai={trangThai} />
            <span>{BUOC_TEN[id]}</span>
            {trangThai === "bo_qua" && <span className="text-xs">(bỏ qua)</span>}
            {trangThai === "loi" && <span className="text-xs">(lỗi)</span>}
            {ms !== null && <span className="text-xs text-muted-foreground tabular-nums">{formatGiay(ms)}</span>}
          </li>
        );
      })}
    </ol>
  );
}

function BieuTuongBuoc({ trangThai }: { trangThai: BuocState["trang_thai"] }) {
  if (trangThai === "bat_dau") return <LoaderCircle className="size-4 animate-spin text-primary" aria-label="đang chạy" />;
  if (trangThai === "xong") return <Check className="size-4 text-emerald-600" aria-label="xong" />;
  if (trangThai === "bo_qua") return <Minus className="size-4" aria-label="bỏ qua" />;
  if (trangThai === "loi") return <X className="size-4" aria-label="lỗi" />;
  return <Circle className="size-4" aria-label="chưa chạy" />;
}
