import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

const MINOR: Record<string, number> = { USD: 2, KHR: 0, THB: 2, VND: 0, EUR: 2 };

/**
 * Formats a backend decimal string for display. Display only: amounts are never computed in the browser
 * (SRS §10.1). Grouping is applied to the integer part of the string itself — no floating point conversion.
 */
export function money(value: string | null | undefined, currency?: string | null): string {
  if (value === null || value === undefined || value === "") return "—";
  const neg = value.trim().startsWith("-");
  const raw = value.replace(/^[-+]/, "");
  let [int, frac = ""] = raw.split(".");
  const digits = currency ? MINOR[currency] ?? 2 : frac.replace(/0+$/, "").length;
  frac = (frac + "0".repeat(8)).slice(0, digits);
  int = int.replace(/^0+(?=\d)/, "").replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${neg ? "−" : ""}${int}${digits ? "." + frac : ""}${currency ? " " + currency : ""}`;
}

export function moneyMap(m: Record<string, string> | null | undefined): string {
  if (!m || !Object.keys(m).length) return "0";
  return Object.entries(m).map(([cur, v]) => money(v, cur)).join(" · ");
}

export function dateFmt(v: string | null | undefined): string {
  if (!v) return "—";
  return v.length > 10 ? new Date(v).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : v;
}

export function label(v: string | null | undefined): string {
  if (!v) return "—";
  return v.toLowerCase().replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

/** Decimal-string validation for money inputs (no float parsing). */
export function isDecimal(v: string, maxDecimals = 2): boolean {
  const frac = maxDecimals > 0 ? `(\\.\\d{1,${maxDecimals}})?` : "";   // KHR has no minor units
  return new RegExp(`^\\d{1,15}${frac}$`).test(v.trim());
}

export function minorUnits(currency: string): number {
  return MINOR[currency] ?? 2;
}
