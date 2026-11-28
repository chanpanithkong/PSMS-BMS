"use client";
import { t as tr } from "@/lib/i18n";
import { useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { Button } from "@/components/ui/button";
import { Input, NativeSelect } from "@/components/ui/primitives";
import { DataTable, Money, PageHeader, StatusBadge } from "@/components/common";

interface S { id: string; session_number: string; business_date: string; currency: string; status: string; cashier: { name: string }; drawer: { code: string }; summary: { opening: string; cash_in: string; cash_out: string; expected?: string } }
const cols: ColumnDef<S, unknown>[] = [
  { header: "Session", accessorKey: "session_number" }, { header: "Date", accessorKey: "business_date" }, { header: "Cashier", cell: ({ row }) => row.original.cashier.name },
  { header: "Drawer", cell: ({ row }) => row.original.drawer.code }, { header: "Status", cell: ({ row }) => <StatusBadge status={row.original.status} /> },
  { header: "Opening", cell: ({ row }) => <Money value={row.original.summary.opening} currency={row.original.currency} /> },
  { header: "In", cell: ({ row }) => <Money value={row.original.summary.cash_in} currency={row.original.currency} /> },
  { header: "Out", cell: ({ row }) => <Money value={row.original.summary.cash_out} currency={row.original.currency} /> },
  { header: "Expected", cell: ({ row }) => row.original.summary.expected ? <Money value={row.original.summary.expected} currency={row.original.currency} /> : "Hidden" },
];

export default function Sessions() {
  const [f, setF] = useState({ business_date: "", status: "" });
  const [q, setQ] = useState({});
  return (
    <>
      <PageHeader title={tr("Session history")} crumbs={[{ label: "Cashier" }, { label: "Session history" }]} description={tr("Cashiers see their own sessions; managers, accountants and auditors see all.")} />
      <DataTable<S> path="/cashier-sessions" query={q} columns={cols} rowHref={(r) => `/cashier/sessions/${r.id}`}
        toolbar={<form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); setQ(Object.fromEntries(Object.entries(f).filter(([, v]) => v))); }}>
          <Input type="date" className="w-40" value={f.business_date} onChange={(e) => setF({ ...f, business_date: e.target.value })} aria-label={tr("Business date")} />
          <NativeSelect className="w-44" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })} aria-label={tr("Status")}><option value="">{tr("Any status")}</option>{["OPEN", "PENDING_OPENING", "PENDING_APPROVAL", "CLOSED", "REOPENED", "CANCELLED"].map((s) => <option key={s}>{s}</option>)}</NativeSelect>
          <Button variant="secondary">{tr("Filter")}</Button></form>} />
    </>
  );
}
