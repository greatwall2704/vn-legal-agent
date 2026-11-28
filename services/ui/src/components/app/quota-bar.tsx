"use client";

import { useEffect, useState } from "react";
import { useChat } from "@/components/app/chat-provider";
import type { QuotaSummary } from "@/lib/types";

/** Header bar: remaining turns today, reloaded after each question (`quotaTick`). */
export function QuotaBar() {
  const { quotaTick } = useChat();
  const [quota, setQuota] = useState<QuotaSummary | null>(null);
  const [loi, setLoi] = useState(false);

  useEffect(() => {
    let huy = false;
    fetch("/api/quota", { cache: "no-store" })
      .then(async (res) => {
        if (!res.ok) throw new Error(String(res.status));
        return (await res.json()) as QuotaSummary;
      })
      .then((data) => {
        if (huy) return;
        setQuota(data);
        setLoi(false);
      })
      .catch(() => {
        if (!huy) setLoi(true);
      });
    return () => {
      huy = true;
    };
  }, [quotaTick]);

  if (loi) {
    return (
      <span data-testid="quota-bar" className="text-xs text-muted-foreground">
        Không đọc được số lượt còn lại
      </span>
    );
  }
  if (quota === null) {
    return (
      <span data-testid="quota-bar" className="text-xs text-muted-foreground">
        Đang đọc số lượt…
      </span>
    );
  }
  return (
    <span data-testid="quota-bar" className="text-xs text-muted-foreground tabular-nums">
      Lượt còn hôm nay: soạn {quota.soan.con_lai}/{quota.soan.tong} · viết lại {quota.viet_lai.con_lai}/
      {quota.viet_lai.tong}
    </span>
  );
}
