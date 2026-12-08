"use client";

import { RotateCcw, Square } from "lucide-react";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { AnswerRenderer } from "@/components/app/answer-renderer";
import { useChat, type CiteRef } from "@/components/app/chat-provider";
import { EmptyState } from "@/components/app/empty-state";
import { StepsProgress } from "@/components/app/steps-progress";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { LUU_Y_MAC_DINH } from "@/lib/labels";
import type { TurnView } from "@/lib/turn";
import { cn } from "@/lib/utils";

/** Errors where asking again immediately is pointless: daily quota used up (wait for the reset) and a misconfiguration (the key/model must be fixed). */
const KHONG_HOI_LAI: ReadonlySet<string> = new Set(["het_luot_ngay", "cau_hinh"]);

/** Center chat panel: the question-and-answer turns of the conversation, progress, and the input box. */
export function ChatPanel() {
  const { luot, turn, dangXemId, dangTaiMuc, loiMuc, running, hoi, dungLai, chonLuot, chonTrichDan } = useChat();
  const [nhap, setNhap] = useState("");
  const cuonRef = useRef<HTMLDivElement>(null);
  const cuoi = luot.length > 0 ? luot[luot.length - 1] : null;
  const soDoanCuoi = cuoi?.doan.length ?? 0;
  const trangThaiCuoi = cuoi?.trangThai ?? null;

  // Scroll down when the last turn gets new text, like a normal chat window
  useEffect(() => {
    const el = cuonRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [luot.length, soDoanCuoi, trangThaiCuoi, running]);

  const trong = luot.length === 0 && !dangTaiMuc && !loiMuc;

  function gui() {
    if (running || !nhap.trim()) return;
    hoi(nhap);
    setNhap("");
  }

  function phimEnter(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      gui();
    }
  }

  return (
    <section className="flex min-h-0 min-w-0 flex-1 flex-col bg-background">
      <div ref={cuonRef} className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto flex w-full max-w-3xl 2xl:max-w-4xl flex-col gap-5 px-3 py-4 sm:px-6 sm:py-6">
          {trong ? (
            <EmptyState onHoi={hoi} />
          ) : (
            <>
              {luot.map((t, i) => (
                <TurnBlock
                  key={t.id ?? `dang-chay-${i}`}
                  turn={t}
                  chon={t === turn}
                  running={running}
                  onChon={() => t.id !== null && chonLuot(t.id)}
                  onCite={(ref: CiteRef) => chonTrichDan(ref, t.id ?? undefined)}
                  onHoiLai={hoi}
                />
              ))}
              {dangTaiMuc && <p className="text-sm text-muted-foreground">Đang tải cuộc hội thoại…</p>}
              {loiMuc && <p className="text-sm text-destructive">{loiMuc}</p>}
            </>
          )}
        </div>
      </div>

      <form
        className="border-t bg-background"
        onSubmit={(e) => {
          e.preventDefault();
          gui();
        }}
      >
        <div className="mx-auto flex w-full max-w-3xl 2xl:max-w-4xl items-end gap-2 p-3 sm:p-4">
          <Textarea
            data-testid="o-nhap"
            aria-label="Nhập câu hỏi"
            value={nhap}
            onChange={(e) => setNhap(e.target.value)}
            onKeyDown={phimEnter}
            disabled={running}
            rows={2}
            placeholder={
              running
                ? "Đang trả lời, chờ chút…"
                : dangXemId !== null && !loiMuc
                  ? "Hỏi tiếp…"
                  : "Nhập câu hỏi về Hôn nhân và gia đình"
            }
            className="min-h-12 min-w-0 flex-1 resize-none"
          />
          <Button data-testid="nut-gui" type="submit" className="shrink-0" disabled={running || !nhap.trim()}>
            Gửi
          </Button>
          <Button
            data-testid="nut-dung"
            type="button"
            variant="destructive"
            className="shrink-0"
            aria-label="Dừng"
            disabled={!running}
            onClick={dungLai}
          >
            <Square />
            <span className="hidden sm:inline">Dừng</span>
          </Button>
        </div>
      </form>
    </section>
  );
}

function TurnBlock({
  turn,
  chon,
  running,
  onChon,
  onCite,
  onHoiLai,
}: {
  turn: TurnView;
  chon: boolean;
  running: boolean;
  onChon: () => void;
  onCite: (ref: CiteRef) => void;
  onHoiLai: (cauHoi: string) => void;
}) {
  // Turn still running: no final status yet
  const dangChay = running && turn.trangThai === null;
  return (
    <div
      data-testid="luot"
      data-luot-id={turn.id ?? ""}
      data-thu-tu={turn.thuTu ?? ""}
      data-chon={chon ? "true" : "false"}
      role="button"
      tabIndex={0}
      aria-pressed={chon}
      onClick={onChon}
      onKeyDown={(e) => {
        // Only when the key is pressed directly on the block, not on a button/link inside it
        if (e.target === e.currentTarget && (e.key === "Enter" || e.key === " ")) {
          e.preventDefault();
          onChon();
        }
      }}
      className={cn(
        "flex flex-col gap-4 rounded-2xl border p-2 transition-colors sm:p-3",
        chon ? "border-primary/40 bg-muted/30" : "border-transparent",
      )}
    >
      <div
        data-testid="cau-hoi-hien-thi"
        className="ml-auto max-w-[90%] rounded-2xl sm:max-w-[80%] bg-secondary px-4 py-2.5 text-[0.9375rem] whitespace-pre-wrap"
      >
        {turn.cauHoi}
      </div>

      {(dangChay || chon) && (
        <div className="rounded-xl border bg-card p-4">
          <StepsProgress buoc={turn.buoc} coPhanTich={turn.coPhanTich} />
        </div>
      )}

      {turn.canhBao && (
        <div
          data-testid="canh-bao-trich-dan"
          className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900"
        >
          {turn.canhBaoText}
        </div>
      )}

      {turn.lamLai && (
        <div
          data-testid="thong-bao-viet-lai"
          className="rounded-md border border-sky-200 bg-sky-50 px-3 py-2 text-sm text-sky-900"
        >
          {`${turn.lamLai.tu_model} bị gián đoạn giữa chừng nên ${turn.lamLai.model} đã viết lại câu trả lời từ đầu.`}
        </div>
      )}

      {turn.loi && (
        <div
          data-testid="thong-bao-loi"
          className="flex items-center justify-between gap-3 rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm text-destructive"
        >
          <span>{turn.loi.thong_bao}</span>
          {!running && !KHONG_HOI_LAI.has(turn.loi.loai) && (
            <Button
              data-testid="nut-hoi-lai"
              size="sm"
              variant="outline"
              className="shrink-0 border-destructive/40 bg-background text-destructive hover:bg-destructive/10"
              onClick={() => onHoiLai(turn.cauHoi)}
            >
              <RotateCcw />
              Hỏi lại
            </Button>
          )}
        </div>
      )}

      <div data-testid="tra-loi" className="rounded-2xl border bg-card p-5 shadow-sm">
        {turn.doan.length > 0 ? (
          <AnswerRenderer doan={turn.doan} onCite={onCite} />
        ) : (
          <p className="text-sm text-muted-foreground">
            {dangChay ? "Đang chờ câu trả lời…" : "Không có nội dung trả lời."}
          </p>
        )}
        {turn.dung && (
          <p className="mt-3 text-xs text-muted-foreground">
            Đã dừng. Lần hỏi được lưu với trạng thái đã dừng.
          </p>
        )}
      </div>

      <p data-testid="luu-y-luat-su" className="text-xs text-muted-foreground">
        {turn.luuY ?? LUU_Y_MAC_DINH}
      </p>
    </div>
  );
}
