import type { ReactNode } from "react";
import type { Metadata } from "next";
import { Geist_Mono, Inter } from "next/font/google";
import "./globals.css";
import { cn } from "@/lib/utils";

// Inter has a Vietnamese character set (accented letters), so the "vietnamese" subset must be loaded.
const inter = Inter({ subsets: ["latin", "vietnamese"], variable: "--font-sans" });

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "Trợ lý pháp luật HN&GĐ",
  description: "Trợ lý tra cứu pháp luật Hôn nhân và gia đình (thử nghiệm, không thay thế tư vấn luật sư).",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html
      lang="vi"
      className={cn("h-full", "antialiased", geistMono.variable, "font-sans", inter.variable)}
    >
      <body className="min-h-full flex flex-col">{children}</body>
    </html>
  );
}
