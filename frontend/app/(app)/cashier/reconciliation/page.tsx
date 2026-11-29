"use client";
import { t as tr } from "@/lib/i18n";
import { useState } from "react";
import { useSession } from "@/lib/session";
import { Input, TBody, TD, TH, THead, TR, Table } from "@/components/ui/primitives";
import { EmptyState, ErrorState, Money, PageHeader, Section, StatusBadge, useApi } from "@/components/common";

interface R { columns: string[]; rows: Record<string, string>[]; generated_at: string }

export default function Reconciliation() {
  const { me } = useSession();
  const [date, setDate] = useState(me?.business_date ?? "");
  const { data, error, reload } = useApi<R>("/reconciliations/daily", { business_date: date || undefined });
  return (
    <>
      <PageHeader title={tr("Daily cash reconciliation")} crumbs={[{ label: "Cashier" }, { label: "Reconciliation" }]}
        description={tr("Expected = opening + Σ in − Σ out; difference = counted − expected (RPT-12). Cash payments posted per session must equal session receipts.")}
        actions={<Input type="date" className="w-44" value={date} onChange={(e) => setDate(e.target.value)} aria-label={tr("Business date")} />} />
      {error && <ErrorState error={error} retry={reload} />}
      <Section title={tr("Sessions on {date}", { date })}>
        {!data?.rows.length ? <EmptyState title={tr("No sessions on this date")} /> : <Table><THead><TR>{["Session", "Cashier", "Opening", "Receipts", "Disbursed", "Refunds/reversals", "Transfers in", "Transfers out", "Expected", "Counted", "Difference", "Status", "Approval", "Cash payments posted"].map((h) => <TH key={h}>{tr(h)}</TH>)}</TR></THead>
          <TBody>{data.rows.map((r) => <TR key={r.session} className={r.difference && r.difference !== "0.0000" ? "bg-warning/5" : ""}>
            <TD className="font-medium">{r.session}</TD><TD>{r.cashier}</TD>
            {["opening", "receipts", "disbursements", "refunds_reversals", "transfers_in", "transfers_out", "expected", "counted", "difference"].map((k) => <TD key={k} className="text-right"><Money value={r[k]} currency={r.currency} /></TD>)}
            <TD><StatusBadge status={r.status} /></TD><TD><StatusBadge status={r.approval} /></TD><TD className="text-right"><Money value={r.cash_payments_posted} currency={r.currency} /></TD></TR>)}</TBody></Table>}
      </Section>
    </>
  );
}
