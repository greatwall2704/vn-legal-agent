import { apiFetch, apiUnavailableResponse } from "@/lib/api-server";

// No compression, no caching: SSE events must reach the browser one at a time.
export const dynamic = "force-dynamic";
export const runtime = "nodejs";

export async function POST(request: Request): Promise<Response> {
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return Response.json({ loai: "yeu_cau", thong_bao: "Nội dung không phải JSON." }, { status: 400 });
  }
  // Forward only the two fields cau_hoi and hoi_thoai_id, nothing else.
  const obj = typeof body === "object" && body !== null ? (body as Record<string, unknown>) : {};
  const cauHoi = obj.cau_hoi;
  const hoiThoaiId = typeof obj.hoi_thoai_id === "string" ? obj.hoi_thoai_id : null;

  let upstream: Response;
  try {
    upstream = await apiFetch("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify({ cau_hoi: cauHoi, hoi_thoai_id: hoiThoaiId }),
      // When the browser cancels (the Stop button), the abort is passed on to the api so it sees the disconnect.
      signal: request.signal,
    });
  } catch {
    return apiUnavailableResponse();
  }

  if (!upstream.ok) {
    // Errors that carry JSON (e.g. 422) are passed through unchanged.
    return new Response(upstream.body, {
      status: upstream.status,
      headers: {
        "Content-Type": upstream.headers.get("Content-Type") ?? "application/json; charset=utf-8",
        "Cache-Control": "no-store",
      },
    });
  }

  // Stream the api body directly, without buffering or compression.
  return new Response(upstream.body, {
    status: 200,
    headers: {
      "Content-Type": "text/event-stream; charset=utf-8",
      "Cache-Control": "no-cache, no-transform",
      "X-Accel-Buffering": "no",
    },
  });
}
