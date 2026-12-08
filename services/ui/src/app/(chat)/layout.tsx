"use client";

import { PanelRight } from "lucide-react";
import type { ReactNode } from "react";
import { ChatPanel } from "@/components/app/chat-panel";
import { ChatProvider, useChat } from "@/components/app/chat-provider";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { HistorySidebar } from "@/components/app/history-sidebar";
import { QuotaBar } from "@/components/app/quota-bar";
import { TechPanel } from "@/components/app/tech-panel";

/**
 * Three-column shell: history | chat | technical details.
 * It lives in the layout, so state and the stream are kept when the URL changes between `/` and `/hoi-thoai/[id]`.
 */
export default function ChatLayout({ children }: { children: ReactNode }) {
  return (
    <ChatProvider>
      <div className="flex h-dvh flex-col overflow-hidden bg-background text-foreground">
        <header className="flex h-12 shrink-0 items-center justify-between gap-3 border-b bg-background px-4">
          <div className="flex min-w-0 items-baseline gap-3">
            <span className="truncate font-semibold">Trợ lý pháp luật HN&amp;GĐ</span>
            <span className="hidden text-xs whitespace-nowrap text-muted-foreground md:inline">
              Tra cứu và phân tích · thử nghiệm
            </span>
          </div>
          <div className="flex min-w-0 items-center gap-2">
            <div className="hidden min-w-0 truncate sm:block">
              <QuotaBar />
            </div>
            <NutChiTiet />
          </div>
        </header>
        <div className="relative flex min-h-0 flex-1">
          <HistorySidebar />
          <ChatPanel />
          <TechPanel />
        </div>
        {children}
      </div>
    </ChatProvider>
  );
}

/**
 * Button to open/close "Chi tiết kỹ thuật" (technical details), shown at every screen size.
 * Wide screens: show/hide the right column. Narrow screens: open/close the slide-over drawer.
 */
function NutChiTiet() {
  const { chiTietMo, chiTietAn, batTatChiTiet } = useChat();
  return (
    <Button
      variant="outline"
      size="sm"
      className={cn(
        "shrink-0",
        // The "visible" state differs by screen size, so the background is set with classes instead of one variable
        chiTietMo && "max-xl:bg-muted",
        !chiTietAn && "xl:bg-muted",
      )}
      data-testid="nut-chi-tiet"
      title="Ẩn/hiện chi tiết kỹ thuật"
      onClick={batTatChiTiet}
    >
      <PanelRight />
      <span className="hidden sm:inline">Chi tiết kỹ thuật</span>
    </Button>
  );
}
