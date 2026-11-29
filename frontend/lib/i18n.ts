/**
 * Interface translation (FR-DOC-010, AS-04). English is the source language: `t("Customers")` returns the Khmer
 * text when the user's language is Khmer and a translation exists, otherwise the English text itself, so an
 * untranslated string can never break a screen. `{name}` placeholders are filled from `vars`.
 *
 * Text that comes from the server (error messages, rule explanations, notification titles, setting and permission
 * descriptions, report names) is translated by `ts()` from `km-server.json`, whose keys are the server's English
 * message templates with `{}` for each value; the Khmer side numbers them `{0}`, `{1}` … so the word order can change.
 */
import km from "@/lib/locales/km.json";
import kmServer from "@/lib/locales/km-server.json";

export type Lang = "en" | "km";

/** Keyed messages kept for existing callers (navigation, shell). */
const KEYED: Record<string, string> = {
  "nav.dashboard": "Dashboard", "nav.customers": "Customers", "nav.items": "Pawn items", "nav.contracts": "Contracts",
  "nav.repayments": "Repayments", "nav.renewals": "Renewals", "nav.redemption": "Redemption", "nav.collections": "Collections",
  "nav.inventory": "Inventory", "nav.forfeiture": "Forfeiture & disposal", "nav.cashier": "Cashier", "nav.reports": "Reports",
  "nav.approvals": "Approvals", "nav.documents": "Documents", "nav.notifications": "Notifications", "nav.audit": "Audit log",
  "nav.settings": "Settings", "common.search": "Search ticket, contract, customer, phone, item, serial…",
  "common.signOut": "Sign out", "common.changePassword": "Change password", "common.sessions": "Sign-in security", "common.businessDate": "Business date",
};

const KM = km as Record<string, string>;
const KS = kmServer as Record<string, string>;
let current: Lang = "en";

export function setCurrentLang(l: Lang) {
  current = l;
  if (typeof document !== "undefined") document.documentElement.lang = l;
}
export function currentLang(): Lang { return current; }

export function t(text: string, vars?: Record<string, string | number | null | undefined>, lang: Lang = current): string {
  const source = KEYED[text] ?? text;
  let out = (lang === "km" ? KM[source] : undefined) ?? source;
  if (vars) out = out.replace(/\{(\w+)\}/g, (m, k) => (vars[k] ?? m) + "");
  return out;
}

/** Translate a display string only if it is one (labels passed as props may already be React nodes). */
export function tx<T>(v: T): T | string { return typeof v === "string" ? t(v) : v; }

export const KHMER_ENABLED = Object.keys(KM).length > 0;
export const KHMER_COVERAGE = Object.keys(KM).length;

const esc = (x: string) => x.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
let patterns: [RegExp, string][] | null = null;
function compiled(): [RegExp, string][] {
  if (!patterns) {
    patterns = Object.entries(KS).filter(([k]) => k.includes("{}"))
      // templates that start with words before ones that start with a value, then the most specific first, so an
      // outer message ("Accrued interest {} → {}: {}") wins over a pattern that would swallow its prefix
      .sort((a, b) => Number(a[0].startsWith("{}")) - Number(b[0].startsWith("{}"))
        || b[0].replace(/\{\}/g, "").length - a[0].replace(/\{\}/g, "").length)
      .map(([k, v]) => [new RegExp("^" + k.split("{}").map(esc).join(String.raw`([\s\S]*?)`) + "$"), v]);
  }
  return patterns;
}

/** A value inside a server message: a status code is shown by its label, a list of reasons piece by piece. */
function part(v: string, lang: Lang): string {
  if (/^[A-Z][A-Z0-9_]+$/.test(v)) {
    const l = v.toLowerCase().replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
    return KM[l] ?? v;
  }
  if (v.includes("; ")) return v.split("; ").map((x) => ts(x, lang)).join("; ");
  return ts(v, lang);
}

/** Translate text produced by the server (FR-DOC-010). Unknown text is returned unchanged. */
export function ts(text: string | null | undefined, lang: Lang = current): string {
  if (!text) return text ?? "";
  if (lang !== "km") return text;
  const exact = KS[text] ?? KM[text];
  if (exact) return exact;
  for (const [re, km] of compiled()) {
    const m = re.exec(text);
    if (m) return km.replace(/\{(\d+)\}/g, (all, i) => (m[Number(i) + 1] !== undefined ? part(m[Number(i) + 1], lang) : all));
  }
  return text;
}

/** A name kept in both scripts (branch, customer): the Khmer one when Khmer is selected and it exists. */
export function localName(en: string | null | undefined, km: string | null | undefined, lang: Lang = current): string {
  return (lang === "km" && km ? km : en) ?? "";
}

