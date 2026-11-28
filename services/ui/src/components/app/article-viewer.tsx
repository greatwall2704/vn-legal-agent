"use client";

import { ExternalLink } from "lucide-react";
import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import type { Article } from "@/lib/types";
import { cn } from "@/lib/utils";

/** The Khoản (Clause) and Điểm (Point) being cited (null if none). */
interface Highlight {
  khoan: string | null;
  diem: string | null;
}

interface DiemCauTruc {
  so: string | number;
  noi_dung: string;
}

interface KhoanCauTruc {
  so: string | number;
  noi_dung: string;
  diem?: DiemCauTruc[];
}

interface CauTruc {
  mo_dau: string[];
  khoan: KhoanCauTruc[];
}

/** Read `cau_truc` safely, because its type comes from the DB and is not checked beforehand. */
function docCauTruc(raw: unknown): CauTruc {
  const rong: CauTruc = { mo_dau: [], khoan: [] };
  if (typeof raw !== "object" || raw === null) return rong;
  const obj = raw as { mo_dau?: unknown; khoan?: unknown };
  const moDau = Array.isArray(obj.mo_dau) ? obj.mo_dau.filter((x): x is string => typeof x === "string") : [];
  const khoan = Array.isArray(obj.khoan)
    ? (obj.khoan as KhoanCauTruc[]).filter((k) => typeof k === "object" && k !== null)
    : [];
  return { mo_dau: moDau, khoan };
}

/** Verbatim text of one Điều (Article) from the DB, highlighting the Khoản/Điểm being cited. */
export function ArticleViewer({ dieuKhoanId, highlight }: { dieuKhoanId: string; highlight: Highlight }) {
  const [state, setState] = useState<{ id: string; data: Article | null; loi: string | null } | null>(null);

  useEffect(() => {
    let huy = false;
    fetch(`/api/articles/${dieuKhoanId}`, { cache: "no-store" })
      .then(async (res) => {
        if (res.status === 404) throw new Error("Không tìm thấy Điều này trong cơ sở dữ liệu.");
        if (!res.ok) throw new Error("Không tải được nguyên văn Điều, thử lại sau.");
        return (await res.json()) as Article;
      })
      .then((data) => {
        if (!huy) setState({ id: dieuKhoanId, data, loi: null });
      })
      .catch((err: unknown) => {
        if (!huy) setState({ id: dieuKhoanId, data: null, loi: err instanceof Error ? err.message : "Lỗi không rõ" });
      });
    return () => {
      huy = true;
    };
  }, [dieuKhoanId]);

  if (state === null || state.id !== dieuKhoanId) {
    return <p className="text-sm text-muted-foreground">Đang tải nguyên văn…</p>;
  }
  if (state.loi !== null || state.data === null) {
    return <p className="text-sm text-destructive">{state.loi ?? "Không có dữ liệu"}</p>;
  }
  return <NguyenVan article={state.data} highlight={highlight} />;
}

function NguyenVan({ article, highlight }: { article: Article; highlight: Highlight }) {
  const cau = docCauTruc(article.cau_truc);
  const daSua = article.tinh_trang === "da_sua_doi";
  return (
    <div className="flex flex-col gap-3">
      <div>
        <h3 className="text-sm font-semibold">{article.nhan}</h3>
        <p className="text-xs text-muted-foreground">
          {article.ten_van_ban}
          {article.so_hieu ? ` (${article.so_hieu})` : ""}
        </p>
        {article.tieu_de && <p className="text-xs text-muted-foreground">{article.tieu_de}</p>}
      </div>

      <div className="flex flex-col gap-1">
        <Badge
          data-testid="tinh-trang-hieu-luc"
          variant={article.tinh_trang === "con_hieu_luc" ? "secondary" : "destructive"}
          className="w-fit"
        >
          {article.tinh_trang_hien_thi}
        </Badge>
        {daSua && article.ghi_chu_hieu_luc && (
          <p className="text-xs text-muted-foreground">{article.ghi_chu_hieu_luc}</p>
        )}
      </div>

      <div data-testid="nguyen-van-dieu" className="flex flex-col gap-2 rounded-md border bg-background p-3 text-sm leading-6">
        {cau.khoan.length > 0 ? (
          <KhoanView cau={cau} highlight={highlight} />
        ) : (
          article.noi_dung
            .split("\n")
            .slice(1)
            .filter((d) => d.trim() !== "")
            .map((d, i) => <p key={i}>{d}</p>)
        )}
      </div>

      {article.link_vbpl ? (
        <a
          data-testid="link-vbpl"
          href={article.link_vbpl}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex w-fit items-center gap-1 text-xs text-primary underline underline-offset-2"
        >
          Xem trên vbpl.vn <ExternalLink className="size-3" />
        </a>
      ) : (
        <p className="text-xs text-muted-foreground">Chưa có link vbpl.vn cho văn bản này.</p>
      )}
    </div>
  );
}

function KhoanView({ cau, highlight }: { cau: CauTruc; highlight: Highlight }) {
  return (
    <>
      {cau.mo_dau.filter((t) => t.trim() !== "").map((t, i) => (
        <p key={`mo-${i}`}>{t}</p>
      ))}
      {cau.khoan.map((k) => {
        const laKhoanTrich = highlight.khoan !== null && String(k.so) === highlight.khoan;
        const diems = k.diem ?? [];
        const textDiem = new Set(diems.map((d) => d.noi_dung.trim()));
        const dongKhoan = k.noi_dung
          .split("\n")
          .filter((d) => d.trim() !== "" && !textDiem.has(d.trim()));
        return (
          <div
            key={`k-${k.so}`}
            data-khoan={String(k.so)}
            className={cn("rounded px-1", laKhoanTrich && highlight.diem === null && "bg-amber-100")}
          >
            {dongKhoan.map((d, i) => (
              <p key={i}>{d}</p>
            ))}
            {diems.map((d) => {
              const laDiemTrich =
                laKhoanTrich && highlight.diem !== null && String(d.so).toLowerCase() === highlight.diem;
              return (
                <p key={`d-${d.so}`} data-diem={String(d.so)} className={cn("pl-4", laDiemTrich && "rounded bg-amber-100")}>
                  {d.noi_dung.trim()}
                </p>
              );
            })}
          </div>
        );
      })}
    </>
  );
}
