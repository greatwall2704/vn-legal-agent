import { proxyJson } from "@/lib/api-server";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

export async function GET(): Promise<Response> {
  return proxyJson("/history");
}
