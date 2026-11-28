"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { HandCoins } from "lucide-react";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Input, NativeSelect } from "@/components/ui/primitives";
import { DataTable, Money, PageHeader, StatusBadge } from "@/components/common";

interface P { id: string; receipt_number: string; contract_number: string; contract_id: string; customer: { full_name_en: string }; payment_type: string; business_date: string; amount: string; currency: string; method: string; status: string; cashier: string; reversal_pending: boolean }

const cols: ColumnDef<P, unknown>[] = [
  { header: "Receipt", accessorKey: "receipt_number" },
  { header: "Date", accessorKey: "business_date" },
  { header: "Contract", cell: ({ row }) => <Link className="hover:underline" href={`/contracts/${row.original.contract_id}`}>{row.original.contract_number}</Link> },
  { header: "Customer", cell: ({ row }) => row.original.customer.full_name_en },
  { header: "Type", accessorKey: "payment_type" },
  { header: "Method", accessorKey: "method" },
  { header: "Cashier", accessorKey: "cashier" },
  { header: "Status", cell: ({ row }) => <span className="flex gap-1"><StatusBadge status={row.original.status} />{row.original.reversal_pending && <StatusBadge status="PENDING" />}</span> },
  { header: "Amount", cell: ({ row }) => <Money value={row.original.amount} currency={row.original.currency} /> },
];

export default function Payments() {
  const { can } = useSession();
  const [f, setF] = useState({ q: "", date_from: "", date_to: "", method: "", status: "", payment_type: "" });
  const [query, setQuery] = useState({});
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <>
      <PageHeader title={tr("Payment history")} crumbs={[{ label: "Repayments" }, { label: "Payment history" }]} description={tr("Posted payments are never edited or deleted. Reversed payments remain visible.")}
        actions={can("payment.record") && <Button asChild><Link href="/payments/take"><HandCoins /> {tr("Take repayment")}</Link></Button>} />
      <DataTable<P> path="/payments" query={query} columns={cols} rowHref={(r) => `/payments/${r.id}`}
        toolbar={<form className="flex w-full flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); setQuery(Object.fromEntries(Object.entries(f).filter(([, v]) => v))); }}>
          <Input className="w-48" placeholder={tr("Receipt or reference")} value={f.q} onChange={set("q")} aria-label={tr("Receipt or reference")} />
          <Input type="date" className="w-40" value={f.date_from} onChange={set("date_from")} aria-label={tr("From")} />
          <Input type="date" className="w-40" value={f.date_to} onChange={set("date_to")} aria-label={tr("To")} />
          <NativeSelect className="w-40" value={f.method} onChange={set("method")} aria-label={tr("Method")}><option value="">{tr("Any method")}</option>{["CASH", "BANK_TRANSFER", "MOBILE_WALLET", "CARD", "OTHER"].map((m) => <option key={m}>{m}</option>)}</NativeSelect>
          <NativeSelect className="w-36" value={f.payment_type} onChange={set("payment_type")} aria-label={tr("Type")}><option value="">{tr("Any type")}</option>{["REPAYMENT", "RENEWAL", "REDEMPTION"].map((m) => <option key={m}>{m}</option>)}</NativeSelect>
          <NativeSelect className="w-32" value={f.status} onChange={set("status")} aria-label={tr("Status")}><option value="">{tr("Any status")}</option><option>POSTED</option><option>REVERSED</option></NativeSelect>
          <Button variant="secondary">{tr("Filter")}</Button></form>} />
    </>
  );
}
