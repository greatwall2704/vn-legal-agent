import { isUuid, proxyJson } from "@/lib/api-server";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

type Ctx = { params: Promise<{ id: string }> };

// Only forward the paths that are listed here; the id must be a UUID.
function badId(): Response {
  return Response.json({ loai: "yeu_cau", thong_bao: "Mã không hợp lệ." }, { status: 400 });
}

export async function GET(_request: Request, ctx: Ctx): Promise<Response> {
  const { id } = await ctx.params;
  if (!isUuid(id)) return badId();
  return proxyJson(`/history/${id}`);
}

export async function DELETE(_request: Request, ctx: Ctx): Promise<Response> {
  const { id } = await ctx.params;
  if (!isUuid(id)) return badId();
  return proxyJson(`/history/${id}`, { method: "DELETE" });
}
