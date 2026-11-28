"use client";
import Link from "next/link";
import { TBody, TD, TH, THead, TR, Table } from "@/components/ui/primitives";
import { DL, Money, Section, StatusBadge } from "@/components/common";

export interface SessionDetail {
  id: string; session_number: string; currency: string; business_date: string; opening_amount: string; opening_source: string; status: string; opened_at: string; closed_at: string | null;
  cashier: { id: string; name: string }; drawer: { code: string; name: string }; is_mine: boolean; blind_count: boolean;
  summary: { opening: string; cash_in: string; cash_out: string; expected?: string; by_purpose: { direction: string; purpose: string; amount: string; count: number }[] };
  movements: { id: number; direction: string; purpose: string; amount: string; source_type: string; reference: string | null; occurred_at: string }[];
  reconciliations: { id: string; sequence: number; expected_amount?: string; counted_amount: string; difference: string; tolerance: string | null; status: string; explanation: string | null; approval_request_id: string | null }[];
}
export function SessionView({ s }: { s: SessionDetail }) {
  return (
    <div className="grid gap-4 xl:grid-cols-3">
      <Section title={`Session ${s.session_number}`} actions={<StatusBadge status={s.status} />}>
        <DL cols={2} items={[["Drawer", `${s.drawer.code} · ${s.drawer.name}`], ["Cashier", s.cashier.name], ["Business date", s.business_date], ["Opened", new Date(s.opened_at).toLocaleTimeString()],
          ["Opening float", <Money key="o" value={s.summary.opening} currency={s.currency} />], ["Opening source", s.opening_source],
          ["Cash in", <Money key="i" value={s.summary.cash_in} currency={s.currency} />], ["Cash out", <Money key="u" value={s.summary.cash_out} currency={s.currency} />],
          ["Expected balance", s.blind_count ? <span key="b" className="text-muted-foreground">Hidden (blind count)</span> : <Money key="e" value={s.summary.expected} currency={s.currency} className="font-semibold" />]]} />
      </Section>
      <Section title="By purpose" className="xl:col-span-2"><Table><THead><TR><TH>Direction</TH><TH>Purpose</TH><TH>Count</TH><TH className="text-right">Amount</TH></TR></THead>
        <TBody>{s.summary.by_purpose.map((p) => <TR key={p.direction + p.purpose}><TD>{p.direction}</TD><TD>{p.purpose.replace(/_/g, " ").toLowerCase()}</TD><TD>{p.count}</TD><TD className="text-right"><Money value={p.amount} currency={s.currency} /></TD></TR>)}</TBody></Table></Section>
      <Section title="Cash movements (append-only)" className="xl:col-span-2"><Table><THead><TR><TH>Time</TH><TH>Direction</TH><TH>Purpose</TH><TH>Reference</TH><TH className="text-right">Amount</TH></TR></THead>
        <TBody>{s.movements.map((m) => <TR key={m.id}><TD>{new Date(m.occurred_at).toLocaleTimeString()}</TD><TD>{m.direction}</TD><TD>{m.purpose.replace(/_/g, " ").toLowerCase()}</TD><TD>{m.reference}</TD>
          <TD className={`text-right ${m.direction === "OUT" ? "text-destructive" : ""}`}>{m.direction === "OUT" ? "−" : "+"}<Money value={m.amount} currency={s.currency} /></TD></TR>)}</TBody></Table></Section>
      <Section title="Reconciliations">{s.reconciliations.length === 0 ? <p className="text-sm text-muted-foreground">Not yet closed.</p> : s.reconciliations.map((r) => (
        <div key={r.id} className="mb-3 rounded-md border p-3 text-sm"><div className="flex justify-between"><b>#{r.sequence}</b><StatusBadge status={r.status} /></div>
          <DL cols={2} items={[["Expected", r.expected_amount ? <Money key="e" value={r.expected_amount} currency={s.currency} /> : "—"], ["Counted", <Money key="c" value={r.counted_amount} currency={s.currency} />],
            ["Difference", <Money key="d" value={r.difference} currency={s.currency} className={r.difference.startsWith("-") ? "text-destructive" : ""} />], ["Tolerance", r.tolerance]]} />
          {r.explanation && <p className="mt-1 text-xs text-muted-foreground">{r.explanation}</p>}
          {r.approval_request_id && <Link className="text-xs text-primary underline" href={`/approvals/${r.approval_request_id}`}>Approval request</Link>}</div>))}</Section>
    </div>
  );
}

