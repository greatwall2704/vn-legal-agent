import { isUuid, proxyJson } from "@/lib/api-server";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

type Ctx = { params: Promise<{ id: string }> };

export async function GET(_request: Request, ctx: Ctx): Promise<Response> {
  const { id } = await ctx.params;
  if (!isUuid(id)) {
    return Response.json({ loai: "yeu_cau", thong_bao: "Mã không hợp lệ." }, { status: 400 });
  }
  return proxyJson(`/articles/${id}`);
}
