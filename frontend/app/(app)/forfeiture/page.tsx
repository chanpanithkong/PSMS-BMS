"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Badge, Dialog, DialogContent, Input, Textarea } from "@/components/ui/primitives";
import { DataTable, DL, EmptyState, ErrorState, Field, Money, PageHeader, RuleList, Section, StatusBadge, useApi } from "@/components/common";
import type { ContractSummary } from "@/components/counter";

interface Elig { eligible: boolean; checks: { rule_id: string; ok: boolean; message: string }[]; evidence: Record<string, unknown> }
interface Row extends ContractSummary { eligibility: Elig }
interface Review { id: string; contract_id: string; contract_number: string; status: string; legal_check_reference: string | null; outstanding_at_forfeiture: Record<string, string> | null; approval_request_id: string | null; created_at: string }

export default function Forfeiture() {
  const { can } = useSession();
  const { data, error, reload } = useApi<{ policy: Record<string, unknown> | null; contracts: Row[] }>("/forfeiture/eligible");
  const [sel, setSel] = useState<Row | null>(null);
  const [f, setF] = useState({ legal: "", notes: "" });
  const [tick, setTick] = useState(0);
  const rcols: ColumnDef<Review, unknown>[] = [
    { header: "Contract", cell: ({ row }) => <Link className="text-primary hover:underline" href={`/contracts/${row.original.contract_id}`}>{row.original.contract_number}</Link> },
    { header: "Opened", cell: ({ row }) => row.original.created_at.slice(0, 10) }, { header: "Legal check", accessorKey: "legal_check_reference" },
    { header: "Status", cell: ({ row }) => <StatusBadge status={row.original.status} /> },
    { header: "Outstanding at forfeiture", cell: ({ row }) => row.original.outstanding_at_forfeiture?.total ?? "—" },
    { header: "", id: "a", cell: ({ row }) => row.original.approval_request_id && <Link className="text-xs text-primary underline" href={`/approvals/${row.original.approval_request_id}`}>{tr("Approval")}</Link> },
  ];
  return (
    <>
      <PageHeader title={tr("Forfeiture review")} crumbs={[{ label: "Forfeiture & disposal" }, { label: "Review" }]}
        description={tr("An overdue contract is never forfeited automatically. Review requires elapsed days after grace, delivered notices, the waiting period, no active arrangement, a legal-check reference and owner approval (BR-FOR-001).")} />
      {error && <ErrorState error={error} retry={reload} />}
      {data && !data.policy && <Alert tone="warning" className="mb-4" title={tr("Forfeiture disabled")}>{tr("The forfeiture policy has not been configured and approved by the business owner and legal adviser (FR-CFG-011, OQ-05).")} <Link className="underline" href="/settings/policies">{tr("Policies")}</Link></Alert>}
      {data?.policy && <Section title={tr("Approved policy")} className="mb-4"><DL cols={4} items={Object.entries(data.policy).map(([k, v]) => [k.replace(/_/g, " "), Array.isArray(v) ? v.join(", ") : String(v)])} /></Section>}
      <Section title={tr("Overdue contracts and eligibility")}>
        {!data?.contracts.length ? <EmptyState title={tr("No overdue contracts")} /> : <div className="space-y-2">{data.contracts.map((c) => (
          <div key={c.id} className="flex flex-wrap items-center justify-between gap-3 rounded-lg border p-3">
            <div><Link className="font-medium text-primary hover:underline" href={`/contracts/${c.id}`}>{c.contract_number}</Link> · {c.customer.full_name_en}
              <p className="text-xs text-muted-foreground">{tr("Grace ended {d} · {n} days overdue · payoff", { d: c.grace_end_date, n: c.days_overdue })} <Money value={c.quote?.total} currency={c.currency} /></p></div>
            <div className="flex items-center gap-2"><StatusBadge status={c.status} />{c.eligibility.eligible ? <Badge tone="danger">{tr("Eligible for review")}</Badge> : <Badge tone="outline">{tr("Not eligible")}</Badge>}
              <Button size="sm" variant="outline" onClick={() => setSel(c)}>{tr("Evidence")}</Button></div>
          </div>))}</div>}
      </Section>
      <Section title={tr("Forfeiture reviews")} className="mt-4"><DataTable<Review> path="/forfeiture/reviews" columns={rcols} refreshKey={tick} /></Section>
      <Dialog open={!!sel} onOpenChange={(o) => !o && setSel(null)}><DialogContent wide title={`${tr("Eligibility evidence")} — ${sel?.contract_number}`}>
        {sel && <><RuleList items={sel.eligibility.checks} />
          <pre className="max-h-40 overflow-auto rounded-md bg-muted p-3 text-xs">{JSON.stringify(sel.eligibility.evidence, null, 2)}</pre>
          {sel.eligibility.eligible && sel.status === "ACTIVE" && can("forfeiture.request") && <>
            <Field label={tr("Legal-check confirmation reference")} required><Input value={f.legal} onChange={(e) => setF({ ...f, legal: e.target.value })} /></Field>
            <Field label={tr("Notes")}><Textarea value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></Field>
            <Alert tone="info">{tr("Opening a review sends a FORFEITURE request to the owner. A customer payment before approval cancels the review (BR-FOR-003).")}</Alert>
            <div className="flex justify-end"><Button variant="destructive" disabled={f.legal.length < 2} onClick={async () => {
              try { await api.post(`/contracts/${sel.id}/forfeiture-reviews`, { legal_check_reference: f.legal, notes: f.notes || null }); toast.success(tr("Review opened and sent for owner approval")); setSel(null); reload(); setTick((t) => t + 1); }
              catch (e) { toast.error(errorMessage(e)); } }}>{tr("Open forfeiture review")}</Button></div></>}
        </>}
      </DialogContent></Dialog>
    </>
  );
}
