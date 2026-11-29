"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Checkbox, Dialog, DialogContent, Input, Label, NativeSelect, Textarea } from "@/components/ui/primitives";
import { DataTable, Field, Money, StatusBadge } from "@/components/common";
import type { ContractSummary } from "@/components/counter";

export interface CollectionRow extends ContractSummary {
  phone: string | null; last_contact: { at: string; channel: string; outcome: string } | null; notices: Record<string, number>; arrangement_until: string | null;
}

type Mode = "contact" | "notice" | "arrangement";

export function CollectionsTable({ path, query, overdue }: { path: string; query: Record<string, string | number | boolean | undefined>; overdue?: boolean }) {
  const { can } = useSession();
  const [row, setRow] = useState<CollectionRow | null>(null);
  const [mode, setMode] = useState<Mode>("contact");
  const [f, setF] = useState({ channel: "PHONE", outcome: "", notes: "", notice_type: overdue ? "OVERDUE" : "MATURITY", delivery_method: "HAND", delivered: false, evidence: "", until: "", terms: "" });
  const [tick, setTick] = useState(0);
  const [busy, setBusy] = useState(false);
  const open = (r: CollectionRow, m: Mode) => { setRow(r); setMode(m); };
  const cols: ColumnDef<CollectionRow, unknown>[] = [
    { header: "Contract", cell: ({ row: r }) => r.original.contract_number },
    { header: "Customer", cell: ({ row: r }) => <span>{r.original.customer.full_name_en}<span className="block text-xs text-muted-foreground">{r.original.phone}</span></span> },
    { header: "Maturity", cell: ({ row: r }) => r.original.maturity_date },
    { header: "Grace end", cell: ({ row: r }) => r.original.grace_end_date },
    { header: overdue ? "Days overdue" : "Days to maturity", cell: ({ row: r }) => overdue ? r.original.days_overdue : r.original.days_to_maturity },
    { header: "Condition", cell: ({ row: r }) => <StatusBadge status={r.original.condition} /> },
    { header: "Payoff today", cell: ({ row: r }) => <Money value={r.original.quote?.total} currency={r.original.currency} /> },
    { header: "Notices", cell: ({ row: r }) => Object.entries(r.original.notices).map(([k, n]) => `${k.toLowerCase()} ×${n}`).join(", ") || "—" },
    { header: "Last contact", cell: ({ row: r }) => r.original.last_contact ? <span className="text-xs">{r.original.last_contact.at.slice(0, 10)} · {r.original.last_contact.outcome}</span> : "—" },
    { header: "", id: "act", cell: ({ row: r }) => <div className="flex gap-1">
      {can("collections.record") && <Button size="sm" variant="outline" onClick={() => open(r.original, "contact")}>{tr("Log contact")}</Button>}
      {can("notice.issue") && <Button size="sm" variant="outline" onClick={() => open(r.original, "notice")}>{tr("Notice")}</Button>}
      {can("collections.arrangement") && <Button size="sm" variant="ghost" onClick={() => open(r.original, "arrangement")}>{tr("Arrangement")}</Button>}</div> },
  ];
  const submit = async () => {
    if (!row) return;
    setBusy(true);
    try {
      if (mode === "contact") await api.post(`/contracts/${row.id}/contact-logs`, { channel: f.channel, outcome: f.outcome, notes: f.notes || null });
      if (mode === "notice") await api.post(`/contracts/${row.id}/notices`, { notice_type: f.notice_type, delivery_method: f.delivery_method, delivered: f.delivered, delivery_evidence: f.evidence || null });
      if (mode === "arrangement") await api.post(`/contracts/${row.id}/arrangements`, { until: f.until, terms: f.terms });
      toast.success(mode === "arrangement" ? "Arrangement sent for approval" : "Recorded"); setRow(null); setTick((t) => t + 1);
    } catch (e) { toast.error((e as Error).message); } finally { setBusy(false); }
  };
  return (
    <>
      <DataTable<CollectionRow> path={path} query={query} columns={cols} rowHref={(r) => `/contracts/${r.id}`} refreshKey={tick} />
      <Dialog open={!!row} onOpenChange={(o) => !o && setRow(null)}>
        <DialogContent title={{ contact: "Record contact attempt", notice: "Generate customer notice", arrangement: "Payment arrangement hold" }[mode]}
          description={row ? `${row.contract_number} · ${row.customer.full_name_en}` : undefined}>
          {mode === "contact" && <div className="grid gap-3">
            <Field label={tr("Channel")}><NativeSelect value={f.channel} onChange={(e) => setF({ ...f, channel: e.target.value })}>{["PHONE", "SMS", "VISIT", "LETTER", "EMAIL", "OTHER"].map((x) => <option key={x}>{x}</option>)}</NativeSelect></Field>
            <Field label={tr("Outcome")} required><Input placeholder="e.g. Promised to pay, No answer" value={f.outcome} onChange={(e) => setF({ ...f, outcome: e.target.value })} /></Field>
            <Field label={tr("Notes")}><Textarea value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></Field></div>}
          {mode === "notice" && <div className="grid gap-3">
            <Field label={tr("Notice type")}><NativeSelect value={f.notice_type} onChange={(e) => setF({ ...f, notice_type: e.target.value })}>{["MATURITY", "OVERDUE", "FINAL_PRE_FORFEITURE", "OTHER"].map((x) => <option key={x}>{x}</option>)}</NativeSelect></Field>
            <Field label={tr("Delivery method")}><NativeSelect value={f.delivery_method} onChange={(e) => setF({ ...f, delivery_method: e.target.value })}>{["HAND", "POST", "SMS", "EMAIL", "PHONE", "OTHER"].map((x) => <option key={x}>{x}</option>)}</NativeSelect></Field>
            <Label className="flex items-center gap-2"><Checkbox checked={f.delivered} onCheckedChange={(v) => setF({ ...f, delivered: !!v })} /> {tr("Delivery confirmed now")}</Label>
            {f.delivered && <Field label={tr("Delivery evidence")} required><Input value={f.evidence} onChange={(e) => setF({ ...f, evidence: e.target.value })} placeholder={tr("e.g. Signed copy, tracking number")} /></Field>}
            <p className="text-xs text-muted-foreground">{tr("The notice PDF is generated from the active template and linked to the contract. Required notices must be delivered before forfeiture review (BR-FOR-002).")}</p></div>}
          {mode === "arrangement" && <div className="grid gap-3">
            <Field label={tr("Hold until")} required><Input type="date" value={f.until} onChange={(e) => setF({ ...f, until: e.target.value })} /></Field>
            <Field label={tr("Arrangement terms")} required><Textarea value={f.terms} onChange={(e) => setF({ ...f, terms: e.target.value })} /></Field>
            <p className="text-xs text-muted-foreground">{tr("An approved arrangement suspends forfeiture eligibility until the date (FR-MAT-009).")}</p></div>}
          <div className="flex justify-end gap-2"><Button variant="outline" onClick={() => setRow(null)}>{tr("Cancel")}</Button>
            <Button disabled={busy || (mode === "contact" && f.outcome.length < 2) || (mode === "notice" && f.delivered && f.evidence.length < 3) || (mode === "arrangement" && (!f.until || f.terms.length < 3))} onClick={submit}>{tr("Save")}</Button></div>
        </DialogContent>
      </Dialog>
    </>
  );
}

export function NoticeLink({ id }: { id: string }) {
  return <Link className="text-primary underline" href={`/contracts/${id}`}>{tr("Open contract")}</Link>;
}
