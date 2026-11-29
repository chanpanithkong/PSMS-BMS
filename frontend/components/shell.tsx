"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { Bell, CalendarDays, ChevronDown, ChevronRight, KeyRound, LogOut, Maximize2, Minimize2, MonitorSmartphone, Moon, PanelLeft, Search, ShieldCheck, Sun, UserRound, Wallet } from "lucide-react";
import { api } from "@/lib/api";
import { localName, t, ts } from "@/lib/i18n";
import { NAV, ROLE_LABEL, navForPath } from "@/lib/nav";
import { useSession } from "@/lib/session";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge, DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger, Input, Tip, TooltipProvider } from "@/components/ui/primitives";

interface SearchResult { type: string; id: string; title: string; subtitle: string; href: string }

function save(key: string, v: string) { try { localStorage.setItem(key, v); } catch { /* storage unavailable */ } }
function load(key: string): string | null { try { return localStorage.getItem(key); } catch { return null; } }

/** Applies an appearance preference to <html> and remembers it for this browser. */
function setAppearance(k: "theme" | "accent" | "text", v: string) {
  const el = document.documentElement;
  if ((k === "accent" && v === "emerald") || (k === "text" && v === "md")) el.removeAttribute(`data-${k}`);
  else el.setAttribute(`data-${k}`, v);
  save(`psms.${k}`, v);
  textListeners.forEach((fn) => fn());
}

const TEXT_SIZES = [{ id: "sm", label: "Small" }, { id: "md", label: "Default" }, { id: "lg", label: "Large" }, { id: "xl", label: "Extra large" }] as const;
const textListeners = new Set<() => void>();
const subscribeText = (fn: () => void) => { textListeners.add(fn); return () => { textListeners.delete(fn); }; };
const readText = () => document.documentElement.getAttribute("data-text") ?? "md";

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return <div className="flex items-center justify-between gap-3"><span className="text-[13px] text-muted-foreground">{tr(label)}</span>{children}</div>;
}

/** Display preferences (text size, theme, accent, full screen), kept per browser and shown in the profile menu. */
function DisplaySettings() {
  const size = useSyncExternalStore(subscribeText, readText, () => "md");
  const full = useSyncExternalStore(subscribeFullscreen, () => !!document.fullscreenElement, () => false);
  const fsSupported = useSyncExternalStore(noopSubscribe, () => !!document.fullscreenEnabled, () => false);
  const [theme, setTheme] = useState(() => load("psms.theme") ?? "light");     // the menu content renders only in the browser
  const [accent, setAccent] = useState(() => load("psms.accent") ?? "emerald");
  const seg = "flex rounded-lg border bg-muted/40 p-0.5";
  const opt = (on: boolean) => cn("flex h-6 cursor-pointer items-center gap-1 rounded-md px-2 text-xs font-medium transition-colors",
    on ? "bg-card text-foreground shadow-sm ring-1 ring-border" : "text-muted-foreground hover:text-foreground");
  return (
    <div className="space-y-2 px-3.5 py-2.5">
      <p className="text-[10.5px] font-semibold tracking-wider text-muted-foreground uppercase">{tr("Display")}</p>
      <Row label="Theme"><div className={seg}>{([["light", "Light", Sun], ["dark", "Dark", Moon]] as const).map(([v, l, I]) =>
        <button key={v} type="button" aria-pressed={theme === v} className={opt(theme === v)} onClick={() => { setAppearance("theme", v); setTheme(v); }}><I className="size-3.5" />{tr(l)}</button>)}</div></Row>
      <Row label="Accent"><div className="flex gap-1.5">{Object.entries(ACCENTS).map(([v, c]) =>
        <button key={v} type="button" aria-label={`${v} accent`} aria-pressed={accent === v} onClick={() => { setAppearance("accent", v); setAccent(v); }}
          className={cn("size-4 cursor-pointer rounded-full ring-offset-2 ring-offset-popover transition-shadow", accent === v && "ring-2 ring-foreground/60")} style={{ background: c }} />)}</div></Row>
      <Row label="Text size"><div className={seg}>{TEXT_SIZES.map((t2) =>
        <button key={t2.id} type="button" aria-pressed={size === t2.id} aria-label={tr(t2.label)} title={tr(t2.label)} className={opt(size === t2.id)}
          onClick={() => setAppearance("text", t2.id)}><span style={{ fontSize: { sm: 11, md: 12.5, lg: 14, xl: 15.5 }[t2.id] }}>A</span></button>)}</div></Row>
      {fsSupported && <Row label="Full screen"><button type="button" className={cn(opt(full), "border")}
        onClick={() => void (full ? document.exitFullscreen() : document.documentElement.requestFullscreen()).catch(() => undefined)}>
        {full ? <Minimize2 className="size-3.5" /> : <Maximize2 className="size-3.5" />}{full ? tr("Exit") : tr("Enter")}</button></Row>}
    </div>
  );
}

const subscribeFullscreen = (fn: () => void) => { document.addEventListener("fullscreenchange", fn); return () => document.removeEventListener("fullscreenchange", fn); };
const noopSubscribe = () => () => {};

/** Interface language: a two-option switch, saved per user (FR-DOC-010). */
function LanguageSwitch() {
  const { lang, setLang } = useSession();
  return (
    <div role="group" aria-label={tr("Interface language")} className={cn(CONTROL, "hidden items-center gap-0.5 p-1 sm:flex")}>
      {(["en", "km"] as const).map((l) => (
        <button key={l} type="button" aria-pressed={lang === l} onClick={() => setLang(l)}
          className={cn("h-8 cursor-pointer rounded-full px-3 text-xs font-semibold transition-colors",
            lang === l ? "bg-primary text-primary-foreground shadow-sm" : "text-muted-foreground hover:bg-accent hover:text-foreground")}>
          {l === "en" ? "EN" : <span lang="km" className="font-[family-name:var(--font-khmer)] text-[13px] leading-none">ខ្មែរ</span>}</button>))}
    </div>
  );
}

/** One look for every header control: 40 px tall, pill-shaped, card surface, hairline border, soft shadow. */
const CONTROL = "h-10 rounded-full border bg-card shadow-[0_1px_2px_0_rgb(0_0_0/0.04)]";

function GlobalSearch() {
  const [q, setQ] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const router = useRouter();
  const ref = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key === "k") { e.preventDefault(); ref.current?.focus(); } };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => {
    if (q.trim().length < 2) { setResults([]); return; }
    const h = setTimeout(async () => {
      try { setResults((await api.get<{ results: SearchResult[] }>("/search", { q: q.trim() })).results); setOpen(true); setActive(0); }
      catch { setResults([]); }
    }, 220);
    return () => clearTimeout(h);
  }, [q]);
  const go = (r?: SearchResult) => { if (!r) return; setOpen(false); setQ(""); router.push(r.href); };

  return (
    <div className="relative w-full max-w-md min-w-0">
      <Search className="pointer-events-none absolute top-1/2 left-3.5 size-4 -translate-y-1/2 text-muted-foreground" />
      <Input ref={ref} value={q} onChange={(e) => setQ(e.target.value)} onFocus={() => results.length && setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 150)} aria-label={tr("Global search")} placeholder={t("common.search")}
        className={cn(CONTROL, "pr-4 pl-10 focus-visible:bg-card xl:pr-16")} onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, results.length - 1)); }
          if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
          if (e.key === "Enter") { e.preventDefault(); go(results[active]); }   // barcode scanners send Enter
          if (e.key === "Escape") setOpen(false);
        }} />
      <kbd className="pointer-events-none absolute top-1/2 right-3 hidden -translate-y-1/2 rounded-md border bg-muted/60 px-1.5 py-0.5 text-[10px] font-medium text-muted-foreground xl:block">{tr("Ctrl K")}</kbd>
      {open && results.length > 0 && (
        <ul role="listbox" className="absolute z-40 mt-1.5 max-h-96 w-full overflow-y-auto rounded-xl border bg-popover p-1.5 shadow-xl">
          {results.map((r, i) => (
            <li key={r.type + r.id} role="option" aria-selected={i === active}>
              <button onMouseDown={() => go(r)} className={cn("flex w-full cursor-pointer items-center gap-3 rounded-lg px-2.5 py-2 text-left", i === active && "bg-accent")}>
                <Badge tone="primary" className="w-20 justify-center capitalize">{r.type}</Badge>
                <span className="min-w-0"><span className="block truncate font-medium">{r.title}</span>
                  <span className="block truncate text-xs text-muted-foreground">{r.subtitle}</span></span>
              </button>
            </li>))}
        </ul>)}
    </div>
  );
}

function CashierChip() {
  const { can } = useSession();
  const [s, setS] = useState<{ session_number: string; status: string } | null | undefined>(undefined);
  const path = usePathname();
  useEffect(() => {
    if (!can("cash.session.open")) return;
    api.get<{ session_number: string; status: string } | null>("/cashier-sessions/current").then(setS).catch(() => setS(null));
  }, [can, path]);
  if (!can("cash.session.open") || s === undefined) return null;
  return (
    <Link href="/cashier" className={cn(CONTROL, "hidden items-center gap-1.5 px-3.5 text-xs font-medium whitespace-nowrap transition-colors md:flex",
      s ? "border-success/25 bg-success-soft text-success hover:bg-success-soft/70" : "text-muted-foreground hover:bg-accent")}>
      <Wallet className="size-3.5" />
      {s ? <><span className="size-1.5 animate-pulse rounded-full bg-success" aria-hidden />{s.session_number}</> : tr("No cash session")}
    </Link>
  );
}

function useCounts() {
  const [counts, setCounts] = useState({ notifications: 0, approvals: 0 });
  const path = usePathname();
  const loadCounts = useCallback(async () => {
    try {
      const [n, a] = await Promise.all([
        api.get<{ unread: number }>("/notifications", { status: "unread", page_size: 1 }),
        api.get<{ total: number }>("/approval-requests", { actionable: true, page_size: 1 }),
      ]);
      setCounts({ notifications: n.unread ?? 0, approvals: a.total ?? 0 });
    } catch { /* ignore */ }
  }, []);
  useEffect(() => { loadCounts(); const h = setInterval(loadCounts, 60_000); return () => clearInterval(h); }, [loadCounts, path]);
  return { ...counts, reload: loadCounts };
}

interface Note { id: string; title: string; body: string; link: string | null; severity: string; created_at: string; read_at: string | null }

function ago(iso: string): string {
  const m = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
  if (m < 1) return tr("just now");
  if (m < 60) return tr("{n} min ago", { n: m });
  const h = Math.round(m / 60);
  return h < 24 ? tr("{n} h ago", { n: h }) : new Date(iso).toLocaleDateString();
}

/** Bell: the latest notifications in a dropdown, mark as read, then on to the full list. */
function NotificationsMenu({ unread, onChange }: { unread: number; onChange: () => void }) {
  const router = useRouter();
  const [items, setItems] = useState<Note[] | null>(null);
  const load = () => api.get<{ items: Note[] }>("/notifications", { status: "active", page_size: 6 }).then((r) => setItems(r.items)).catch(() => setItems([]));
  const mark = async (ids?: string[]) => { await api.post("/notifications/mark", { action: "read", ids, all: !ids }).catch(() => undefined); onChange(); load(); };
  const tone: Record<string, string> = { CRITICAL: "bg-danger", WARNING: "bg-warning", INFO: "bg-primary" };
  return (
    <DropdownMenu onOpenChange={(o) => { if (o) load(); }}>
      <Tip label={tr("Notifications")}>
        <DropdownMenuTrigger asChild>
          <button type="button" aria-label={tr("Notifications, {n} unread", { n: unread })}
            className={cn(CONTROL, "relative grid size-10 shrink-0 cursor-pointer place-items-center text-muted-foreground transition-colors hover:bg-accent hover:text-foreground data-[state=open]:bg-accent")}>
            <Bell className="size-[18px]" />
            {unread > 0 && <span className="absolute -top-1 -right-1 grid h-5 min-w-5 place-items-center rounded-full bg-danger px-1 text-[10px] leading-none font-bold text-white ring-2 ring-background">{unread > 99 ? "99+" : unread}</span>}
          </button>
        </DropdownMenuTrigger>
      </Tip>
      <DropdownMenuContent align="end" sideOffset={8} className="w-80 overflow-hidden p-0">
        <div className="flex items-center justify-between border-b px-3.5 py-2.5">
          <p className="text-sm font-semibold">{tr("Notifications")}{unread > 0 && <span className="ml-1.5 rounded-full bg-danger/10 px-1.5 py-px text-[11px] font-semibold text-danger">{unread}</span>}</p>
          {unread > 0 && <button type="button" onClick={() => mark()} className="cursor-pointer text-xs font-medium text-primary hover:underline">{tr("Mark all read")}</button>}
        </div>
        <div className="max-h-[22rem] overflow-y-auto">
          {items === null ? <p className="px-3.5 py-6 text-center text-sm text-muted-foreground">{tr("Loading…")}</p>
            : !items.length ? <p className="px-3.5 py-8 text-center text-sm text-muted-foreground">{tr("You are all caught up.")}</p>
            : items.map((n) => (
              <DropdownMenuItem key={n.id} className="flex cursor-pointer items-start gap-2.5 rounded-none border-b px-3.5 py-2.5 last:border-0"
                onSelect={() => { if (!n.read_at) void mark([n.id]); if (n.link) router.push(n.link); }}>
                <span className={cn("mt-1.5 size-2 shrink-0 rounded-full", n.read_at ? "bg-border" : tone[n.severity] ?? "bg-primary")} />
                <span className="min-w-0 flex-1">
                  <span className={cn("block truncate text-sm", !n.read_at && "font-semibold")}>{ts(n.title)}</span>
                  {n.body && <span className="block truncate text-xs text-muted-foreground">{ts(n.body)}</span>}
                  <span className="block text-[11px] text-muted-foreground">{ago(n.created_at)}</span>
                </span>
              </DropdownMenuItem>))}
        </div>
        <Link href="/notifications" className="block border-t bg-muted/40 px-3.5 py-2 text-center text-sm font-medium text-primary hover:bg-muted">{tr("View all notifications")}</Link>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

const ACCENTS: Record<string, string> = { emerald: "oklch(0.47 0.095 168)", blue: "oklch(0.5 0.16 255)", violet: "oklch(0.5 0.18 295)", amber: "oklch(0.55 0.13 60)",
  rose: "oklch(0.52 0.17 12)", slate: "oklch(0.42 0.04 255)" };

/** Theme and accent colour (per browser), in the header between language and notifications. */
/** Who is signed in (name, role, branch), shown at the bottom of the sidebar. */
function IdentityCard({ collapsed }: { collapsed: boolean }) {
  const { me } = useSession();
  if (!me || collapsed) return null;
  return (
    <div className="rounded-xl border border-sidebar-border bg-background/70 px-3 py-2.5 shadow-[0_1px_2px_0_rgb(0_0_0/0.04)]">
      <div className="flex min-w-0 items-center gap-2">
        <span className="min-w-0 truncate text-sm font-semibold text-foreground" title={me.display_name}>{me.display_name}</span>
        <span className="ml-auto flex shrink-0 gap-1">{me.roles.map((r) =>
          <span key={r} className="rounded-md bg-sidebar-accent px-1.5 py-0.5 text-[10.5px] font-medium whitespace-nowrap text-sidebar-accent-foreground">{tr(ROLE_LABEL[r] ?? r)}</span>)}</span>
      </div>
      <div className="mt-2.5 flex items-baseline gap-2 border-t border-sidebar-border pt-2 text-xs">
        <span className="min-w-0 flex-1 truncate text-sidebar-foreground" title={localName(me.branch.name, me.branch.name_km)}>{localName(me.branch.name, me.branch.name_km)}</span>
        <span className="shrink-0 font-mono text-[10.5px] text-muted-foreground">{me.branch.code}</span>
      </div>
    </div>);
}

function Avatar({ initials, size = "sm" }: { initials: string; size?: "sm" | "md" | "lg" }) {
  return (
    <span className={cn("relative grid shrink-0 place-items-center rounded-full bg-gradient-to-br from-primary to-primary/70 font-semibold text-primary-foreground",
      size === "lg" ? "size-14 text-lg" : size === "md" ? "size-10 text-sm" : "size-8 text-xs")}>
      {initials}
      <span aria-hidden className={cn("absolute rounded-full bg-success ring-2 ring-card", size === "sm" ? "-right-0.5 -bottom-0.5 size-2.5" : "right-0 bottom-0 size-3")} />
    </span>
  );
}

function UserMenu() {
  const { me, logout } = useSession();
  if (!me) return null;
  const initials = me.display_name.split(/\s+/).map((p) => p[0]).join("").slice(0, 2).toUpperCase();
  const roles = me.roles.map((r) => tr(ROLE_LABEL[r] ?? r));
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button className={cn(CONTROL, "flex shrink-0 cursor-pointer items-center gap-2.5 pl-1 transition-colors xl:pr-3 hover:bg-accent/60 data-[state=open]:bg-accent/60")}>
          <Avatar initials={initials} />
          <span className="sr-only xl:hidden">{tr("Account menu")}: {me.display_name}</span>
          <span className="hidden max-w-44 min-w-0 text-left leading-tight xl:block">
            <span className="block truncate text-sm font-semibold text-foreground">{me.display_name}</span>
            <span className="block truncate text-xs text-muted-foreground">{roles.join(", ")}</span>
          </span>
          <ChevronDown className="hidden size-4 text-muted-foreground xl:block" />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent side="bottom" align="end" sideOffset={8} className="w-72 overflow-hidden p-0">
        <div className="flex items-center gap-3 bg-gradient-to-br from-primary/10 via-primary/4 to-transparent px-3.5 py-3">
          <Avatar initials={initials} size="md" />
          <div className="min-w-0 leading-tight">
            <p className="truncate text-sm font-semibold text-foreground">{me.display_name}</p>
            <p className="mt-0.5 truncate text-xs text-muted-foreground">@{me.username} · {roles.join(", ")}</p>
          </div>
        </div>
        <div role="separator" className="h-px bg-border" />
        <div className="p-1 [&_[role=menuitem]]:gap-2.5 [&_[role=menuitem]]:py-1.5 [&_[role=menuitem]]:text-sm">
          <DropdownMenuItem asChild><Link href="/profile"><UserRound /> {tr("My profile")}</Link></DropdownMenuItem>
          <DropdownMenuItem asChild><Link href="/account/password"><KeyRound /> {t("common.changePassword")}</Link></DropdownMenuItem>
          <DropdownMenuItem asChild><Link href="/sessions"><MonitorSmartphone /> {t("common.sessions")}</Link></DropdownMenuItem>
        </div>
        <div role="separator" className="h-px bg-border" />
        <DisplaySettings />
        <div role="separator" className="h-px bg-border" />
        <div className="p-1 [&_[role=menuitem]]:gap-2.5 [&_[role=menuitem]]:py-1.5 [&_[role=menuitem]]:text-sm">
          <DropdownMenuItem onSelect={() => logout()} className="text-danger focus:text-danger"><LogOut /> {t("common.signOut")}</DropdownMenuItem>
        </div>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function Breadcrumbs({ items }: { items: { label: string; href?: string }[] }) {
  return (
    <nav aria-label={tr("Breadcrumb")} className="mb-1.5 text-xs text-muted-foreground">
      <ol className="flex flex-wrap items-center gap-1">
        {items.map((b, i) => (
          <li key={i} className="flex items-center gap-1">{i > 0 && <ChevronRight className="size-3" aria-hidden />}
            {b.href ? <Link href={b.href} className="hover:text-foreground">{tr(b.label)}</Link> : <span className="text-foreground/80">{tr(b.label)}</span>}</li>))}
      </ol>
    </nav>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const { me, can, lang, setLang } = useSession();
  const path = usePathname();
  const [collapsed, setCollapsed] = useState(false);
  const [closed, setClosed] = useState<Record<string, boolean>>({});
  const counts = useCounts();
  useEffect(() => {
    setCollapsed(load("psms.sidebar") === "collapsed");
    try { setClosed(JSON.parse(load("psms.sections") || "{}")); } catch { /* */ }
  }, []);
  const toggle = () => setCollapsed((c) => { save("psms.sidebar", c ? "open" : "collapsed"); return !c; });
  const toggleSection = (k: string) => setClosed((s) => { const n = { ...s, [k]: !s[k] }; save("psms.sections", JSON.stringify(n)); return n; });
  if (!me) return null;
  const current = navForPath(path);
  const sections = NAV.map((s) => ({ ...s, items: s.items.filter((i) => !i.perms || can(...i.perms)) })).filter((s) => s.items.length);

  return (
    <TooltipProvider>
      <div className="flex min-h-screen bg-sidebar">
        <aside data-slot="sidebar" className={cn("no-print sticky top-0 flex h-screen shrink-0 flex-col text-sidebar-foreground transition-[width] duration-200", collapsed ? "w-[4rem]" : "w-[17rem]")}>
          <div className={cn("flex h-16 shrink-0 items-center border-b border-sidebar-border px-3", collapsed && "justify-center px-0")}>
            <Link href="/" className="flex min-w-0 items-center gap-3 rounded-lg">
              <span className="relative grid size-9 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-primary to-primary/75 text-primary-foreground shadow-sm ring-1 ring-primary/20">
                <svg viewBox="0 0 24 24" className="size-4.5" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden><path d="M12 2 3 7v2h18V7z" /><path d="M5 10v8M9.5 10v8M14.5 10v8M19 10v8M3 21h18" /></svg>
                <span className="absolute -right-0.5 -bottom-0.5 size-2.5 rounded-full border-2 border-sidebar bg-gold" aria-hidden />
              </span>
              {!collapsed && <span className="min-w-0 leading-tight"><span className="block text-[15px] font-semibold tracking-tight text-foreground">PSMS</span>
                <span className="block truncate text-[11px] text-muted-foreground">{tr("Pawn Shop Management System")}</span></span>}
            </Link>
          </div>
          <nav aria-label={tr("Main")} className="scrollbar-thin flex-1 overflow-y-auto px-2 pt-3 pb-3">
            {sections.map((s) => {
              const open = collapsed || !closed[s.key] || s.items.some((i) => i.href === current?.href);
              return (
                <div key={s.key} className="mt-3 first:mt-1">
                  {collapsed ? <div className="mx-2 mb-1 h-px bg-sidebar-border first:hidden" /> :
                    <button onClick={() => toggleSection(s.key)} className="flex w-full cursor-pointer items-center justify-between rounded-md px-2.5 py-1.5 text-xs font-semibold tracking-wider text-muted-foreground uppercase hover:text-foreground">
                      {tr(s.label)}<ChevronRight className={cn("size-3 transition-transform", open && "rotate-90")} /></button>}
                  {open && <ul className="mt-1 space-y-1">{s.items.map((i) => {
                    const active = current?.href === i.href;
                    const badge = i.badge ? counts[i.badge] : 0;
                    const Icon = i.icon;
                    return (
                      <li key={i.href}>
                        <Tip label={tr(i.label)} disabled={!collapsed}>
                          <Link href={i.href} aria-current={active ? "page" : undefined}
                            className={cn("group relative flex h-10 items-center gap-3 rounded-lg px-3 text-[0.9375rem] transition-colors hover:bg-sidebar-accent hover:text-sidebar-accent-foreground",
                              active && "bg-card font-medium text-foreground shadow-[0_1px_2px_0_rgb(0_0_0/0.06)] ring-1 ring-sidebar-border hover:bg-card", collapsed && "justify-center px-0")}>
                            <Icon className={cn("size-[18px] shrink-0 text-muted-foreground group-hover:text-sidebar-accent-foreground", active && "text-primary")} />
                            {!collapsed && <span className="flex-1 truncate">{tr(i.label)}</span>}
                            {badge > 0 && (collapsed ? <span className="absolute top-1 right-1.5 size-2 rounded-full bg-danger" />
                              : <span className="grid h-5 min-w-5 place-items-center rounded-full bg-primary px-1.5 text-[10px] font-semibold text-primary-foreground tabular">{badge > 99 ? "99+" : badge}</span>)}
                          </Link>
                        </Tip>
                      </li>);
                  })}</ul>}
                </div>);
            })}
          </nav>
          {!collapsed && <div className="p-2 pt-1"><IdentityCard collapsed={collapsed} /></div>}
        </aside>
        <div className="flex min-w-0 flex-1 flex-col py-2 pr-2">
          <div className="flex min-h-[calc(100vh-1rem)] flex-1 flex-col overflow-hidden rounded-xl border bg-background shadow-[0_1px_3px_0_rgb(0_0_0/0.05)]">
            <header className="no-print sticky top-0 z-30 flex h-14 shrink-0 items-center gap-2 border-b bg-background/90 px-3 backdrop-blur lg:px-4">
              <Button variant="ghost" size="icon" className="size-8" onClick={toggle} aria-label={collapsed ? tr("Expand sidebar") : tr("Collapse sidebar")}><PanelLeft /></Button>
              <div className="mx-1 h-4 w-px bg-border" />
              <nav aria-label={tr("Location")} className="hidden max-w-56 min-w-0 shrink items-center gap-1.5 text-sm xl:flex">
                <span className="hidden whitespace-nowrap text-muted-foreground 2xl:inline">{current?.section ? tr(current.section) : "PSMS"}</span>
                <ChevronRight className="hidden size-3.5 shrink-0 text-muted-foreground 2xl:block" />
                <span className="truncate font-medium">{tr(current?.label ?? "Dashboard")}</span>
              </nav>
              <div className="hidden min-w-0 flex-1 justify-center px-2 lg:flex"><GlobalSearch /></div><div className="flex-1 lg:hidden" />
              <div className="flex shrink-0 items-center gap-2">
                <span className={cn(CONTROL, "hidden items-center gap-2 pr-4 pl-3 whitespace-nowrap xl:flex")} title={t("common.businessDate")}>
                  <CalendarDays className="size-4 text-muted-foreground" />
                  <span className="leading-tight"><span className="block text-[10px] font-medium tracking-wide text-muted-foreground uppercase">{t("common.businessDate")}</span>
                    <span className="block text-[13px] font-semibold text-foreground tabular">{me.business_date}</span></span></span>
                <CashierChip />
                <LanguageSwitch />
                <NotificationsMenu unread={counts.notifications} onChange={counts.reload} />
                <UserMenu />
              </div>
            </header>
            <main className="scrollbar-thin flex-1 overflow-x-hidden px-4 py-6 lg:px-8">
              <div className="mx-auto w-full max-w-[1500px]">{children}</div>
            </main>
          </div>
        </div>
      </div>
    </TooltipProvider>
  );
}
