import "server-only";

// Calls the api over the internal compose network. Runs only on the server side (route handlers), never exposed to the browser.
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function isUuid(value: string): boolean {
  return UUID_RE.test(value);
}

export async function apiFetch(path: string, init?: RequestInit): Promise<Response> {
  const base = process.env.API_INTERNAL_URL;
  if (!base) {
    throw new Error("Thiếu biến môi trường API_INTERNAL_URL");
  }
  return fetch(new URL(path, base), { ...init, cache: "no-store" });
}

/** Generic error message when the api cannot be reached. Contains no internal details. */
export function apiUnavailableResponse(): Response {
  return Response.json(
    { loai: "api", thong_bao: "Không kết nối được máy chủ xử lý, thử lại sau." },
    { status: 502, headers: { "Cache-Control": "no-store" } },
  );
}

/** Pass the api's JSON through unchanged (including 4xx/5xx error codes). */
export async function proxyJson(path: string, init?: RequestInit): Promise<Response> {
  let upstream: Response;
  try {
    upstream = await apiFetch(path, init);
  } catch {
    return apiUnavailableResponse();
  }
  return new Response(upstream.body, {
    status: upstream.status,
    headers: {
      "Content-Type": upstream.headers.get("Content-Type") ?? "application/json; charset=utf-8",
      "Cache-Control": "no-store",
    },
  });
}
