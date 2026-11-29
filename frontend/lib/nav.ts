/** Role-aware navigation (SRS §10.2). Visibility is a convenience only; the backend enforces every permission. */
import {
  ArrowLeftRight, BadgeCheck, BarChart3, Bell, Boxes, CalendarClock, CalendarDays, Coins, ContactRound, FileStack,
  FileText, FolderCog, Gavel, Gem, Hammer, HandCoins, History, Inbox, KeyRound, Landmark, LayoutDashboard, ListChecks,
  type LucideIcon, MapPin, MessageSquareText, PackageCheck, PackageOpen, PackagePlus, Percent, Receipt, RefreshCw,
  MonitorSmartphone, ScrollText, ShieldAlert, ShieldCheck, SlidersHorizontal, Store, Tags, TriangleAlert, Undo2, UserPlus, Users, Wallet, Send } from "lucide-react";

export interface NavItem { href: string; label: string; icon: LucideIcon; perms?: string[]; badge?: "notifications" | "approvals" }
export interface NavSection { key: string; label: string; items: NavItem[] }

export const NAV: NavSection[] = [
  { key: "overview", label: "Overview", items: [
    { href: "/", label: "Dashboard", icon: LayoutDashboard, perms: ["dashboard.view"] },
    { href: "/activity", label: "My tasks", icon: ListChecks },
    { href: "/approvals", label: "Approvals", icon: BadgeCheck, badge: "approvals" },
    { href: "/notifications", label: "Notifications", icon: Bell, badge: "notifications" },
  ] },
  { key: "counter", label: "Counter", items: [
    { href: "/payments/take", label: "Take repayment", icon: HandCoins, perms: ["payment.record"] },
    { href: "/renewals", label: "Renewals", icon: RefreshCw, perms: ["contract.view"] },
    { href: "/redemption", label: "Redemption", icon: PackageOpen, perms: ["payment.record"] },
    { href: "/redemption/release", label: "Item release", icon: PackageCheck, perms: ["item.release", "contract.view"] },
    { href: "/cashier", label: "My cash session", icon: Wallet, perms: ["cash.session.open"] },
  ] },
  { key: "lending", label: "Lending", items: [
    { href: "/customers", label: "Customers", icon: Users, perms: ["customer.view"] },
    { href: "/customers/new", label: "Register customer", icon: UserPlus, perms: ["customer.create"] },
    { href: "/items", label: "Pawn items", icon: Gem, perms: ["item.view"] },
    { href: "/items/new", label: "Appraise item", icon: PackagePlus, perms: ["item.create"] },
    { href: "/contracts", label: "Contracts", icon: ScrollText, perms: ["contract.view"] },
    { href: "/contracts/new", label: "New contract", icon: FileStack, perms: ["contract.create"] },
  ] },
  { key: "collections", label: "Collections", items: [
    { href: "/collections/maturing", label: "Maturing", icon: CalendarClock, perms: ["contract.view"] },
    { href: "/collections/overdue", label: "Overdue", icon: TriangleAlert, perms: ["contract.view"] },
    { href: "/collections/contacts", label: "Contact logs", icon: ContactRound, perms: ["contract.view"] },
    { href: "/collections/notices", label: "Notices", icon: MessageSquareText, perms: ["contract.view"] },
  ] },
  { key: "custody", label: "Custody", items: [
    { href: "/inventory", label: "Items in custody", icon: Boxes, perms: ["item.view"] },
    { href: "/inventory/intake", label: "Intake tasks", icon: Inbox, perms: ["custody.manage"] },
    { href: "/inventory/movements", label: "Movements", icon: ArrowLeftRight, perms: ["item.view"] },
    { href: "/inventory/counts", label: "Stock counts", icon: ListChecks, perms: ["custody.count", "custody.count.approve", "item.view"] },
    { href: "/inventory/incidents", label: "Incidents", icon: ShieldAlert, perms: ["item.view"] },
    { href: "/inventory/locations", label: "Locations", icon: MapPin, perms: ["item.view"] },
  ] },
  { key: "forfeiture", label: "Forfeiture", items: [
    { href: "/forfeiture", label: "Forfeiture review", icon: Gavel, perms: ["forfeiture.view"] },
    { href: "/forfeiture/disposals", label: "Disposals", icon: Hammer, perms: ["disposal.record", "forfeiture.view"] },
    { href: "/forfeiture/history", label: "Disposal history", icon: History, perms: ["forfeiture.view"] },
  ] },
  { key: "finance", label: "Finance", items: [
    { href: "/payments", label: "Payments", icon: Receipt, perms: ["payment.view"] },
    { href: "/payments/refunds", label: "Reversals & refunds", icon: Undo2, perms: ["payment.view"] },
    { href: "/cashier/transfers", label: "Cash transfers", icon: Coins, perms: ["cash.transfer.request", "cash.view"] },
    { href: "/cashier/expenses", label: "Operating expenses", icon: Receipt, perms: ["expense.record", "expense.approve", "cash.view"] },
    { href: "/cashier/sessions", label: "Cash sessions", icon: Landmark, perms: ["cash.view", "cash.session.view"] },
    { href: "/cashier/reconciliation", label: "Reconciliation", icon: Percent, perms: ["cash.view"] },
    { href: "/reports", label: "Reports", icon: BarChart3, perms: ["report.contracts", "report.finance", "report.custody", "report.cash", "audit.view"] },
    { href: "/documents", label: "Documents", icon: FileText, perms: ["contract.view"] },
  ] },
  { key: "admin", label: "Administration", items: [
    { href: "/settings/users", label: "Users", icon: Users, perms: ["user.view"] },
    { href: "/sessions", label: "Active sessions", icon: MonitorSmartphone, perms: ["user.manage"] },
    { href: "/settings/roles", label: "Roles & permissions", icon: KeyRound, perms: ["user.view"] },
    { href: "/settings/products", label: "Loan products", icon: Tags, perms: ["policy.view"] },
    { href: "/settings/branch", label: "Branch profile", icon: Store, perms: ["settings.view"] },
    { href: "/settings/policies", label: "Policies", icon: SlidersHorizontal, perms: ["settings.view"] },
    { href: "/settings/categories", label: "Item categories", icon: FolderCog, perms: ["item.view"] },
    { href: "/settings/drawers", label: "Cash drawers", icon: Wallet, perms: ["settings.view"] },
    { href: "/settings/calendar", label: "Business calendar", icon: CalendarDays, perms: ["settings.view"] },
    { href: "/settings/templates", label: "Templates", icon: FileText, perms: ["template.manage", "settings.view"] },
    { href: "/messages", label: "Outgoing messages", icon: Send, perms: ["message.view"] },
    { href: "/settings/retention", label: "Data retention", icon: ShieldAlert, perms: ["privacy.retention.request", "privacy.retention.approve"] },
    { href: "/audit", label: "Audit log", icon: ShieldCheck, perms: ["audit.view"] },
  ] },
];

const ALL = NAV.flatMap((s) => s.items.map((i) => ({ ...i, section: s.label })));

/** Best-matching nav item for a path (longest prefix), used for active state and breadcrumbs. */
export function navForPath(path: string) {
  let best: (typeof ALL)[number] | undefined;
  for (const i of ALL) {
    const base = i.href.split("?")[0];
    const hit = base === "/" ? path === "/" : path === base || path.startsWith(base + "/");
    if (hit && (!best || base.length > best.href.length)) best = i;
  }
  return best;
}

export const ROLE_LABEL: Record<string, string> = {
  SYSADMIN: "System administrator", OWNER: "Business owner", MANAGER: "Shop manager", LOAN_OFFICER: "Loan officer",
  CASHIER: "Cashier", CUSTODIAN: "Custodian", ACCOUNTANT: "Accountant", AUDITOR: "Auditor",
};
