/**
 * Interface translation (FR-DOC-010, AS-04). English is the source language: `t("Customers")` returns the Khmer
 * text when the user's language is Khmer and a translation exists, otherwise the English text itself, so an
 * untranslated string can never break a screen. `{name}` placeholders are filled from `vars`.
 *
 * Khmer translations are a draft for review by a native-speaking business user (pawn and legal terminology).
 * Server messages (validation errors, rule explanations) stay in English.
 */
import km from "@/lib/locales/km.json";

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
