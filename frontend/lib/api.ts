import { ts } from "@/lib/i18n";
/**
 * Typed fetch client for the PSMS API. All calls go to same-origin /api/v1, proxied server-side to FastAPI so the
 * HttpOnly session cookie stays first-party. State-changing requests send the CSRF token; financial requests send
 * an Idempotency-Key. Errors are RFC 9457 Problem Details.
 */

export interface Problem {
  type?: string;
  title: string;
  status: number;
  code: string;
  detail: string;
  request_id?: string;
  rule_id?: string;
  errors?: { field: string; message: string }[];
  [key: string]: unknown;
}

export class ApiError extends Error {
  problem: Problem;
  constructor(problem: Problem) {
    super(problem.detail || problem.title);
    this.problem = problem;
  }
  get status() { return this.problem.status; }
  get code() { return this.problem.code; }
}

export interface Page<T> { items: T[]; page: number; page_size: number; total: number; unread?: number }

function csrf(): string {
  const m = typeof document !== "undefined" ? document.cookie.match(/(?:^|; )psms_csrf=([^;]+)/) : null;
  return m ? decodeURIComponent(m[1]) : "";
}

export function newKey(): string {
  return typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}-${Math.random().toString(16).slice(2)}`;
}

type Query = Record<string, string | number | boolean | null | undefined>;

export function qs(q?: Query): string {
  if (!q) return "";
  const p = new URLSearchParams();
  Object.entries(q).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== "") p.set(k, String(v)); });
  const s = p.toString();
  return s ? `?${s}` : "";
}

async function request<T>(method: string, path: string, body?: unknown, opts: { idempotencyKey?: string; raw?: boolean } = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  let payload: BodyInit | undefined;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
  if (method !== "GET") headers["X-CSRF-Token"] = csrf();
  if (opts.idempotencyKey) headers["Idempotency-Key"] = opts.idempotencyKey;
  const res = await fetch(`/api/v1${path}`, { method, headers, body: payload, credentials: "same-origin", cache: "no-store" });
  if (res.status === 401 && typeof window !== "undefined" && !path.startsWith("/auth/login")) {
    window.dispatchEvent(new CustomEvent("psms:unauthenticated"));
  }
  if (!res.ok) {
    let problem: Problem;
    try { problem = await res.json(); } catch {
      problem = { title: "Request failed", status: res.status, code: "INTERNAL_ERROR", detail: res.statusText };
    }
    if (problem.code === "PASSWORD_CHANGE_REQUIRED" && typeof window !== "undefined") {
      window.dispatchEvent(new CustomEvent("psms:password-change"));
    }
    throw new ApiError(problem);
  }
  if (opts.raw) return res as unknown as T;
  if (res.status === 204) return undefined as T;
  const ct = res.headers.get("content-type") || "";
  return (ct.includes("json") ? res.json() : res.blob()) as Promise<T>;
}

export const api = {
  get: <T = unknown>(path: string, q?: Query) => request<T>("GET", path + qs(q)),
  post: <T = unknown>(path: string, body?: unknown, idempotencyKey?: string) => request<T>("POST", path, body ?? {}, { idempotencyKey }),
  put: <T = unknown>(path: string, body?: unknown) => request<T>("PUT", path, body ?? {}),
  patch: <T = unknown>(path: string, body?: unknown) => request<T>("PATCH", path, body ?? {}),
  upload: <T = unknown>(path: string, form: FormData) => request<T>("POST", path, form),
  blob: async (method: "GET" | "POST", path: string, body?: unknown): Promise<Blob> => {
    const res = await request<Response>(method, path, body, { raw: true });
    return res.blob();
  },
};

/** Opens a binary API resource (PDF, image, export) in a new tab or downloads it. */
export async function openFile(path: string, opts: { method?: "GET" | "POST"; body?: unknown; download?: string } = {}) {
  const blob = await api.blob(opts.method || "GET", path, opts.body);
  const url = URL.createObjectURL(blob);
  if (opts.download) {
    const a = document.createElement("a");
    a.href = url; a.download = opts.download; a.click();
  } else window.open(url, "_blank", "noopener");
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    const rule = e.problem.rule_id ? ` (${e.problem.rule_id})` : "";
    return `${ts(e.problem.detail || e.problem.title)}${rule}`;
  }
  return e instanceof Error ? e.message : ts("Unexpected error");
}

export function fieldErrors(e: unknown): Record<string, string> {
  const out: Record<string, string> = {};
  if (e instanceof ApiError) e.problem.errors?.forEach((x) => { out[x.field] = ts(x.message); });
  return out;
}
