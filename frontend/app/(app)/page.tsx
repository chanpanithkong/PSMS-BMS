"use client";
import Link from "next/link";
import { Info } from "lucide-react";
import { useSession } from "@/lib/session";
import { cn, money, moneyMap } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge, Card, Skeleton, TBody, TD, TH, THead, TR, Table } from "@/components/ui/primitives";
import { EmptyState, ErrorState, Money, PageHeader, Section, StatusBadge, useApi } from "@/components/common";

interface Indicator { key: string; label: string; value: number | Record<string, string>; definition: string; href?: string; tone?: string }
interface Dash {
  as_of: string; business_date: string; roles: string[]; indicators: Indicator[];
  sections: {
    trend?: { date: string; disbursed: Record<string, string>; collected: Record<string, string> }[];
    collected_by_component?: Record<string, Record<string, string>>;
    cashiers?: { session: string; cashier: string; status: string; currency: string; expected: string }[];
    my_session?: { id: string; session: string; status: string; opening: string; cash_in: string; cash_out: string; expected: string; detail?: Record<string, string> } | null;
    my_transactions?: { receipt: string; type: string; amount: string; method: string; status: string; at: string }[];
    recent_activity?: { at: string; user: string; action: string; entity: string; outcome: string }[];
    recent_payments?: { receipt: string; type: string; amount: string; currency: string; method: string; status: string; id: string }[];
  };
}

function Value({ v }: { v: Indicator["value"] }) {
  if (typeof v === "number") return <>{v.toLocaleString()}</>;
  const entries = Object.entries(v);
  if (!entries.length) return <>0</>;
  return <span className="flex flex-col">{entries.map(([c, a]) => <span key={c}>{money(a, c)}</span>)}</span>;
}

function TrendChart({ data }: { data: NonNullable<Dash["sections"]["trend"]> }) {
  const cur = Array.from(new Set(data.flatMap((d) => [...Object.keys(d.disbursed), ...Object.keys(d.collected)])))[0];
  if (!cur) return <EmptyState title="No financial activity in the last 7 days" />;
  // Display scaling only: bar heights are derived from backend amounts for drawing, never for totals.
  const vals = data.flatMap((d) => [d.disbursed[cur], d.collected[cur]].map((x) => Number(x ?? "0")));
  const max = Math.max(1, ...vals);
  return (
    <div>
      <div className="mb-2 flex gap-4 text-xs text-muted-foreground"><span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-primary" />Disbursed ({cur})</span>
        <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm bg-success" />Collected ({cur})</span></div>
      <div className="flex h-40 items-end gap-2" role="img" aria-label="Disbursements and collections, last 7 business days">
        {data.map((d) => (
          <div key={d.date} className="flex flex-1 flex-col items-center gap-1">
            <div className="flex h-32 w-full items-end justify-center gap-1">
              <div className="w-1/3 rounded-t bg-primary" style={{ height: `${(Number(d.disbursed[cur] ?? 0) / max) * 100}%` }} title={`Disbursed ${money(d.disbursed[cur] ?? "0", cur)}`} />
              <div className="w-1/3 rounded-t bg-success" style={{ height: `${(Number(d.collected[cur] ?? 0) / max) * 100}%` }} title={`Collected ${money(d.collected[cur] ?? "0", cur)}`} />
            </div>
            <span className="text-[10px] text-muted-foreground">{d.date.slice(5)}</span>
          </div>))}
      </div>
    </div>
  );
}

export default function Dashboard() {
  const { me } = useSession();
  const { data, error, loading, reload } = useApi<Dash>("/dashboard");
  const s = data?.sections;
  return (
    <>
      <PageHeader title="Dashboard" crumbs={[{ label: "Dashboard" }]}
        description={`Welcome, ${me?.display_name}. Indicators for ${me?.roles.join(", ")} as of business date ${data?.business_date ?? me?.business_date}.`}
        actions={<Button variant="outline" size="sm" onClick={reload}>Refresh</Button>} />
      {error && <ErrorState error={error} retry={reload} />}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
        {loading && !data ? Array.from({ length: 10 }).map((_, i) => <Skeleton key={i} className="h-24" />) :
          data?.indicators.map((i) => {
            const body = (
              <Card className={cn("h-full p-4 transition-colors", i.href && "hover:border-primary/40",
                i.tone === "danger" && typeof i.value === "number" && i.value > 0 && "border-destructive/30",
                i.tone === "warning" && typeof i.value === "number" && i.value > 0 && "border-warning/40")}>
                <div className="flex items-start justify-between gap-2"><p className="text-xs font-medium text-muted-foreground">{i.label}</p>
                  <span title={i.definition} aria-label={i.definition}><Info className="size-3.5 text-muted-foreground/60" /></span></div>
                <p className="mt-2 text-xl font-semibold tabular"><Value v={i.value} /></p>
              </Card>);
            return i.href ? <Link key={i.key} href={i.href}>{body}</Link> : <div key={i.key}>{body}</div>;
          })}
      </div>
      <p className="mt-2 text-[11px] text-muted-foreground">Values computed by the server at {data ? new Date(data.as_of).toLocaleTimeString() : "—"}; each equals the corresponding report.</p>
      <div className="mt-5 grid gap-4 xl:grid-cols-3">
        {s?.trend && <Section title="Operational trend" description="Net disbursements and collections, last 7 business days" className="xl:col-span-2"><TrendChart data={s.trend} /></Section>}
        {s?.collected_by_component && <Section title="Collected today by component">
          <Table><TBody>{Object.entries(s.collected_by_component).map(([k, v]) => <TR key={k}><TD className="capitalize">{k}</TD><TD className="text-right">{moneyMap(v)}</TD></TR>)}</TBody></Table>
        </Section>}
        {s && "my_session" in s && <Section title="My cashier session" actions={<Button asChild size="sm" variant="outline"><Link href="/cashier">Open</Link></Button>}>
          {s.my_session ? <div className="space-y-2 text-sm">
            <div className="flex items-center gap-2"><b>{s.my_session.session}</b><StatusBadge status={s.my_session.status} /></div>
            {[["Opening cash", s.my_session.opening], ["Cash in", s.my_session.cash_in], ["Cash out", s.my_session.cash_out], ["Expected balance", s.my_session.expected]].map(([k, v]) =>
              <div key={k} className="flex justify-between"><span className="text-muted-foreground">{k}</span><Money value={v} /></div>)}
            {s.my_session.detail && <div className="grid grid-cols-2 gap-1 border-t pt-2 text-xs">
              {["disbursements", "receipts", "refunds_reversals", "transfers_in", "transfers_out"].map((k) => <span key={k} className="flex justify-between gap-2"><span className="text-muted-foreground capitalize">{k.replace("_", " ")}</span><Money value={s.my_session!.detail![k]} /></span>)}
            </div>}
          </div> : <EmptyState title="No open session" action={<Button asChild size="sm"><Link href="/cashier">Open session</Link></Button>} />}
        </Section>}
        {s?.my_transactions && <Section title="Today's transactions" className="xl:col-span-2">
          <Table><THead><TR><TH>Receipt</TH><TH>Type</TH><TH>Method</TH><TH>Status</TH><TH className="text-right">Amount</TH></TR></THead>
            <TBody>{s.my_transactions.map((t) => <TR key={t.receipt}><TD>{t.receipt}</TD><TD>{t.type}</TD><TD>{t.method}</TD><TD><StatusBadge status={t.status} /></TD><TD className="text-right"><Money value={t.amount} /></TD></TR>)}</TBody></Table>
        </Section>}
        {s?.cashiers && <Section title="Cashier status"><Table><THead><TR><TH>Session</TH><TH>Cashier</TH><TH>Status</TH><TH className="text-right">Expected</TH></TR></THead>
          <TBody>{s.cashiers.length === 0 ? <TR><TD colSpan={4} className="text-muted-foreground">No open sessions</TD></TR> :
            s.cashiers.map((c) => <TR key={c.session}><TD>{c.session}</TD><TD>{c.cashier}</TD><TD><StatusBadge status={c.status} /></TD><TD className="text-right"><Money value={c.expected} currency={c.currency} /></TD></TR>)}</TBody></Table></Section>}
        {s?.recent_payments && <Section title="Recent transactions" actions={<Button asChild size="sm" variant="ghost"><Link href="/payments">All payments</Link></Button>}>
          <Table><TBody>{s.recent_payments.map((p) => <TR key={p.id}><TD><Link className="text-primary hover:underline" href={`/payments/${p.id}`}>{p.receipt}</Link><p className="text-xs text-muted-foreground">{p.type} · {p.method}</p></TD>
            <TD><StatusBadge status={p.status} /></TD><TD className="text-right"><Money value={p.amount} currency={p.currency} /></TD></TR>)}</TBody></Table></Section>}
        {s?.recent_activity && <Section title="Recent activity" actions={<Button asChild size="sm" variant="ghost"><Link href="/audit">Audit log</Link></Button>}>
          <ul className="space-y-2 text-sm">{s.recent_activity.map((a, i) => <li key={i} className="flex justify-between gap-2"><span className="truncate"><b className="font-medium">{a.user ?? "system"}</b> · {a.action}</span>
            <span className="shrink-0 text-xs text-muted-foreground">{new Date(a.at).toLocaleTimeString()}{a.outcome !== "SUCCESS" && <Badge tone="danger" className="ml-1">{a.outcome}</Badge>}</span></li>)}</ul></Section>}
      </div>
    </>
  );
}
