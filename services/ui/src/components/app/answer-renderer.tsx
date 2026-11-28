"use client";

import { useMemo, type ComponentProps, type ReactNode } from "react";
import { Streamdown } from "streamdown";
import type { CiteRef } from "@/components/app/chat-provider";
import type { Segment, TrichDanRef } from "@/lib/types";

// Citation and warning segments are put into the Markdown text as placeholder links,
// then swapped for the real component when the <a> tag is rendered.
const TIEN_TO_TRICH_DAN = "#trich-dan-";
const DAU_CANH_BAO = "#canh-bao";

/**
 * Joins the segments into one Markdown text, turning each citation into a placeholder link `[c](#trich-dan-<i>)`.
 * The model often writes "… [N1] ." (model output), so the extra space between the citation tag and the following punctuation is removed.
 */
export function ghepMarkdown(doan: Segment[]): string {
  return doan
    .map((seg, i) => {
      if (seg.loai === "chu") {
        const sauTrichDan = i > 0 && doan[i - 1].loai !== "chu";
        return sauTrichDan ? seg.text.replace(/^[ \t]+(?=[.,;:)])/, "") : seg.text;
      }
      if (seg.loai === "canh_bao") return `[!](${DAU_CANH_BAO})`;
      return `[c](${TIEN_TO_TRICH_DAN}${i})`;
    })
    .join("");
}

/**
 * Renders the answer from the segments that passed the api filter, showing Markdown (bold, lists).
 * The browser only receives labels built by the api (`nhan`, `nhan_ngan`), never a raw `N…` code.
 * Invalid citations were already turned by the api into `canh_bao` segments, rendered as a ⚠ mark.
 * Safe: HTML written by the model is not rendered; links written by the model show only as plain text.
 */
export function AnswerRenderer({
  doan,
  onCite,
}: {
  doan: Segment[];
  onCite: (ref: CiteRef) => void;
}) {
  const markdown = useMemo(() => ghepMarkdown(doan), [doan]);
  const components = useMemo(
    () => ({
      a: ({ href, children }: ComponentProps<"a">): ReactNode => {
        if (href === DAU_CANH_BAO) {
          return (
            <span
              data-testid="dau-canh-bao"
              title="Trích dẫn không khớp văn bản gốc, đã bỏ số Điều"
              className="mx-0.5 font-semibold text-stone-500"
            >
              ⚠
            </span>
          );
        }
        if (href?.startsWith(TIEN_TO_TRICH_DAN)) {
          const seg = doan[Number(href.slice(TIEN_TO_TRICH_DAN.length))];
          if (seg?.loai === "trich_dan") {
            return <TrichDan refs={seg.refs} vanXuoi={seg.van_xuoi} onCite={onCite} />;
          }
          return null;
        }
        // Link written by the model itself: keep only the text, do not allow clicking through
        return <span>{children}</span>;
      },
    }),
    [doan, onCite],
  );

  return (
    <div className="text-[0.9375rem] leading-7 [&_li]:my-0.5 [&_ol]:my-2 [&_p]:my-2 [&_strong]:font-semibold [&_ul]:my-2 [&>*:first-child>*:first-child]:mt-0">
      <Streamdown
        mode="streaming"
        components={components}
        rehypePlugins={[]}
        skipHtml
        controls={false}
      >
        {markdown}
      </Streamdown>
    </div>
  );
}

function TrichDan({
  refs,
  vanXuoi,
  onCite,
}: {
  refs: TrichDanRef[];
  vanXuoi: boolean;
  onCite: (ref: CiteRef) => void;
}) {
  const dau = refs[0];
  // Sentence text ("theo Điều 81…" ("according to Article 81…")) keeps the exact wording the model wrote; the full label is in the tooltip and the details column.
  const nhanNgan = [...new Set(refs.map((r) => r.nhan_ngan))].join(", ");
  const tooltip = [...new Set(refs.map((r) => r.nhan))].join("; ");
  const dieuKhoanId = dau?.dieu_khoan_id ?? null;
  if (dieuKhoanId === null) {
    return <span className="font-medium text-amber-800">{nhanNgan}</span>;
  }
  if (vanXuoi) {
    // Citation inside a sentence ("theo Điều 81…" ("according to Article 81…")): keep it as text, only underline it so it can be clicked
    return (
      <button
        type="button"
        data-testid="trich-dan"
        data-dieu-khoan-id={dieuKhoanId}
        title={tooltip}
        onClick={() => onCite({ dieuKhoanId, khoan: dau.khoan, diem: dau.diem })}
        className="cursor-pointer text-amber-900 underline decoration-amber-400 decoration-dotted underline-offset-4 hover:decoration-solid focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
      >
        {nhanNgan}
      </button>
    );
  }
  return (
    <button
      type="button"
      data-testid="trich-dan"
      data-dieu-khoan-id={dieuKhoanId}
      title={tooltip}
      aria-label={`Trích dẫn: ${tooltip}`}
      onClick={() => onCite({ dieuKhoanId, khoan: dau.khoan, diem: dau.diem })}
      className="mx-0.5 inline-block cursor-pointer rounded-md border border-amber-200 bg-amber-50 px-1.5 align-baseline text-xs leading-5 font-medium whitespace-nowrap text-amber-900 hover:border-amber-300 hover:bg-amber-100 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
    >
      {nhanThe(refs)}
    </button>
  );
}

/**
 * Text on the citation tag (D-21): a short label, plus the abbreviated document name if the document is not a Law.
 * Items from the same document are merged: "khoản 1, khoản 2 Điều 2 TTLT 01/2016" ("Clause 1, Clause 2 of Article 2 of TTLT 01/2016"); different documents are separated by "; ".
 */
export function nhanThe(refs: TrichDanRef[]): string {
  const theoVanBan = new Map<string, string[]>();
  for (const r of refs) {
    const vt = r.ten_viet_tat ?? "";
    const ds = theoVanBan.get(vt) ?? [];
    if (!ds.includes(r.nhan_ngan)) ds.push(r.nhan_ngan);
    theoVanBan.set(vt, ds);
  }
  return [...theoVanBan.entries()]
    .map(([vt, ds]) => (vt ? `${ds.join(", ")} ${vt}` : ds.join(", ")))
    .join("; ");
}
