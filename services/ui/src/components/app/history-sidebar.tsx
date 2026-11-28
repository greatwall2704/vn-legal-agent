"use client";

import { LoaderCircle, PanelLeftClose, PanelLeftOpen, Plus, Trash2 } from "lucide-react";
import { useLayoutEffect, useState } from "react";
import { useChat } from "@/components/app/chat-provider";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import type { HistoryItem } from "@/lib/types";
import { cn } from "@/lib/utils";

interface XoaDang {
  id: string;
  soLuot: number;
}

/** Left history column. Can be collapsed with the ☰ button; each item is one grouped conversation. */
export function HistorySidebar() {
  const { nhom, dangXemId, moHoiThoai, moiCauHoi, xoaHoiThoai } = useChat();
  const [thuGon, setThuGon] = useState(false);
  const [xoaDang, setXoaDang] = useState<XoaDang | null>(null);

  // The resize animation is only enabled after the automatic collapse on page load, so the page does not "jump" when opened
  const [coHieuUng, setCoHieuUng] = useState(false);

  // Windows narrower than 1024px collapse the column, wider ones open it. Applied on page load
  // and whenever the window is resized across the 1024px breakpoint (not only on page load).
  useLayoutEffect(() => {
    const mq = window.matchMedia("(max-width: 1023px)");
    setThuGon(mq.matches);
    const doiMoc = (e: MediaQueryListEvent) => setThuGon(e.matches);
    mq.addEventListener("change", doiMoc);
    const raf = requestAnimationFrame(() => setCoHieuUng(true));
    return () => {
      mq.removeEventListener("change", doiMoc);
      cancelAnimationFrame(raf);
    };
  }, []);

  function moMucVaThuGon(id: string) {
    moHoiThoai(id);
    // Below 768px the history column overlays the chat, so it is tucked away after a selection
    if (window.matchMedia("(max-width: 767px)").matches) setThuGon(true);
  }

  // Placeholder box in the flex row: below 768px it is always only as wide as the icon strip,
  // and the real column is absolutely positioned inside it, so when opened it overlays the chat instead of squeezing it.
  return (
    <div
      className={cn(
        "relative shrink-0",
        coHieuUng && "transition-[width] duration-200",
        thuGon ? "w-14" : "w-14 md:w-60 xl:w-[clamp(15rem,16vw,20rem)]",
      )}
    >
    <aside
      className={cn(
        "absolute inset-y-0 left-0 z-20 flex min-h-0 flex-col border-r bg-sidebar",
        coHieuUng && "transition-[width] duration-200",
        thuGon ? "w-14" : "w-[min(18rem,85vw)] shadow-xl md:w-60 md:shadow-none xl:w-[clamp(15rem,16vw,20rem)]",
      )}
    >
      <div className={cn("flex items-center gap-1 p-2", thuGon ? "flex-col" : "justify-between")}>
        <Button
          variant="ghost"
          size="icon"
          data-testid="thu-gon-lich-su"
          aria-label={thuGon ? "Mở cột lịch sử" : "Thu gọn cột lịch sử"}
          onClick={() => setThuGon((v) => !v)}
        >
          {thuGon ? <PanelLeftOpen /> : <PanelLeftClose />}
        </Button>
        <Button
          data-testid="cau-hoi-moi"
          variant={thuGon ? "ghost" : "outline"}
          size={thuGon ? "icon" : "default"}
          aria-label="Câu hỏi mới"
          onClick={moiCauHoi}
        >
          <Plus />
          {!thuGon && "Câu hỏi mới"}
        </Button>
      </div>

      {!thuGon && (
        <div className="min-h-0 flex-1 overflow-y-auto">
          <div className="flex flex-col gap-3 p-2 pt-0">
            {nhom.length === 0 && (
              <p className="px-2 py-4 text-sm text-muted-foreground">Chưa có câu hỏi nào.</p>
            )}
            {nhom.map((g) => (
              <div key={g.nhan} className="flex flex-col gap-0.5">
                <p className="px-2 pb-1 text-[0.6875rem] font-semibold tracking-wide text-muted-foreground uppercase">
                  {g.nhan}
                </p>
                {g.muc.map((m) => (
                  <MucRow
                    key={m.id}
                    muc={m}
                    dangXem={m.id === dangXemId}
                    onMo={() => moMucVaThuGon(m.id)}
                    onXoa={() => setXoaDang({ id: m.id, soLuot: m.so_luot })}
                  />
                ))}
              </div>
            ))}
          </div>
        </div>
      )}

      <AlertDialog open={xoaDang !== null} onOpenChange={(open) => !open && setXoaDang(null)}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Xóa cuộc hội thoại?</AlertDialogTitle>
            <AlertDialogDescription>
              {`Xóa cuộc hội thoại này và ${xoaDang?.soLuot ?? 0} lượt hỏi?`}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Hủy</AlertDialogCancel>
            <AlertDialogAction
              data-testid="xac-nhan-xoa"
              variant="destructive"
              onClick={() => {
                if (xoaDang) void xoaHoiThoai(xoaDang.id);
                setXoaDang(null);
              }}
            >
              Xóa
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </aside>
    </div>
  );
}

function MucRow({
  muc,
  dangXem,
  onMo,
  onXoa,
}: {
  muc: HistoryItem;
  dangXem: boolean;
  onMo: () => void;
  onXoa: () => void;
}) {
  return (
    <div
      className={cn(
        "group flex items-center gap-1 rounded-md pr-1 hover:bg-sidebar-accent",
        dangXem && "bg-sidebar-accent font-medium",
      )}
    >
      <button
        type="button"
        data-testid="lich-su-muc"
        data-so-luot={muc.so_luot}
        data-trang-thai={muc.trang_thai}
        title={muc.tieu_de}
        onClick={onMo}
        className="flex min-w-0 flex-1 cursor-pointer items-center gap-2 px-2 py-1.5 text-left text-sm"
      >
        <span className="min-w-0 flex-1 truncate">{muc.tieu_de}</span>
        {muc.dang_chay && <LoaderCircle className="size-3.5 shrink-0 animate-spin text-primary" aria-label="đang trả lời" />}
      </button>
      <Button
        variant="ghost"
        size="icon-xs"
        data-testid="xoa-muc"
        aria-label="Xóa cuộc hội thoại này"
        disabled={muc.dang_chay}
        onClick={onXoa}
        className="opacity-40 group-hover:opacity-100"
      >
        <Trash2 />
      </Button>
    </div>
  );
}
