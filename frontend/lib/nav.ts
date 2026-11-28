/** Role-aware navigation (SRS §10.2). Visibility is a convenience only; the backend enforces every permission. */
import {
  Archive, BadgeCheck, Banknote, BarChart3, Bell, Boxes, ClipboardList, FileText, Gavel, Gem, HandCoins, LayoutDashboard,
  type LucideIcon, PackageOpen, RefreshCw, ScrollText, Settings, ShieldCheck, Users, Wallet,
} from "lucide-react";

export interface NavChild { href: string; label: string; perms?: string[] }
export interface NavItem { key: string; label: string; icon: LucideIcon; perms: string[]; children: NavChild[] }

export const NAV: NavItem[] = [
  { key: "dashboard", label: "Dashboard", icon: LayoutDashboard, perms: ["dashboard.view"], children: [
    { href: "/", label: "Overview" }, { href: "/activity", label: "Activity & tasks" }, { href: "/notifications", label: "Alerts" }] },
  { key: "customers", label: "Customers", icon: Users, perms: ["customer.view"], children: [
    { href: "/customers", label: "Customer list" }, { href: "/customers/new", label: "Register customer", perms: ["customer.create"] }] },
  { key: "items", label: "Pawn items", icon: Gem, perms: ["item.view"], children: [
    { href: "/items", label: "Item list" }, { href: "/items/new", label: "Register & appraise", perms: ["item.create"] },
    { href: "/inventory/counts", label: "Inventory counts", perms: ["custody.count", "custody.count.approve"] }] },
  { key: "contracts", label: "Contracts", icon: ScrollText, perms: ["contract.view"], children: [
    { href: "/contracts", label: "Contract list" }, { href: "/contracts/new", label: "New contract", perms: ["contract.create"] },
    { href: "/approvals?type=LOAN_LIMIT", label: "Contract approval", perms: ["contract.approve"] }] },
  { key: "repayments", label: "Repayments", icon: HandCoins, perms: ["payment.view"], children: [
    { href: "/payments/take", label: "Take repayment", perms: ["payment.record", "contract.view"] },
    { href: "/payments", label: "Payment history" }, { href: "/payments/refunds", label: "Reversals & refunds" }] },
  { key: "renewals", label: "Renewals", icon: RefreshCw, perms: ["contract.view"], children: [
    { href: "/renewals", label: "Renewal processing" }, { href: "/renewals/history", label: "Renewal history" }] },
  { key: "redemption", label: "Redemption", icon: PackageOpen, perms: ["contract.view"], children: [
    { href: "/redemption", label: "Redemption payment", perms: ["payment.record", "contract.view"] },
    { href: "/redemption/release", label: "Item release", perms: ["item.release", "contract.view"] }] },
  { key: "collections", label: "Collections", icon: ClipboardList, perms: ["contract.view"], children: [
    { href: "/collections/maturing", label: "Maturing contracts" }, { href: "/collections/overdue", label: "Overdue contracts" },
    { href: "/collections/contacts", label: "Contact logs" }, { href: "/collections/notices", label: "Notices" }] },
  { key: "inventory", label: "Inventory", icon: Boxes, perms: ["item.view"], children: [
    { href: "/inventory", label: "Item custody" }, { href: "/inventory/intake", label: "Intake tasks", perms: ["custody.manage"] },
    { href: "/inventory/locations", label: "Locations" }, { href: "/inventory/movements", label: "Movements" },
    { href: "/inventory/counts", label: "Stock counts" }, { href: "/inventory/incidents", label: "Incidents" }] },
  { key: "forfeiture", label: "Forfeiture & disposal", icon: Gavel, perms: ["forfeiture.view", "disposal.record"], children: [
    { href: "/forfeiture", label: "Forfeiture review", perms: ["forfeiture.view"] },
    { href: "/approvals?type=FORFEITURE", label: "Approvals", perms: ["forfeiture.approve", "disposal.approve"] },
    { href: "/forfeiture/disposals", label: "Disposal processing" }, { href: "/forfeiture/history", label: "Disposal history", perms: ["forfeiture.view"] }] },
  { key: "cashier", label: "Cashier", icon: Wallet, perms: ["cash.session.open", "cash.view"], children: [
    { href: "/cashier", label: "My session", perms: ["cash.session.open"] },
    { href: "/cashier/transfers", label: "Cash transfers", perms: ["cash.transfer.request", "cash.view"] },
    { href: "/cashier/sessions", label: "Session history" },
    { href: "/cashier/reconciliation", label: "Reconciliation", perms: ["cash.view"] }] },
  { key: "reports", label: "Reports", icon: BarChart3, perms: ["report.contracts", "report.finance", "report.custody", "report.cash", "audit.view"], children: [
    { href: "/reports", label: "Report catalogue" }] },
  { key: "approvals", label: "Approvals", icon: BadgeCheck, perms: [], children: [
    { href: "/approvals", label: "Pending approvals" }, { href: "/approvals?status=all", label: "Approval history" }] },
  { key: "documents", label: "Documents", icon: FileText, perms: ["contract.view", "template.manage"], children: [
    { href: "/documents", label: "Generated documents", perms: ["contract.view"] },
    { href: "/settings/templates", label: "Document templates", perms: ["template.manage", "settings.view"] }] },
  { key: "notifications", label: "Notifications", icon: Bell, perms: [], children: [{ href: "/notifications", label: "Notification center" }] },
  { key: "audit", label: "Audit log", icon: ShieldCheck, perms: ["audit.view"], children: [{ href: "/audit", label: "Audit search" }] },
  { key: "settings", label: "Settings", icon: Settings, perms: ["settings.view", "user.view", "policy.view"], children: [
    { href: "/settings/users", label: "Users", perms: ["user.view"] }, { href: "/settings/roles", label: "Roles & permissions", perms: ["user.view"] },
    { href: "/settings/products", label: "Loan products", perms: ["policy.view"] },
    { href: "/settings/policies", label: "Policies & thresholds", perms: ["settings.view"] },
    { href: "/settings/categories", label: "Item categories", perms: ["item.view"] },
    { href: "/settings/drawers", label: "Cash drawers", perms: ["settings.view"] },
    { href: "/settings/calendar", label: "Business calendar", perms: ["settings.view"] },
    { href: "/inventory/locations", label: "Storage locations", perms: ["item.view"] }] },
];

export const ICONS = { Archive, Banknote };
