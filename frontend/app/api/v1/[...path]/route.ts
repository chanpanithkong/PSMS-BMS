/**
 * Same-origin proxy to the FastAPI backend. The browser never talks to the API host directly; cookies stay
 * first-party and HttpOnly. API_URL is read at runtime (Docker: http://backend:8000).
 */
import { NextRequest } from "next/server";

export const dynamic = "force-dynamic";

const HOP = new Set(["connection", "keep-alive", "transfer-encoding", "upgrade", "host", "content-length"]);

async function proxy(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  const base = process.env.API_URL || "http://127.0.0.1:8000";
  const url = `${base}/api/v1/${path.map(encodeURIComponent).join("/")}${req.nextUrl.search}`;
  const headers = new Headers();
  req.headers.forEach((v, k) => { if (!HOP.has(k.toLowerCase())) headers.set(k, v); });
  const fwd = req.headers.get("x-forwarded-for");
  const ip = fwd || (req as unknown as { ip?: string }).ip;
  if (ip) headers.set("x-forwarded-for", ip);
  const init: RequestInit & { duplex?: string } = { method: req.method, headers, redirect: "manual" };
  if (!["GET", "HEAD"].includes(req.method)) { init.body = req.body; init.duplex = "half"; }
  let res: Response;
  try {
    res = await fetch(url, init);
  } catch {
    return Response.json({ title: "Service unavailable", status: 503, code: "INTERNAL_ERROR",
      detail: "The PSMS API is not reachable. Check that the backend service is running." }, { status: 503 });
  }
  const out = new Headers();
  res.headers.forEach((v, k) => { if (!HOP.has(k.toLowerCase()) && k.toLowerCase() !== "set-cookie") out.set(k, v); });
  const cookies = (res.headers as unknown as { getSetCookie?: () => string[] }).getSetCookie?.() || [];
  cookies.forEach((c) => out.append("set-cookie", c));
  return new Response(res.body, { status: res.status, headers: out });
}

export { proxy as GET, proxy as POST, proxy as PUT, proxy as PATCH, proxy as DELETE };
