/**
 * Message catalogue. English is the release language; Khmer is scaffolded (AS-04, FR-DOC-010) and enabled only
 * when translations are supplied and approved. Missing keys fall back to English.
 */
export type Lang = "en" | "km";

const en = {
  "nav.dashboard": "Dashboard", "nav.customers": "Customers", "nav.items": "Pawn items", "nav.contracts": "Contracts",
  "nav.repayments": "Repayments", "nav.renewals": "Renewals", "nav.redemption": "Redemption", "nav.collections": "Collections",
  "nav.inventory": "Inventory", "nav.forfeiture": "Forfeiture & disposal", "nav.cashier": "Cashier", "nav.reports": "Reports",
  "nav.approvals": "Approvals", "nav.documents": "Documents", "nav.notifications": "Notifications", "nav.audit": "Audit log",
  "nav.settings": "Settings", "common.search": "Search ticket, contract, customer, phone, item, serial…",
  "common.signOut": "Sign out", "common.changePassword": "Change password", "common.sessions": "Sign-in security", "common.businessDate": "Business date",
};

const km: Partial<typeof en> = {};

export function t(key: keyof typeof en, lang: Lang = "en"): string {
  return (lang === "km" ? km[key] : undefined) ?? en[key] ?? key;
}

export const KHMER_ENABLED = Object.keys(km).length > 0;
