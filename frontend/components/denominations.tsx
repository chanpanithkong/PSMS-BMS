"use client";
/** Denomination counter (SRS §10.4). The running total is a display aid; the server recomputes and validates it. */
import { Input } from "@/components/ui/primitives";

const NOTES: Record<string, string[]> = {
  USD: ["100", "50", "20", "10", "5", "2", "1", "0.25", "0.10", "0.05", "0.01"],
  KHR: ["200000", "100000", "50000", "20000", "10000", "5000", "2000", "1000", "500", "100"],
};

function toMinor(s: string): bigint {
  const [i, f = ""] = s.split(".");
  return BigInt(i || "0") * 100n + BigInt((f + "00").slice(0, 2));
}

/** Exact total of a denomination count (decimal strings, BigInt minor units — no floating point). */
export function denominationTotal(counts: Record<string, string>): string {
  let m = 0n;
  for (const [d, n] of Object.entries(counts)) if (n) m += toMinor(d) * BigInt(Number.parseInt(n, 10) || 0);
  return `${m / 100n}.${(m % 100n).toString().padStart(2, "0")}`;
}

export function DenominationGrid({ currency, counts, setCounts }: { currency: string; counts: Record<string, string>; setCounts: (c: Record<string, string>) => void }) {
  const notes = NOTES[currency] ?? NOTES.USD;
  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
      {notes.map((d) => <label key={d} className="flex items-center gap-2 text-sm"><span className="w-20 text-right tabular text-muted-foreground">{d} ×</span>
        <Input inputMode="numeric" className="h-8" value={counts[d] ?? ""} aria-label={`Count of ${d}`} onChange={(e) => setCounts({ ...counts, [d]: e.target.value.replace(/\D/g, "") })} /></label>)}
    </div>
  );
}
