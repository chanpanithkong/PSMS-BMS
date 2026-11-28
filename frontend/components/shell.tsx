"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Bell, Building2, CalendarDays, ChevronDown, ChevronsLeft, ChevronsRight, KeyRound, Languages, LogOut, Moon, Search, Sun, Wallet } from "lucide-react";
import { api } from "@/lib/api";
import { KHMER_ENABLED, t } from "@/lib/i18n";
import { NAV } from "@/lib/nav";
import { useSession } from "@/lib/session";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge, DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger, Input } from "@/components/ui/primitives";

interface SearchResult { type: string; id: string; title: string; subtitle: string; href: string }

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
    <div className="relative w-full max-w-xl">
      <Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-muted-foreground" />
      <Input ref={ref} value={q} onChange={(e) => setQ(e.target.value)} onFocus={() => results.length && setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 150)} aria-label="Global search" placeholder={t("common.search")}
        className="pl-9" onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, results.length - 1)); }
          if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
          if (e.key === "Enter") { e.preventDefault(); go(results[active]); }   // barcode scanners send Enter
          if (e.key === "Escape") setOpen(false);
        }} />
      <kbd className="pointer-events-none absolute top-2 right-2 hidden rounded border bg-muted px-1.5 text-[10px] text-muted-foreground md:block">Ctrl K</kbd>
      {open && results.length > 0 && (
        <ul role="listbox" className="absolute z-40 mt-1 max-h-96 w-full overflow-y-auto rounded-lg border bg-popover p-1 shadow-lg">
          {results.map((r, i) => (
            <li key={r.type + r.id} role="option" aria-selected={i === active}>
              <button onMouseDown={() => go(r)} className={cn("flex w-full items-center gap-3 rounded-md px-2.5 py-2 text-left", i === active && "bg-accent")}>
                <Badge tone="outline" className="w-20 justify-center capitalize">{r.type}</Badge>
                <span className="min-w-0"><span className="block truncate font-medium">{r.title}</span>
                  <span className="block truncate text-xs text-muted-foreground">{r.subtitle}</span></span>
              </button>
            </li>))}
        </ul>)}
    </div>
  );
}

function CashierIndicator() {
  const { can } = useSession();
  const [s, setS] = useState<{ id: string; session_number: string; status: string } | null | undefined>(undefined);
  const path = usePathname();
  useEffect(() => {
    if (!can("cash.session.open")) return;
    api.get<{ id: string; session_number: string; status: string } | null>("/cashier-sessions/current").then(setS).catch(() => setS(null));
  }, [can, path]);
  if (!can("cash.session.open") || s === undefined) return null;
  return (
    <Link href="/cashier" className="hidden items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs md:flex hover:bg-accent">
      <Wallet className="size-3.5" />
      {s ? <><span className="size-2 rounded-full bg-success" aria-hidden /> {s.session_number} · {s.status.toLowerCase()}</>
        : <><span className="size-2 rounded-full bg-muted-foreground" aria-hidden /> No open session</>}
    </Link>
  );
}

function NotificationsBell() {
  const [unread, setUnread] = useState(0);
  const path = usePathname();
  useEffect(() => {
    let stop = false;
    const load = () => api.get<{ unread: number }>("/notifications", { status: "unread", page_size: 1 })
      .then((r) => !stop && setUnread(r.unread)).catch(() => undefined);
    load();
    const h = setInterval(load, 60_000);
    return () => { stop = true; clearInterval(h); };
  }, [path]);
  return (
    <Button asChild variant="ghost" size="icon" aria-label={`Notifications, ${unread} unread`}>
      <Link href="/notifications" className="relative"><Bell />
        {unread > 0 && <span className="absolute -top-0.5 -right-0.5 grid min-w-4 place-items-center rounded-full bg-destructive px-1 text-[10px] font-bold text-white">{unread > 99 ? "99+" : unread}</span>}
      </Link>
    </Button>
  );
}

export function Breadcrumbs({ items }: { items: { label: string; href?: string }[] }) {
  return (
    <nav aria-label="Breadcrumb" className="mb-1 text-xs text-muted-foreground">
      <ol className="flex flex-wrap items-center gap-1.5">
        <li><Link href="/" className="hover:text-foreground">Home</Link></li>
        {items.map((b, i) => (
          <li key={i} className="flex items-center gap-1.5"><span aria-hidden>/</span>
            {b.href ? <Link href={b.href} className="hover:text-foreground">{b.label}</Link> : <span className="text-foreground">{b.label}</span>}
          </li>))}
      </ol>
    </nav>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const { me, can, logout, lang, setLang } = useSession();
  const path = usePathname();
  const [collapsed, setCollapsed] = useState(false);
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>({});
  const [theme, setTheme] = useState<"light" | "dark">("light");

  useEffect(() => {
    try {
      setCollapsed(localStorage.getItem("psms.sidebar") === "collapsed");
      const th = localStorage.getItem("psms.theme") as "light" | "dark" | null;
      if (th) setTheme(th);
    } catch { /* storage unavailable */ }
  }, []);
  useEffect(() => { document.documentElement.dataset.theme = theme; try { localStorage.setItem("psms.theme", theme); } catch { /* */ } }, [theme]);
  const toggle = () => { setCollapsed((c) => { try { localStorage.setItem("psms.sidebar", c ? "open" : "collapsed"); } catch { /* */ } return !c; }); };

  if (!me) return null;
  const visible = NAV.filter((n) => n.perms.length === 0 || can(...n.perms))
    .map((n) => ({ ...n, children: n.children.filter((c) => !c.perms || can(...c.perms)) })).filter((n) => n.children.length);
  const isActive = (href: string) => {
    const base = href.split("?")[0];
    return base === "/" ? path === "/" : path === base || path.startsWith(base + "/");
  };

  return (
    <div className="flex min-h-screen">
      <aside className={cn("no-print sticky top-0 flex h-screen shrink-0 flex-col border-r border-sidebar-border bg-sidebar text-sidebar-foreground transition-[width]", collapsed ? "w-16" : "w-64")}>
        <div className="flex h-14 items-center gap-2.5 border-b border-sidebar-border px-3.5">
          <div className="grid size-8 shrink-0 place-items-center rounded-lg bg-primary text-sm font-bold text-primary-foreground">PS</div>
          {!collapsed && <div className="min-w-0"><p className="truncate text-sm font-semibold text-white">PSMS</p>
            <p className="truncate text-[11px] text-sidebar-foreground/70">Pawn Shop Management</p></div>}
        </div>
        <nav aria-label="Main" className="flex-1 overflow-y-auto px-2 py-3 [scrollbar-width:thin]">
          {visible.map((g) => {
            const groupActive = g.children.some((c) => isActive(c.href));
            const open = openGroups[g.key] ?? groupActive;
            const Icon = g.icon;
            if (collapsed) return (
              <Link key={g.key} href={g.children[0].href} title={g.label}
                className={cn("mb-1 grid h-9 place-items-center rounded-md hover:bg-sidebar-accent", groupActive && "bg-sidebar-accent text-white")}>
                <Icon className="size-4.5" /><span className="sr-only">{g.label}</span></Link>);
            return (
              <div key={g.key} className="mb-0.5">
                <button onClick={() => setOpenGroups((s) => ({ ...s, [g.key]: !open }))} aria-expanded={open}
                  className={cn("flex h-9 w-full cursor-pointer items-center gap-2.5 rounded-md px-2.5 text-left text-[13px] hover:bg-sidebar-accent hover:text-white", groupActive && "text-white")}>
                  <Icon className="size-4 shrink-0" /><span className="flex-1 truncate">{g.label}</span>
                  <ChevronDown className={cn("size-3.5 transition-transform", open && "rotate-180")} />
                </button>
                {open && (
                  <ul className="mt-0.5 mb-1.5 ml-[1.3rem] border-l border-sidebar-border pl-2">
                    {g.children.map((c) => (
                      <li key={c.href}><Link href={c.href} aria-current={isActive(c.href) ? "page" : undefined}
                        className={cn("block rounded-md px-2.5 py-1.5 text-[13px] hover:bg-sidebar-accent hover:text-white", isActive(c.href) && "bg-sidebar-accent font-medium text-white")}>{c.label}</Link></li>))}
                  </ul>)}
              </div>);
          })}
        </nav>
        <button onClick={toggle} className="flex h-10 cursor-pointer items-center gap-2 border-t border-sidebar-border px-4 text-xs hover:text-white" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}>
          {collapsed ? <ChevronsRight className="size-4" /> : <><ChevronsLeft className="size-4" /> Collapse</>}
        </button>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="no-print sticky top-0 z-30 flex h-14 items-center gap-3 border-b bg-card/95 px-4 backdrop-blur lg:px-6">
          <GlobalSearch />
          <div className="ml-auto flex items-center gap-1.5">
            <span className="hidden items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs lg:flex" title="Branch">
              <Building2 className="size-3.5" />{me.branch.code} · {me.branch.name}</span>
            <span className="hidden items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs sm:flex" title={t("common.businessDate")}>
              <CalendarDays className="size-3.5" />{me.business_date}</span>
            <CashierIndicator />
            <DropdownMenu>
              <DropdownMenuTrigger asChild><Button variant="ghost" size="icon" aria-label="Language"><Languages /></Button></DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuLabel>Interface language</DropdownMenuLabel>
                <DropdownMenuItem onSelect={() => setLang("en")}>{lang === "en" ? "✓ " : ""}English</DropdownMenuItem>
                <DropdownMenuItem disabled={!KHMER_ENABLED} onSelect={() => setLang("km")}>
                  ខ្មែរ (Khmer){!KHMER_ENABLED && <span className="ml-auto text-[10px] text-muted-foreground">pending approval</span>}</DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
            <Button variant="ghost" size="icon" aria-label="Toggle theme" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
              {theme === "dark" ? <Sun /> : <Moon />}</Button>
            <NotificationsBell />
            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="ghost" className="gap-2 px-2">
                  <span className="grid size-7 place-items-center rounded-full bg-primary/15 text-xs font-bold text-primary">{me.display_name.slice(0, 2).toUpperCase()}</span>
                  <span className="hidden text-left leading-tight md:block"><span className="block text-xs font-medium">{me.display_name}</span>
                    <span className="block text-[10px] text-muted-foreground">{me.roles.join(", ")}</span></span>
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end">
                <DropdownMenuLabel>{me.username}</DropdownMenuLabel>
                <DropdownMenuItem asChild><Link href="/account/password"><KeyRound /> {t("common.changePassword")}</Link></DropdownMenuItem>
                <DropdownMenuSeparator />
                <DropdownMenuItem onSelect={() => logout()}><LogOut /> {t("common.signOut")}</DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </header>
        <main className="flex-1 px-4 py-5 lg:px-6">{children}</main>
      </div>
    </div>
  );
}
