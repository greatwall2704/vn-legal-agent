"use client";

import { useEffect, useState } from "react";
import { Suggestion } from "@/components/ai-elements/suggestion";
import type { Meta } from "@/lib/types";

/** Empty page: describes the data currently available (fetched from the DB through the api) and shows 3 clickable sample questions. */
export function EmptyState({ onHoi }: { onHoi: (cauHoi: string) => void }) {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [loi, setLoi] = useState(false);

  useEffect(() => {
    let huy = false;
    fetch("/api/meta", { cache: "no-store" })
      .then(async (res) => {
        if (!res.ok) throw new Error(String(res.status));
        return (await res.json()) as Meta;
      })
      .then((data) => {
        if (!huy) setMeta(data);
      })
      .catch(() => {
        if (!huy) setLoi(true);
      });
    return () => {
      huy = true;
    };
  }, []);

  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-5 py-10">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Hỏi về Hôn nhân và gia đình</h1>
        <p data-testid="mo-ta-du-lieu" className="mt-2 text-sm text-muted-foreground">
          {loi ? "Không tải được mô tả dữ liệu." : (meta?.mo_ta_du_lieu ?? "Đang tải mô tả dữ liệu…")}
        </p>
      </div>
      <div className="flex flex-col gap-2">
        <p className="text-sm font-medium">Câu hỏi mẫu</p>
        {(meta?.cau_hoi_mau ?? []).slice(0, 3).map((q) => (
          <Suggestion
            key={q}
            data-testid="cau-hoi-mau"
            suggestion={q}
            onClick={onHoi}
            className="h-auto justify-start whitespace-normal py-2 text-left"
          >
            {q}
          </Suggestion>
        ))}
      </div>
    </div>
  );
}
