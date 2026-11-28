"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { Bell, CalendarDays, Check, ChevronRight, ChevronsUpDown, KeyRound, Languages, LogOut, Maximize2, Minimize2, MonitorSmartphone, Moon, Palette, PanelLeft, Search, Sun, Type, Wallet } from "lucide-react";
import { api } from "@/lib/api";
import { KHMER_ENABLED, t } from "@/lib/i18n";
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

/** Interface text size (scales the root font, so every rem-based size follows). Saved per browser. */
function TextSizeMenu() {
  const size = useSyncExternalStore(subscribeText, readText, () => "md");
  const idx = TEXT_SIZES.findIndex((s) => s.id === size);
  const step = (d: number) => { const n = TEXT_SIZES[idx + d]; if (n) setAppearance("text", n.id); };
  return (
    <DropdownMenu>
      <Tip label="Text size"><DropdownMenuTrigger asChild><Button variant="ghost" size="icon" className="size-8" aria-label="Text size"><Type /></Button></DropdownMenuTrigger></Tip>
      <DropdownMenuContent align="end" className="w-52">
        <DropdownMenuLabel>Text size</DropdownMenuLabel>
        <div className="flex items-center gap-1 px-2 pb-2">
          <Button variant="outline" size="sm" className="h-8 flex-1 text-xs" disabled={idx <= 0} onClick={() => step(-1)} aria-label="Smaller text">A−</Button>
          <Button variant="outline" size="sm" className="h-8 flex-1 text-xs" disabled={size === "md"} onClick={() => setAppearance("text", "md")}>Reset</Button>
          <Button variant="outline" size="sm" className="h-8 flex-1 text-sm font-semibold" disabled={idx >= TEXT_SIZES.length - 1} onClick={() => step(1)} aria-label="Larger text">A+</Button>
        </div>
        <DropdownMenuSeparator />
        {TEXT_SIZES.map((s) => (
          <DropdownMenuItem key={s.id} onSelect={(e) => { e.preventDefault(); setAppearance("text", s.id); }}>
            {s.label}{size === s.id && <Check className="ml-auto" />}</DropdownMenuItem>))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

const subscribeFullscreen = (fn: () => void) => { document.addEventListener("fullscreenchange", fn); return () => document.removeEventListener("fullscreenchange", fn); };
const noopSubscribe = () => () => {};

/** Full screen for counter terminals; hidden where the browser does not allow it. */
function FullscreenButton() {
  const full = useSyncExternalStore(subscribeFullscreen, () => !!document.fullscreenElement, () => false);
  const supported = useSyncExternalStore(noopSubscribe, () => !!document.fullscreenEnabled, () => false);
  if (!supported) return null;
  const label = full ? "Exit full screen" : "Full screen";
  return (
    <Tip label={label}>
      <Button variant="ghost" size="icon" className="size-8" aria-label={label}
        onClick={() => void (full ? document.exitFullscreen() : document.documentElement.requestFullscreen()).catch(() => undefined)}>
        {full ? <Minimize2 /> : <Maximize2 />}
      </Button>
    </Tip>
  );
}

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
    <div className="relative w-full max-w-md">
      <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" />
      <Input ref={ref} value={q} onChange={(e) => setQ(e.target.value)} onFocus={() => results.length && setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 150)} aria-label="Global search" placeholder={t("common.search")}
        className="h-9 rounded-lg border-transparent bg-muted/70 pr-14 pl-9 shadow-none focus-visible:bg-card" onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, results.length - 1)); }
          if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
          if (e.key === "Enter") { e.preventDefault(); go(results[active]); }   // barcode scanners send Enter
          if (e.key === "Escape") setOpen(false);
        }} />
      <kbd className="pointer-events-none absolute top-1/2 right-2.5 hidden -translate-y-1/2 rounded border bg-card px-1.5 py-0.5 text-[10px] font-medium text-muted-foreground md:block">Ctrl K</kbd>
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
    <Link href="/cashier" className={cn("hidden h-8 items-center gap-1.5 rounded-full border px-3 text-xs font-medium transition-colors md:flex",
      s ? "border-success/25 bg-success-soft text-success hover:bg-success-soft/70" : "text-muted-foreground hover:bg-accent")}>
      <Wallet className="size-3.5" />
      {s ? <><span className="size-1.5 animate-pulse rounded-full bg-success" aria-hidden />{s.session_number}</> : "No cash session"}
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
  return counts;
}

function UserMenu({ collapsed }: { collapsed: boolean }) {
  const { me, logout } = useSession();
  const [theme, setTheme] = useState("light");
  const [accent, setAccent] = useState("emerald");
  useEffect(() => { setTheme(load("psms.theme") ?? "light"); setAccent(load("psms.accent") ?? "emerald"); }, []);
  const apply = (k: "theme" | "accent", v: string) => {
    setAppearance(k, v);
    if (k === "theme") setTheme(v);
    if (k === "accent") setAccent(v);
  };
  if (!me) return null;
  const initials = me.display_name.split(/\s+/).map((p) => p[0]).join("").slice(0, 2).toUpperCase();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button className={cn("flex w-full cursor-pointer items-center gap-2.5 rounded-lg p-1.5 text-left transition-colors hover:bg-sidebar-accent", collapsed && "justify-center")}>
          <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-gradient-to-br from-primary to-primary/70 text-xs font-semibold text-primary-foreground">{initials}</span>
          {!collapsed && <><span className="min-w-0 flex-1 leading-tight"><span className="block truncate text-sm font-medium text-foreground">{me.display_name}</span>
            <span className="block truncate text-xs text-muted-foreground">{me.roles.map((r) => ROLE_LABEL[r] ?? r).join(", ")}</span></span>
            <ChevronsUpDown className="size-4 text-muted-foreground" /></>}
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent side={collapsed ? "right" : "top"} align="start" className="w-64">
        <DropdownMenuLabel className="text-foreground"><span className="block font-medium">{me.display_name}</span><span className="block text-xs font-normal text-muted-foreground">@{me.username} · {me.branch.name}</span></DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuLabel>Theme</DropdownMenuLabel>
        {[["light", "Light", Sun], ["dark", "Dark", Moon]].map(([v, l, Icon]) => { const I = Icon as typeof Sun; return (
          <DropdownMenuItem key={v as string} onSelect={(e) => { e.preventDefault(); apply("theme", v as string); }}><I />{l as string}{theme === v && <Check className="ml-auto" />}</DropdownMenuItem>); })}
        <DropdownMenuLabel className="flex items-center gap-1.5"><Palette className="size-3" /> Accent</DropdownMenuLabel>
        <div className="flex gap-2 px-2 pb-2">{[["emerald", "oklch(0.47 0.095 168)"], ["blue", "oklch(0.5 0.16 255)"], ["violet", "oklch(0.5 0.18 295)"], ["amber", "oklch(0.55 0.13 60)"]].map(([v, c]) =>
          <button key={v} aria-label={`${v} accent`} onClick={() => apply("accent", v)} className={cn("size-6 cursor-pointer rounded-full ring-offset-2 ring-offset-popover", accent === v && "ring-2 ring-foreground/60")} style={{ background: c }} />)}</div>
        <DropdownMenuSeparator />
        <DropdownMenuItem asChild><Link href="/account/password"><KeyRound /> {t("common.changePassword")}</Link></DropdownMenuItem>
        <DropdownMenuItem asChild><Link href="/sessions"><MonitorSmartphone /> {t("common.sessions")}</Link></DropdownMenuItem>
        <DropdownMenuItem onSelect={() => logout()} className="text-danger focus:text-danger"><LogOut /> {t("common.signOut")}</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function Breadcrumbs({ items }: { items: { label: string; href?: string }[] }) {
  return (
    <nav aria-label="Breadcrumb" className="mb-1.5 text-xs text-muted-foreground">
      <ol className="flex flex-wrap items-center gap-1">
        {items.map((b, i) => (
          <li key={i} className="flex items-center gap-1">{i > 0 && <ChevronRight className="size-3" aria-hidden />}
            {b.href ? <Link href={b.href} className="hover:text-foreground">{b.label}</Link> : <span className="text-foreground/80">{b.label}</span>}</li>))}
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
        <aside data-slot="sidebar" className={cn("no-print sticky top-0 flex h-screen shrink-0 flex-col text-sidebar-foreground transition-[width] duration-200", collapsed ? "w-[3.75rem]" : "w-64")}>
          <div className={cn("flex h-14 items-center gap-2.5 px-3", collapsed && "justify-center px-0")}>
            <Link href="/" className="flex items-center gap-2.5">
              <span className="relative grid size-8 shrink-0 place-items-center rounded-lg bg-primary text-primary-foreground shadow-sm">
                <svg viewBox="0 0 24 24" className="size-4.5" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden><path d="M12 2 3 7v2h18V7z" /><path d="M5 10v8M9.5 10v8M14.5 10v8M19 10v8M3 21h18" /></svg>
                <span className="absolute -right-0.5 -bottom-0.5 size-2.5 rounded-full border-2 border-sidebar bg-gold" aria-hidden />
              </span>
              {!collapsed && <span className="leading-tight"><span className="block text-sm font-semibold tracking-tight text-foreground">PSMS</span>
                <span className="block text-[11px] text-muted-foreground">{me.branch.name}</span></span>}
            </Link>
          </div>
          <nav aria-label="Main" className="scrollbar-thin flex-1 overflow-y-auto px-2 pb-3">
            {sections.map((s) => {
              const open = collapsed || !closed[s.key] || s.items.some((i) => i.href === current?.href);
              return (
                <div key={s.key} className="mt-3 first:mt-1">
                  {collapsed ? <div className="mx-2 mb-1 h-px bg-sidebar-border first:hidden" /> :
                    <button onClick={() => toggleSection(s.key)} className="flex w-full cursor-pointer items-center justify-between rounded-md px-2 py-1 text-[11px] font-semibold tracking-wider text-muted-foreground/80 uppercase hover:text-foreground">
                      {s.label}<ChevronRight className={cn("size-3 transition-transform", open && "rotate-90")} /></button>}
                  {open && <ul className="mt-0.5 space-y-0.5">{s.items.map((i) => {
                    const active = current?.href === i.href;
                    const badge = i.badge ? counts[i.badge] : 0;
                    const Icon = i.icon;
                    return (
                      <li key={i.href}>
                        <Tip label={i.label} disabled={!collapsed}>
                          <Link href={i.href} aria-current={active ? "page" : undefined}
                            className={cn("group relative flex h-8 items-center gap-2.5 rounded-lg px-2.5 text-[13px] transition-colors hover:bg-sidebar-accent hover:text-sidebar-accent-foreground",
                              active && "bg-card font-medium text-foreground shadow-[0_1px_2px_0_rgb(0_0_0/0.06)] ring-1 ring-sidebar-border hover:bg-card", collapsed && "justify-center px-0")}>
                            <Icon className={cn("size-4 shrink-0 text-muted-foreground group-hover:text-sidebar-accent-foreground", active && "text-primary")} />
                            {!collapsed && <span className="flex-1 truncate">{i.label}</span>}
                            {badge > 0 && (collapsed ? <span className="absolute top-1 right-1.5 size-2 rounded-full bg-danger" />
                              : <span className="grid h-5 min-w-5 place-items-center rounded-full bg-primary px-1.5 text-[10px] font-semibold text-primary-foreground tabular">{badge > 99 ? "99+" : badge}</span>)}
                          </Link>
                        </Tip>
                      </li>);
                  })}</ul>}
                </div>);
            })}
          </nav>
          <div className="border-t border-sidebar-border p-2"><UserMenu collapsed={collapsed} /></div>
        </aside>
        <div className="flex min-w-0 flex-1 flex-col py-2 pr-2">
          <div className="flex min-h-[calc(100vh-1rem)] flex-1 flex-col overflow-hidden rounded-xl border bg-background shadow-[0_1px_3px_0_rgb(0_0_0/0.05)]">
            <header className="no-print sticky top-0 z-30 flex h-14 shrink-0 items-center gap-2 border-b bg-background/90 px-3 backdrop-blur lg:px-4">
              <Button variant="ghost" size="icon" className="size-8" onClick={toggle} aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}><PanelLeft /></Button>
              <div className="mx-1 h-4 w-px bg-border" />
              <nav aria-label="Location" className="hidden min-w-0 items-center gap-1.5 text-sm md:flex">
                <span className="text-muted-foreground">{current?.section ?? "PSMS"}</span>
                <ChevronRight className="size-3.5 text-muted-foreground" />
                <span className="truncate font-medium">{current?.label ?? "Dashboard"}</span>
              </nav>
              <div className="flex flex-1 justify-center px-2"><GlobalSearch /></div>
              <div className="flex items-center gap-1.5">
                <span className="hidden h-8 items-center gap-1.5 rounded-full border px-3 text-xs font-medium text-muted-foreground lg:flex" title={t("common.businessDate")}>
                  <CalendarDays className="size-3.5" />{me.business_date}</span>
                <CashierChip />
                <TextSizeMenu />
                <FullscreenButton />
                <DropdownMenu>
                  <DropdownMenuTrigger asChild><Button variant="ghost" size="icon" className="size-8" aria-label="Language"><Languages /></Button></DropdownMenuTrigger>
                  <DropdownMenuContent align="end">
                    <DropdownMenuLabel>Interface language</DropdownMenuLabel>
                    <DropdownMenuItem onSelect={() => setLang("en")}>English{lang === "en" && <Check className="ml-auto" />}</DropdownMenuItem>
                    <DropdownMenuItem disabled={!KHMER_ENABLED} onSelect={() => setLang("km")}>ខ្មែរ (Khmer){!KHMER_ENABLED && <span className="ml-auto text-[10px] text-muted-foreground">pending approval</span>}</DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
                <Button asChild variant="ghost" size="icon" className="relative size-8" aria-label={`Notifications, ${counts.notifications} unread`}>
                  <Link href="/notifications"><Bell />{counts.notifications > 0 && <span className="absolute top-1 right-1 grid h-4 min-w-4 place-items-center rounded-full bg-danger px-1 text-[9px] font-bold text-white">{counts.notifications > 99 ? "99+" : counts.notifications}</span>}</Link>
                </Button>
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
