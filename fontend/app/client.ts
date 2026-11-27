export type Row = Record<string, string | number | boolean | null>;
export async function api(path: string, data?: Record<string, unknown>, key?: string) {
  const response = await fetch("/api/" + path, { method: data ? "POST" : "GET", headers: { "Content-Type": "application/json", "X-PSMS-Request": "1", ...(key ? {"Idempotency-Key": key} : {}) }, body: data ? JSON.stringify(data) : undefined });
  if (response.status === 204) return null;
  const result = await response.json();
  if (!response.ok) throw new Error(Array.isArray(result.detail) ? result.detail.map((entry: {loc?:string[];msg:string})=>[entry.loc?.at(-1),entry.msg].filter(Boolean).join(": ")).join("; ") : result.detail || "Request failed");
  return result;
}
