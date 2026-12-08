"use client";

import { Check, X } from "lucide-react";
import type { ReactNode } from "react";
import { ArticleViewer } from "@/components/app/article-viewer";
import { useChat, type CiteRef } from "@/components/app/chat-provider";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import {
  BUOC_PHAN_TICH,
  BUOC_TEN,
  BUOC_THU_TEN,
  BUOC_THU_TU,
  formatGiay,
  tenKetQuaThu,
  tenTrangThaiMuc,
} from "@/lib/labels";
import type { TurnView } from "@/lib/turn";
import type { DieuItem } from "@/lib/types";

/** Right technical details column. This is a testing tool and will be turned off when published. */
export function TechPanel() {
  const { turn, trichDanChon, running, chonTrichDan, chiTietMo, chiTietAn, dongChiTiet } = useChat();

  // ≥1280px: a fixed column that scales with the screen width; shown/hidden with the button in the header or the X button.
  // <1280px: a slide-over drawer from the right, overlaying the chat, closed with the X button or by clicking outside.
  return (
    <>
      {chiTietMo && (
        <div
          aria-hidden
          className="fixed inset-x-0 top-12 bottom-0 z-30 bg-black/20 xl:hidden"
          onClick={dongChiTiet}
        />
      )}
    <aside
      data-testid="cot-chi-tiet"
      className={cn(
        "flex min-h-0 flex-col border-l bg-background",
        "fixed top-12 right-0 bottom-0 z-40 w-[min(28rem,100vw)] shadow-xl transition-transform duration-200",
        chiTietMo ? "translate-x-0" : "invisible translate-x-full",
        "xl:visible xl:static xl:z-auto xl:w-[clamp(22rem,26vw,32rem)] xl:shrink-0 xl:translate-x-0 xl:bg-muted/30 xl:shadow-none xl:transition-none",
        chiTietAn && "xl:hidden",
      )}
    >
      <div className="flex items-center justify-between border-b px-4 py-3 text-sm font-semibold">
        <span data-testid="chi-tiet-luot">
          {turn?.thuTu != null ? `Chi tiết kỹ thuật · Lượt ${turn.thuTu}` : "Chi tiết kỹ thuật"}
        </span>
        <Button
          variant="ghost"
          size="icon-sm"
          data-testid="dong-chi-tiet"
          aria-label="Đóng chi tiết kỹ thuật"
          onClick={dongChiTiet}
        >
          <X />
        </Button>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="flex flex-col gap-5 p-4">
          <Section titleText="Nguyên văn Điều">
            {trichDanChon ? (
              <ArticleViewer
                dieuKhoanId={trichDanChon.dieuKhoanId}
                highlight={{ khoan: trichDanChon.khoan, diem: trichDanChon.diem }}
              />
            ) : (
              <p className="text-sm text-muted-foreground">
                Bấm một trích dẫn trong câu trả lời hoặc một Điều bên dưới để xem nguyên văn.
              </p>
            )}
          </Section>

          {turn === null ? (
            <p className="text-sm text-muted-foreground">Chi tiết kỹ thuật sẽ hiện ở đây khi có câu trả lời.</p>
          ) : (
            <TurnDetail turn={turn} running={running} onChon={chonTrichDan} />
          )}
        </div>
      </div>
    </aside>
    </>
  );
}

function TurnDetail({
  turn,
  running,
  onChon,
}: {
  turn: TurnView;
  running: boolean;
  onChon: (ref: CiteRef) => void;
}) {
  return (
    <>
      {turn.trangThai !== null && (
        <p className="text-xs text-muted-foreground">Trạng thái: {tenTrangThaiMuc(turn.trangThai)}</p>
      )}

      <Section titleText="Câu hỏi đầy đủ (sau viết lại)">
        <div data-testid="chi-tiet-viet-lai" className="text-sm">
          {turn.cauHoiVietLai ?? (turn.vietLaiLoi ? turn.vietLaiLoi : running ? "Đang viết lại…" : "—")}
        </div>
        {turn.truyVanTim && (
          <div data-testid="chi-tiet-truy-van-tim" className="mt-1 text-xs text-muted-foreground">
            Câu dùng để tìm Điều: {turn.truyVanTim}
          </div>
        )}
      </Section>

      <Section titleText="Điều tìm được">
        <div className="flex flex-col gap-1.5">
          {turn.dieu.length === 0 && (
            <p className="text-sm text-muted-foreground">{running ? "Đang tìm Điều luật…" : "Không có Điều nào."}</p>
          )}
          {turn.dieu.map((d) => (
            <DieuRow key={d.dieu_khoan_id} dieu={d} onChon={onChon} />
          ))}
        </div>
      </Section>

      {turn.phanTich && (
        <Section titleText="Phân tích">
          <div data-testid="chi-tiet-phan-tich" className="flex flex-col gap-1.5 text-sm">
            <span>
              Dữ kiện:{" "}
              {turn.phanTich.du_kien === null ? "—" : turn.phanTich.du_kien.length ? turn.phanTich.du_kien.join("; ") : "Không có dữ kiện riêng"}
            </span>
            <span>Vấn đề pháp lý: {turn.phanTich.van_de.length > 0 ? turn.phanTich.van_de.join("; ") : "—"}</span>
            <span>
              Thiếu dữ kiện: {turn.phanTich.thieu_du_kien.length > 0 ? turn.phanTich.thieu_du_kien.join("; ") : "—"}
            </span>
            <span>Truy vấn tìm bổ sung: {turn.phanTich.truy_van_bo_sung ?? "—"}</span>
          </div>
        </Section>
      )}

      <Section titleText="Ngưỡng từ chối">
        <div
          data-testid="chi-tiet-nguong"
          className={turn.trangThai === "khong_can_cu" ? "text-sm font-medium text-amber-800" : "text-sm"}
        >
          {`Điểm cao nhất ${turn.diemCaoNhat !== null ? turn.diemCaoNhat.toFixed(2) : "—"} / ngưỡng ${
            turn.nguong !== null ? turn.nguong.toFixed(2) : "—"
          }`}
        </div>
      </Section>

      <Section titleText="Model đã dùng">
        <div data-testid="chi-tiet-model" className="flex flex-col gap-1 text-sm">
          <span>Viết lại: {turn.modelVietLai ?? "—"}</span>
          <span>Phân tích: {turn.phanTich?.model_van_de ?? "—"}</span>
          <span>Soạn câu trả lời: {turn.modelSoan ?? "—"}</span>
          {turn.lanThu.length > 0 && (
            <ul className="mt-1 flex flex-col gap-0.5 text-xs text-muted-foreground">
              {turn.lanThu.map((a, i) => (
                <li key={i}>
                  {BUOC_THU_TEN[a.buoc] ?? a.buoc} · {a.model} · {tenKetQuaThu(a.ket_qua)} · {formatGiay(a.ms)}
                </li>
              ))}
            </ul>
          )}
        </div>
      </Section>

      <Section titleText="Thời gian từng bước">
        <div data-testid="chi-tiet-thoi-gian" className="flex flex-col gap-1 text-sm tabular-nums">
          {BUOC_THU_TU.filter((id) => turn.coPhanTich || !BUOC_PHAN_TICH.has(id)).map((id) => (
            <div key={id} className="flex justify-between">
              <span>{BUOC_TEN[id]}</span>
              <span>{formatGiay(turn.buoc[id].ms)}</span>
            </div>
          ))}
          <div className="mt-1 flex justify-between border-t pt-1 font-medium">
            <span>Tổng</span>
            <span>{formatGiay(turn.tongMs)}</span>
          </div>
        </div>
      </Section>

      <Section titleText="Kiểm tra trích dẫn">
        <div data-testid="chi-tiet-kiem-tra" className="text-sm">
          {turn.kiemTra
            ? `Kiểm tra trích dẫn: ${turn.kiemTra.hop_le}/${turn.kiemTra.tong} hợp lệ`
            : running
              ? "Đang kiểm tra…"
              : "—"}
        </div>
        <div data-testid="chi-tiet-bi-loai" className="mt-2 text-xs">
          {turn.kiemTra && turn.kiemTra.bi_loai.length > 0 ? (
            <div className="flex flex-col gap-1">
              <span className="font-medium text-amber-800">Trích dẫn bị loại (không hiện trên câu trả lời):</span>
              <ul className="flex flex-col gap-0.5 font-mono text-muted-foreground">
                {turn.kiemTra.bi_loai.map((raw, i) => (
                  <li key={i} className="break-all">
                    {raw}
                  </li>
                ))}
              </ul>
            </div>
          ) : (
            <span className="text-muted-foreground">Không có trích dẫn bị loại.</span>
          )}
        </div>
      </Section>
    </>
  );
}

function DieuRow({ dieu, onChon }: { dieu: DieuItem; onChon: (ref: CiteRef) => void }) {
  return (
    <button
      type="button"
      data-testid="chi-tiet-dieu"
      data-da-trich={String(dieu.da_trich)}
      onClick={() => onChon({ dieuKhoanId: dieu.dieu_khoan_id, khoan: null, diem: null })}
      className="flex cursor-pointer items-start gap-2 rounded-md border bg-background px-2.5 py-2 text-left text-sm hover:bg-muted"
    >
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="font-medium">{dieu.nhan}</span>
        <span className="truncate text-xs text-muted-foreground">{dieu.tieu_de ?? ""}</span>
      </span>
      <span className="flex shrink-0 items-center gap-1.5 text-xs tabular-nums text-muted-foreground">
        {dieu.diem_rerank !== null ? dieu.diem_rerank.toFixed(2) : "—"}
        {dieu.da_trich && (
          <span className="flex items-center gap-0.5 font-semibold text-emerald-700">
            <Check className="size-3.5" aria-hidden />
            đã trích
          </span>
        )}
      </span>
    </button>
  );
}

function Section({ titleText, children }: { titleText: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <h2 className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">{titleText}</h2>
      {children}
    </section>
  );
}
