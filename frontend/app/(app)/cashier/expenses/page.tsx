"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { Receipt } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage, newKey } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Input, NativeSelect, Textarea } from "@/components/ui/primitives";
import { DataTable, Field, Money, MoneyInput, PageHeader, ReasonDialog, Section, StatusBadge, useApi } from "@/components/common";
import { useMySession } from "@/components/counter";

interface E { id: string; expense_number: string; category_code: string; category_name: string; description: string; payee: string | null; amount: string; currency: string;
  receipt_reference: string; business_date: string; status: string; approval_request_id: string | null; recorded_by: string; recorded_by_name: string | null; session_number: string | null; created_at: string }
interface Cat { code: string; name: string }

export default function Expenses() {
  const { me, can } = useSession();
  const my = useMySession();
  const { data: cats } = useApi<Cat[]>("/expense-categories");
  const empty = { category_code: "", amount: "", receipt_reference: "", description: "", payee: "" };
  const [f, setF] = useState(empty);
  const [busy, setBusy] = useState(false);
  const [tick, setTick] = useState(0);
  const [cancel, setCancel] = useState<string | null>(null);
  const key = useRef(newKey());
  const cur = my?.currency ?? me?.branch.default_currency ?? "USD";
  const cols: ColumnDef<E, unknown>[] = [
    { header: "Expense", accessorKey: "expense_number" }, { header: "Date", accessorKey: "business_date" },
    { header: "Category", accessorKey: "category_name" },
    { header: "Description", cell: ({ row }) => <span>{row.original.description}{row.original.payee && <span className="text-muted-foreground"> · {row.original.payee}</span>}</span> },
    { header: "Receipt", accessorKey: "receipt_reference" },
    { header: "Amount", cell: ({ row }) => <Money value={row.original.amount} currency={row.original.currency} /> },
    { header: "Recorded by", cell: ({ row }) => `${row.original.recorded_by_name ?? "—"}${row.original.session_number ? ` (${row.original.session_number})` : ""}` },
    { header: "Status", cell: ({ row }) => <StatusBadge status={row.original.status} /> },
    { header: "", id: "a", cell: ({ row }) => row.original.status === "PENDING_APPROVAL" && <div className="flex gap-1">
      {row.original.approval_request_id && <Button asChild size="sm" variant="ghost"><Link href={`/approvals/${row.original.approval_request_id}`}>{tr("Approval")}</Link></Button>}
      {row.original.recorded_by === me?.id && can("expense.record") && <Button size="sm" variant="ghost" onClick={() => setCancel(row.original.id)}>{tr("Cancel")}</Button>}</div> },
  ];
  const submit = async () => {
    setBusy(true);
    try {
      const r = await api.post<E>("/expenses", { ...f, payee: f.payee || null, currency: cur, cashier_session_id: my?.id ?? null }, key.current);
      toast[r.status === "POSTED" ? "success" : "warning"](r.status === "POSTED" ? `Expense ${r.expense_number} paid from your drawer` : `Expense ${r.expense_number} sent for manager approval; no cash has left the drawer yet`);
      setF(empty); key.current = newKey(); setTick((t) => t + 1);
    } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); }
  };
  return (
    <>
      <PageHeader title={tr("Operating expenses")} crumbs={[{ label: "Cashier" }, { label: "Operating expenses" }]}
        description={tr("Petty-cash expenses paid from your open session, kept separate from loan and income movements. A receipt reference is required; expenses above the approved threshold need a manager before cash leaves the drawer (FR-CSH-006).")} />
      {can("expense.record") && <Section title={tr("Record an expense")} description={my ? tr("Session {n} · {cur}", { n: my.session_number, cur }) : undefined}>
        {cats && !cats.length && <Alert tone="warning" className="mb-3">{tr("Expense categories have not been configured and approved (Settings → Policies → expense.categories).")}</Alert>}
        {my === null && <Alert tone="info" className="mb-3">{tr("Open a cashier session to pay expenses from your drawer.")} <Link className="text-primary underline" href="/cashier">{tr("My session")}</Link></Alert>}
        <div className="grid max-w-4xl gap-3 sm:grid-cols-3">
          <Field label={tr("Category")} required><NativeSelect value={f.category_code} onChange={(e) => setF({ ...f, category_code: e.target.value })}><option value="">{tr("Choose…")}</option>
            {cats?.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}</NativeSelect></Field>
          <Field label={tr("Amount")} required><MoneyInput value={f.amount} onChange={(v) => setF({ ...f, amount: v })} currency={cur} /></Field>
          <Field label={tr("Receipt reference")} required hint={tr("Supplier invoice or receipt number")}><Input value={f.receipt_reference} onChange={(e) => setF({ ...f, receipt_reference: e.target.value })} /></Field>
          <div className="sm:col-span-2"><Field label={tr("Description")} required><Textarea rows={2} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field></div>
          <Field label={tr("Paid to")}><Input value={f.payee} onChange={(e) => setF({ ...f, payee: e.target.value })} /></Field>
        </div>
        <Button className="mt-4" disabled={busy || !my || !f.category_code || !f.amount || !f.receipt_reference.trim() || f.description.trim().length < 3} onClick={submit}><Receipt /> {tr("Record expense")}</Button>
      </Section>}
      <DataTable<E> path="/expenses" columns={cols} refreshKey={tick} />
      <ReasonDialog open={!!cancel} onOpenChange={(o) => !o && setCancel(null)} title={tr("Cancel expense")} description={tr("Only an expense still awaiting approval can be cancelled; no cash has moved.")}
        onSubmit={async (reason) => { await api.post(`/expenses/${cancel}/cancel`, { reason }); toast.success(tr("Expense cancelled")); setTick((t) => t + 1); }} />
    </>
  );
}
