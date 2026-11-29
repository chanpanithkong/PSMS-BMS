"use client";
import { localName, t as tr, ts } from "@/lib/i18n";
import Link from "next/link";
import { AlertTriangle, ArrowRight, BadgeCheck, Banknote, Boxes, CalendarClock, FilePlus2, Gem, HandCoins, Hourglass, Inbox, PackageCheck,
  PackageOpen, RefreshCw, Scale, ScrollText, ShieldAlert, UserPlus, Users, Vault, Wallet } from "lucide-react";
import { useSession } from "@/lib/session";
import { ROLE_LABEL } from "@/lib/nav";
import { cn, label, money } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge, Card, Skeleton } from "@/components/ui/primitives";
import { BarBreakdown, Donut, TrendChart } from "@/components/charts";
import { EmptyState, ErrorState, Money, Section, StatCard, StatusBadge, useApi } from "@/components/common";

interface Indicator { key: string; label: string; value: number | Record<string, string>; definition: string; href?: string; tone?: string }
interface Dash {
  as_of: string; business_date: string; roles: string[]; indicators: Indicator[];
  sections: {
    trend?: { date: string; disbursed: Record<string, string>; collected: Record<string, string> }[];
    collected_by_component?: Record<string, Record<string, string>>;
    cashiers?: { session: string; cashier: string; status: string; currency: string; expected: string }[];
    my_session?: { id: string; session: string; status: string; opening: string; cash_in: string; cash_out: string; expected: string } | null;
    my_transactions?: { receipt: string; type: string; amount: string; method: string; status: string; at: string }[];
    recent_activity?: { at: string; user: string; action: string; entity: string; outcome: string }[];
    recent_payments?: { receipt: string; type: string; amount: string; currency: string; method: string; status: string; id: string }[];
  };
}
interface Task { type: string; title: string; subtitle: string; href: string; at: string }

const ICON: Record<string, React.ComponentType<{ className?: string }>> = {
  active_contracts: ScrollText, outstanding_principal: Scale, disbursed_today: Banknote, collected_today: HandCoins, customers: Users,
  items_custody: Boxes, pending_intake: Inbox, pending_release: PackageCheck, incidents: ShieldAlert, maturing_7: CalendarClock,
  in_grace: Hourglass, overdue: AlertTriangle, forfeiture_review: ShieldAlert, cash_position: Vault, cash_differences: Scale,
  pending_approvals: BadgeCheck, drafts: FilePlus2, pending_loan_approval: Hourglass, prepared_today: FilePlus2,
  awaiting_disbursement: Banknote, open_counts: Boxes, renewals_today: RefreshCw, redemptions_today: PackageOpen, events_today: ShieldAlert,
};
const HEADLINE = ["active_contracts", "outstanding_principal", "disbursed_today", "collected_today"];
/** Order in which a role's own indicators fill the headline row when it cannot see the finance figures. */
const FILL = ["cash_position", "awaiting_disbursement", "pending_intake", "pending_release", "items_custody", "maturing_7", "overdue",
  "pending_approvals", "pending_loan_approval", "drafts", "prepared_today", "open_counts", "incidents", "customers", "in_grace",
  "events_today", "renewals_today", "redemptions_today", "cash_differences", "forfeiture_review"];
const XL_COLS: Record<number, string> = { 1: "xl:grid-cols-1", 2: "xl:grid-cols-2", 3: "xl:grid-cols-3", 4: "xl:grid-cols-4", 5: "xl:grid-cols-5" };
const TASK_TONE: Record<string, "warning" | "info" | "primary" | "success" | "danger"> = { APPROVAL: "warning", DISBURSE: "info", INTAKE: "primary", RELEASE: "success", REFUND: "danger" };

function valueOf(v: Indicator["value"]): React.ReactNode {
  if (typeof v === "number") return v.toLocaleString();
  const e = Object.entries(v);
  if (!e.length) return <span className="text-muted-foreground">0.00</span>;
  return <span className="flex flex-col leading-tight">{e.map(([c, a]) => <span key={c}>{money(a, c)}</span>)}</span>;
}
const tone = (i: Indicator) => (i.tone === "danger" && typeof i.value === "number" && i.value > 0 ? "danger" : i.tone === "warning" && typeof i.value === "number" && i.value > 0 ? "warning" : "default") as "danger" | "warning" | "default";

function greeting() { const h = new Date().getHours(); return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening"; }

export default function Dashboard() {
  const { me, can } = useSession();
  const { data, error, loading, reload } = useApi<Dash>("/dashboard");
  const { data: tasks } = useApi<Task[]>("/work-queue");
  const s = data?.sections;
  const ind = Object.fromEntries((data?.indicators ?? []).map((i) => [i.key, i]));
  const headline = HEADLINE.map((k) => ind[k]).filter(Boolean);
  for (const k of FILL) if (headline.length < 4 && ind[k] && !headline.includes(ind[k])) headline.push(ind[k]);
  const headKeys = new Set(headline.map((i) => i.key));
  const rest = (data?.indicators ?? []).filter((i) => !headKeys.has(i.key));
  const cur = s?.trend ? Array.from(new Set(s.trend.flatMap((d) => [...Object.keys(d.disbursed), ...Object.keys(d.collected)])))[0] ?? me?.branch.default_currency ?? "USD" : "USD";
  const num = (v?: string) => Number(v ?? "0");   // drawing only
  const n = (k: string) => (typeof ind[k]?.value === "number" ? (ind[k].value as number) : 0);
  const portfolio = [
    { name: tr("Overdue"), value: n("overdue"), color: "var(--danger)" },
    { name: tr("In grace"), value: n("in_grace"), color: "var(--warning)" },
    { name: tr("Maturing ≤ 7 days"), value: n("maturing_7"), color: "var(--chart-2)" },
    { name: tr("Current"), value: Math.max(0, n("active_contracts") - n("overdue") - n("in_grace") - n("maturing_7")), color: "var(--chart-1)" },
  ];
  const actions = [
    can("customer.create") && { href: "/customers/new", label: "Register customer", icon: UserPlus },
    can("item.create") && { href: "/items/new", label: "Appraise item", icon: Gem },
    can("contract.create") && { href: "/contracts/new", label: "New contract", icon: FilePlus2 },
    can("payment.record") && { href: "/payments/take", label: "Take repayment", icon: HandCoins },
    can("payment.record") && { href: "/redemption", label: "Redeem", icon: PackageOpen },
    can("item.release") && { href: "/redemption/release", label: "Release items", icon: PackageCheck },
    can("cash.session.open") && { href: "/cashier", label: "Cash session", icon: Wallet },
  ].filter(Boolean) as { href: string; label: string; icon: React.ComponentType<{ className?: string }> }[];

  return (
    <>
      <Card className="relative mb-6 overflow-hidden border-primary/15 bg-gradient-to-br from-primary/[0.07] via-card to-gold/[0.06] p-6">
        <div aria-hidden className="pointer-events-none absolute -top-16 -right-16 size-56 rounded-full bg-primary/10 blur-3xl" />
        <div className="relative flex flex-wrap items-end justify-between gap-4">
          <div>
            <p className="text-sm text-muted-foreground">{tr(greeting())},</p>
            <h1 className="text-2xl font-semibold tracking-tight">{me?.display_name}</h1>
            <p className="mt-1 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
              {me?.roles.map((r) => <Badge key={r} tone="primary">{tr(ROLE_LABEL[r] ?? r)}</Badge>)}
              <span>· {localName(me?.branch.name, me?.branch.name_km)} {tr("· business date")} <b className="font-medium text-foreground">{data?.business_date ?? me?.business_date}</b></span>
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            {actions.slice(0, 4).map((a) => <Button key={a.href} asChild variant="outline" className="bg-card/80"><Link href={a.href}><a.icon />{tr(a.label)}</Link></Button>)}
            <Button variant="ghost" size="icon" onClick={reload} aria-label={tr("Refresh")}><RefreshCw /></Button>
          </div>
        </div>
      </Card>

      {error && <ErrorState error={error} retry={reload} />}
      {loading && !data ? <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">{Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-28 rounded-xl" />)}</div> : <>
        {headline.length > 0 && <section className={cn("grid gap-4 sm:grid-cols-2", XL_COLS[Math.min(4, headline.length)])} aria-label={tr("Headline indicators")}>
          {headline.map((i, k) => <StatCard key={i.key} label={i.label} value={valueOf(i.value)} hint={i.definition} href={i.href} icon={ICON[i.key]}
            tone={(["default", "gold", "info", "success"] as const)[k]} className="[&_.text-2xl]:text-[1.7rem]" />)}
        </section>}

        {(() => {
          const span = (s?.trend ? 2 : 0) + (ind.active_contracts ? 1 : 0) + 1 + (s?.collected_by_component ? 1 : 0)
            + (s && "my_session" in s ? 1 : 0) + (s?.cashiers && !(s && "my_session" in s) ? 1 : 0);
          const cols = span <= 3 ? span : span === 4 ? 2 : 3;
          return <div className={cn("mt-4 grid gap-4", XL_COLS[cols])}>
          {s?.trend && <Section title={tr("Disbursements vs collections")} description={tr("Last 7 business days · {cur}", { cur })} className={cn("xl:col-span-2", !ind.active_contracts && "xl:col-span-full")}
            actions={<Button asChild variant="ghost" size="sm"><Link href="/reports?code=RPT-15">{tr("Daily summary")} <ArrowRight /></Link></Button>}>
            <TrendChart currency={cur} series={[{ key: "Disbursed", label: "Disbursed" }, { key: "Collected", label: "Collected" }]}
              data={s.trend.map((d) => ({ label: d.date.slice(5), Disbursed: num(d.disbursed[cur]), Collected: num(d.collected[cur]),
                Disbursed__raw: d.disbursed[cur] ?? "0", Collected__raw: d.collected[cur] ?? "0" }))} />
          </Section>}
          {ind.active_contracts && <Section title={tr("Portfolio condition")} description={tr("Active contracts by derived condition (FR-MAT-002)")}>
            <Donut data={portfolio} centre={String(n("active_contracts"))} sub={tr("active")} />
          </Section>}
          <Section title={tr("Work queue")} description={tr("Tasks waiting for your role")} flush className="xl:col-span-1"
            actions={<Button asChild variant="ghost" size="sm"><Link href="/activity">{tr("All")} <ArrowRight /></Link></Button>}>
            {!tasks?.length ? <EmptyState title={tr("All clear")} description={tr("Nothing is waiting for you.")} /> :
              <ul className="divide-y">{tasks.slice(0, 7).map((t, i) => (
                <li key={i}><Link href={t.href} className="flex items-center gap-3 px-5 py-2.5 hover:bg-muted/40">
                  <Badge tone={TASK_TONE[t.type] ?? "default"} className="w-20 justify-center">{tr(label(t.type))}</Badge>
                  <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{ts(t.title)}</span><span className="block truncate text-xs text-muted-foreground">{ts(t.subtitle)}</span></span>
                  <ArrowRight className="size-3.5 text-muted-foreground" /></Link></li>))}</ul>}
          </Section>
          {s?.collected_by_component && <Section title={tr("Collected today by component")} description={tr("Net of reversals (RPT-05)")}>
            <BarBreakdown currency={cur} data={Object.entries(s.collected_by_component).map(([k, v]) => ({ name: k[0].toUpperCase() + k.slice(1), value: num(v[cur]), raw: v[cur] ?? "0" }))} />
          </Section>}
          {s && "my_session" in s && <Section title={tr("My cash session")} actions={<Button asChild size="sm" variant="ghost"><Link href="/cashier">{tr("Open")} <ArrowRight /></Link></Button>}>
            {s.my_session ? <div className="space-y-3">
              <div className="flex items-center justify-between"><span className="font-medium">{s.my_session.session}</span><StatusBadge status={s.my_session.status} /></div>
              <div className="rounded-xl bg-muted/60 p-4"><p className="text-xs text-muted-foreground">{tr("Expected in drawer")}</p><p className="text-2xl font-semibold tabular">{money(s.my_session.expected)}</p></div>
              <div className="grid grid-cols-3 gap-2 text-center text-xs">{[[tr("Opening"), s.my_session.opening], [tr("In"), s.my_session.cash_in], [tr("Out"), s.my_session.cash_out]].map(([k, v]) =>
                <div key={k} className="rounded-lg border p-2"><p className="text-muted-foreground">{k}</p><p className="font-medium tabular">{money(v)}</p></div>)}</div>
            </div> : <EmptyState title={tr("No open session")} description={tr("Open a session before taking or paying out cash.")} action={<Button asChild size="sm"><Link href="/cashier">{tr("Open session")}</Link></Button>} />}
          </Section>}
          {s?.cashiers && !("my_session" in s) && <Section title={tr("Cashier status")} flush>
            {!s.cashiers.length ? <EmptyState title={tr("No open sessions")} /> : <ul className="divide-y">{s.cashiers.map((c) => (
              <li key={c.session} className="flex items-center justify-between gap-2 px-5 py-2.5 text-sm"><span><b className="font-medium">{c.cashier}</b><span className="block text-xs text-muted-foreground">{c.session}</span></span>
                <span className="text-right"><Money value={c.expected} currency={c.currency} className="font-medium" /><StatusBadge status={c.status} className="ml-2" /></span></li>))}</ul>}
          </Section>}
        </div>; })()}

        {rest.length > 0 && <>
          <h2 className="mt-8 mb-3 text-sm font-semibold tracking-tight text-muted-foreground">{tr("Operational indicators")}</h2>
          <section className="flex flex-wrap gap-3 [&>*]:min-w-[12rem] [&>*]:grow [&>*]:basis-[calc((100%-(var(--per)-1)*0.75rem)/var(--per))]"
            style={{ "--per": Math.ceil(rest.length / Math.ceil(rest.length / 5)) } as React.CSSProperties}>     {/* balanced rows, no empty cells */}
            {rest.map((i) => <StatCard key={i.key} label={i.label} value={valueOf(i.value)} hint={i.definition} href={i.href} icon={ICON[i.key]} tone={tone(i)} />)}
          </section>
        </>}

        <div className={cn("mt-6 grid gap-4", XL_COLS[Math.max(1, [s?.recent_payments, s?.my_transactions, s?.recent_activity].filter(Boolean).length)])}>
          {s?.recent_payments && <Section title={tr("Recent transactions")} flush actions={<Button asChild variant="ghost" size="sm"><Link href="/payments">{tr("All payments")} <ArrowRight /></Link></Button>}>
            {!s.recent_payments.length ? <EmptyState title={tr("No payments yet")} /> : <ul className="divide-y">{s.recent_payments.map((p) => (
              <li key={p.id}><Link href={`/payments/${p.id}`} className="flex items-center gap-3 px-5 py-2.5 text-sm hover:bg-muted/40">
                <span className="grid size-8 place-items-center rounded-lg bg-accent text-primary"><HandCoins className="size-4" /></span>
                <span className="min-w-0 flex-1"><span className="block font-medium">{p.receipt}</span><span className="block text-xs text-muted-foreground">{tr(label(p.type))} · {tr(label(p.method))}</span></span>
                <StatusBadge status={p.status} /><Money value={p.amount} currency={p.currency} className="w-28 text-right font-medium" /></Link></li>))}</ul>}
          </Section>}
          {s?.my_transactions && <Section title={tr("Today's transactions")} flush>
            {!s.my_transactions.length ? <EmptyState title={tr("No transactions in this session")} /> : <ul className="divide-y">{s.my_transactions.map((t) => (
              <li key={t.receipt} className="flex items-center justify-between px-5 py-2.5 text-sm"><span><b className="font-medium">{t.receipt}</b><span className="block text-xs text-muted-foreground">{tr(label(t.type))} · {tr(label(t.method))}</span></span>
                <span className="flex items-center gap-2"><StatusBadge status={t.status} /><Money value={t.amount} className="font-medium" /></span></li>))}</ul>}
          </Section>}
          {s?.recent_activity && <Section title={tr("Recent activity")} flush actions={<Button asChild variant="ghost" size="sm"><Link href="/audit">{tr("Audit log")} <ArrowRight /></Link></Button>}>
            <ol className="relative mx-5 my-3 space-y-3 border-l pl-5">{s.recent_activity.map((a, i) => (
              <li key={i} className="text-sm"><span className="absolute -left-[5px] mt-1.5 size-2.5 rounded-full border-2 border-card bg-primary" />
                <p><b className="font-medium">{a.user ?? tr("system")}</b> <span className="text-muted-foreground">{tr(a.action)}</span>{a.outcome !== "SUCCESS" && <Badge tone="danger" className="ml-1">{tr(label(a.outcome))}</Badge>}</p>
                <p className="text-[11px] text-muted-foreground">{new Date(a.at).toLocaleString()}</p></li>))}</ol>
          </Section>}
        </div>
        {data && <p className="mt-4 text-[11px] text-muted-foreground">{tr("Computed by the server at")} {new Date(data.as_of).toLocaleTimeString()}{tr(". Every indicator equals its report (TST-090).")}</p>}
      </>}
    </>
  );
}
