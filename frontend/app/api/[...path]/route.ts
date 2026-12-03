/**
 * Same-origin proxy to the FastAPI backend. Keeps the backend URL server-side
 * (BACKEND_URL), avoids CORS, and streams SSE responses through unbuffered.
 * No secrets live in the frontend; the backend holds all API keys.
 */
import type { NextRequest } from "next/server";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

const BACKEND_URL = (process.env.BACKEND_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
const FORWARD_REQ_HEADERS = ["content-type", "accept", "x-admin-token"];
const FORWARD_RES_HEADERS = ["content-type", "cache-control", "retry-after"];

async function proxy(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  const url = `${BACKEND_URL}/api/${path.map(encodeURIComponent).join("/")}${req.nextUrl.search}`;

  const headers = new Headers();
  for (const h of FORWARD_REQ_HEADERS) {
    const v = req.headers.get(h);
    if (v) headers.set(h, v);
  }
  // Original client IP for backend rate limiting (backend trusts it only from this proxy).
  const fwd = req.headers.get("x-forwarded-for") || req.headers.get("x-real-ip");
  if (fwd) headers.set("x-forwarded-for", fwd);

  let upstream: Response;
  try {
    upstream = await fetch(url, {
      method: req.method,
      headers,
      body: ["GET", "HEAD"].includes(req.method) ? undefined : await req.arrayBuffer(),
      cache: "no-store",
      signal: req.signal,
    });
  } catch {
    return Response.json(
      { detail: "The backend API is unreachable. Is it running on " + BACKEND_URL + "?" },
      { status: 502 },
    );
  }

  const resHeaders = new Headers();
  for (const h of FORWARD_RES_HEADERS) {
    const v = upstream.headers.get(h);
    if (v) resHeaders.set(h, v);
  }
  if (resHeaders.get("content-type")?.includes("text/event-stream")) {
    resHeaders.set("Cache-Control", "no-cache, no-transform");
    resHeaders.set("X-Accel-Buffering", "no");
  }
  return new Response(upstream.body, { status: upstream.status, headers: resHeaders });
}

export { proxy as GET, proxy as POST, proxy as PATCH, proxy as DELETE };
