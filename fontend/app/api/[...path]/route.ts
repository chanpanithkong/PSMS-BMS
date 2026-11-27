import { NextRequest } from "next/server";

async function proxy(request: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const { path } = await params;
  const base = process.env.API_URL || "http://127.0.0.1:8000";
  const headers = new Headers();
  for (const name of ["cookie", "content-type", "idempotency-key", "x-psms-request"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  try {
    const response = await fetch(base + "/api/v1/" + path.map(encodeURIComponent).join("/") + request.nextUrl.search, {
      method: request.method,
      headers,
      body: request.method === "GET" ? undefined : request.body,
      duplex: "half",
      cache: "no-store",
    } as RequestInit & { duplex: "half" });
    const output = new Headers({ "content-type": response.headers.get("content-type") || "application/json" });
    output.set("Cache-Control", "private, no-store");
    output.set("X-Content-Type-Options", "nosniff");
    const disposition = response.headers.get("content-disposition");
    if (disposition) output.set("content-disposition", disposition);
    for (const cookie of response.headers.getSetCookie()) output.append("set-cookie", cookie);
    return new Response(response.body, { status: response.status, headers: output });
  } catch {
    return Response.json({ detail: "Backend unavailable. Start the PSMS-BMS services." }, { status: 503 });
  }
}
export const GET = proxy;
export const POST = proxy;

