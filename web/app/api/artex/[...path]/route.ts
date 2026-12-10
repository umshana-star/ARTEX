import { NextResponse, type NextRequest } from "next/server";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

const API_BASE = process.env.ARTEX_API_URL ?? "http://127.0.0.1:8000";

async function proxy(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
) {
  const { path } = await context.params;
  const target = new URL(`${API_BASE}/${path.map(encodeURIComponent).join("/")}`);
  target.search = request.nextUrl.search;

  const headers = new Headers();
  const cookie = request.headers.get("cookie");
  if (cookie) headers.set("cookie", cookie);
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("content-type", contentType);
  headers.set("accept", request.headers.get("accept") ?? "application/json");

  const method = request.method.toUpperCase();
  const body = method === "GET" || method === "HEAD"
    ? undefined
    : await request.arrayBuffer();

  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method,
      headers,
      body,
      redirect: "manual",
      cache: "no-store",
    });
  } catch {
    return NextResponse.json(
      { detail: "ARTEX API is not reachable" },
      { status: 502 },
    );
  }

  const isLogin = path.join("/") === "operator/login";
  const upstreamType = upstream.headers.get("content-type") ?? "application/json";

  let payload: BodyInit = await upstream.arrayBuffer();
  if (isLogin && upstream.ok && upstreamType.includes("application/json")) {
    // Never expose the bearer token to browser JavaScript; the HttpOnly
    // session cookie set by the API is the only credential the browser keeps.
    const text = new TextDecoder().decode(payload as ArrayBuffer);
    try {
      const json = JSON.parse(text) as Record<string, unknown>;
      delete json.token;
      json.token_type = "cookie";
      payload = JSON.stringify(json);
    } catch {
      // Keep the original body if it is not JSON.
    }
  }

  const response = new NextResponse(payload, {
    status: upstream.status,
    headers: {
      "content-type": upstreamType,
      "cache-control": "no-store",
    },
  });

  for (const value of upstream.headers.getSetCookie()) {
    response.headers.append("set-cookie", value);
  }

  return response;
}

export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
