"use client";
import { t as tr } from "@/lib/i18n";
import { useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { toast } from "sonner";
import { api, errorMessage, newKey } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Input, NativeSelect, Textarea } from "@/components/ui/primitives";
import { DataTable, Field, Money, MoneyInput, PageHeader, ReasonDialog, Section, StatusBadge, useApi } from "@/components/common";
import { useMySession } from "@/components/counter";

interface T { id: string; transfer_number: string; from_type: string; to_type: string; from_session: string | null; to_session: string | null; amount: string; currency: string; status: string; sent_by: string; sent_by_name: string; received_by_name: string | null; created_at: string; reference: string | null }
interface S { id: string; session_number: string; currency: string; cashier: { name: string } }

export default function Transfers() {
  const { me, can } = useSession();
  const my = useMySession();
  const { data: open } = useApi<{ items: S[] }>(can("cash.view") || can("cash.session.view") ? "/cashier-sessions" : null, { status: "OPEN", page_size: 50 });
  const [f, setF] = useState({ from_type: "SESSION", to_type: "VAULT", amount: "", to_session_id: "", reference: "", notes: "" });
  const [cancel, setCancel] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const cur = my?.currency ?? me?.branch.default_currency ?? "USD";
  const cols: ColumnDef<T, unknown>[] = [
    { header: "Transfer", accessorKey: "transfer_number" }, { header: "Created", cell: ({ row }) => new Date(row.original.created_at).toLocaleString() },
    { header: "From", cell: ({ row }) => `${row.original.from_type}${row.original.from_session ? " " + row.original.from_session : ""}` },
    { header: "To", cell: ({ row }) => `${row.original.to_type}${row.original.to_session ? " " + row.original.to_session : ""}` },
    { header: "Amount", cell: ({ row }) => <Money value={row.original.amount} currency={row.original.currency} /> },
    { header: "Sender / receiver", cell: ({ row }) => `${row.original.sent_by_name} / ${row.original.received_by_name ?? "—"}` },
    { header: "Status", cell: ({ row }) => <StatusBadge status={row.original.status} /> },
    { header: "", id: "a", cell: ({ row }) => <div className="flex gap-1">
      {row.original.status === "PENDING" && row.original.sent_by !== me?.id && can("cash.transfer.confirm") && <Button size="sm" onClick={async () => {
        try { await api.post(`/cash-transfers/${row.original.id}/confirm`, {}, newKey()); toast.success(tr("Receipt confirmed")); setTick((t) => t + 1); } catch (e) { toast.error(errorMessage(e)); } }}>{tr("Confirm receipt")}</Button>}
      {["PENDING", "PENDING_APPROVAL"].includes(row.original.status) && (row.original.sent_by === me?.id || can("cash.transfer.approve")) && <Button size="sm" variant="ghost" onClick={() => setCancel(row.original.id)}>{tr("Cancel")}</Button>}</div> },
  ];
  return (
    <>
      <PageHeader title={tr("Cash transfers")} crumbs={[{ label: "Cashier" }, { label: "Transfers" }]}
        description={tr("Transfers are pending until the receiver (a different user) confirms (BR-CSH-003). Transfers above the approved threshold require manager approval first.")} />
      {can("cash.transfer.request") && <Section title={tr("New transfer")} className="mb-4">
        <div className="grid gap-3 md:grid-cols-4">
          <Field label={tr("From")}><NativeSelect value={f.from_type} onChange={(e) => setF({ ...f, from_type: e.target.value })}><option value="SESSION">{tr("My session")} {my ? `(${my.session_number})` : ""}</option><option value="VAULT">{tr("Vault")}</option><option value="BANK">{tr("Bank")}</option></NativeSelect></Field>
          <Field label={tr("To")}><NativeSelect value={f.to_type} onChange={(e) => setF({ ...f, to_type: e.target.value })}><option value="VAULT">{tr("Vault")}</option><option value="BANK">{tr("Bank")}</option><option value="SESSION">{tr("Another session")}</option></NativeSelect></Field>
          {f.to_type === "SESSION" && <Field label={tr("Receiving session")}><NativeSelect value={f.to_session_id} onChange={(e) => setF({ ...f, to_session_id: e.target.value })}><option value="">{tr("Choose…")}</option>
            {open?.items.filter((s) => s.id !== my?.id).map((s) => <option key={s.id} value={s.id}>{s.session_number} · {s.cashier.name}</option>)}</NativeSelect></Field>}
          <Field label={tr("Amount")} required><MoneyInput value={f.amount} onChange={(v) => setF({ ...f, amount: v })} currency={cur} /></Field>
          {(f.from_type === "BANK" || f.to_type === "BANK") && <Field label={tr("Bank reference")} required><Input value={f.reference} onChange={(e) => setF({ ...f, reference: e.target.value })} /></Field>}
          <div className="md:col-span-2"><Field label={tr("Notes")}><Textarea rows={1} value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></Field></div>
        </div>
        <Button className="mt-3" disabled={!f.amount || (f.from_type === "SESSION" && !my)} onClick={async () => {
          try {
            const r = await api.post<T>("/cash-transfers", { from_type: f.from_type, to_type: f.to_type, amount: f.amount, currency: cur, from_session_id: f.from_type === "SESSION" ? my?.id : null,
              to_session_id: f.to_type === "SESSION" ? f.to_session_id : null, reference: f.reference || null, notes: f.notes || null }, newKey());
            toast.success(r.status === "PENDING_APPROVAL" ? "Transfer sent for approval" : "Transfer awaiting receiver confirmation"); setTick((t) => t + 1); setF({ ...f, amount: "" });
          } catch (e) { toast.error(errorMessage(e)); } }}>{tr("Request transfer")}</Button>
      </Section>}
      <DataTable<T> path="/cash-transfers" columns={cols} refreshKey={tick} />
      <ReasonDialog open={!!cancel} onOpenChange={(o) => !o && setCancel(null)} title={tr("Cancel transfer")} onSubmit={async (reason) => { await api.post(`/cash-transfers/${cancel}/cancel`, { reason }); setTick((t) => t + 1); }} />
    </>
  );
}
