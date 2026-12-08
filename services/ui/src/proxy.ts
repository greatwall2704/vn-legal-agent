import { createHash, timingSafeEqual } from "node:crypto";
import { NextResponse, type NextRequest } from "next/server";

// Shared-password gate (HTTP Basic) for the Tailscale Funnel link (D-28). Empty UI_PASSWORD = no gate (local, e2e).
// shortcut: one password for everyone, no per-user login or history; upgrade in P6.
const digest = (s: string) => createHash("sha256").update(s, "utf8").digest();

export function proxy(req: NextRequest) {
  const password = process.env.UI_PASSWORD ?? "";
  if (!password) return NextResponse.next();
  const header = req.headers.get("authorization") ?? "";
  const decoded = header.startsWith("Basic ") ? Buffer.from(header.slice(6), "base64").toString("utf8") : "";
  const given = decoded.slice(decoded.indexOf(":") + 1); // any user name, only the password counts
  if (decoded.includes(":") && timingSafeEqual(digest(given), digest(password))) return NextResponse.next();
  return new NextResponse("Cần mật khẩu để dùng thử.", {
    status: 401,
    headers: { "WWW-Authenticate": 'Basic realm="vn-legal-agent", charset="UTF-8"' },
  });
}

export const config = {
  matcher: "/((?!_next/static|_next/image|favicon.ico).*)",
};
