import { cookies } from "next/headers";

export const API_BASE =
  process.env.ARTEX_API_URL ?? "http://127.0.0.1:8000";

export const SESSION_COOKIE = "artex_op_session";

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export type Operator = {
  operator_id: string;
  username: string;
  is_operator: boolean;
};

export type Health = {
  status: string;
  service: string;
  version: string;
};

/** Server-only fetch. Forwards the session cookie; never caches. */
export async function serverApi<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const jar = await cookies();
  const headers = new Headers(init.headers);
  headers.set("cookie", jar.toString());
  headers.set("accept", "application/json");

  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    cache: "no-store",
  });

  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      // Non-JSON error body: keep the status text.
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

export async function getMe(): Promise<Operator> {
  return serverApi<Operator>("/operator/me");
}

export async function getHealth(): Promise<Health | null> {
  try {
    const res = await fetch(`${API_BASE}/health`, { cache: "no-store" });
    if (!res.ok) return null;
    return (await res.json()) as Health;
  } catch {
    return null;
  }
}
