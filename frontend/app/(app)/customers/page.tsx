"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { Plus } from "lucide-react";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Input, NativeSelect } from "@/components/ui/primitives";
import { DataTable, EmptyState, PageHeader, StatusBadge } from "@/components/common";

interface CustomerRow { id: string; customer_number: string; full_name_en: string; full_name_km: string | null; primary_phone: string | null; masked_id: string | null; status: string; created_at: string }

const cols: ColumnDef<CustomerRow, unknown>[] = [
  { header: "Number", accessorKey: "customer_number" },
  { header: "Name", cell: ({ row }) => <span>{row.original.full_name_en}{row.original.full_name_km && <span className="block text-xs text-muted-foreground">{row.original.full_name_km}</span>}</span> },
  { header: "Phone", accessorKey: "primary_phone" },
  { header: "ID", cell: ({ row }) => <span className="tabular text-muted-foreground">{row.original.masked_id ?? "—"}</span> },
  { header: "Status", cell: ({ row }) => <StatusBadge status={row.original.status} /> },
  { header: "Registered", cell: ({ row }) => row.original.created_at?.slice(0, 10) },
];

export default function Customers() {
  const { can } = useSession();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [query, setQuery] = useState<{ q?: string; status?: string }>({});
  return (
    <>
      <PageHeader title={tr("Customers")} crumbs={[{ label: "Customers" }]} description={tr("Search by customer number, name (Latin or Khmer), phone, contract or ticket number.")}
        actions={can("customer.create") && <Button asChild><Link href="/customers/new"><Plus /> {tr("Register customer")}</Link></Button>} />
      <DataTable<CustomerRow> path="/customers" query={query} columns={cols} rowHref={(r) => `/customers/${r.id}`}
        empty={<EmptyState title={tr("No customers found")} action={can("customer.create") && <Button asChild size="sm"><Link href="/customers/new">{tr("Register customer")}</Link></Button>} />}
        toolbar={<form className="flex w-full flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); setQuery({ q: q.trim().length >= 2 ? q.trim() : undefined, status: status || undefined }); }}>
          <Input className="max-w-sm" placeholder={tr("Search (min. 2 characters)")} value={q} onChange={(e) => setQ(e.target.value)} aria-label={tr("Search customers")} />
          <NativeSelect className="w-40" value={status} onChange={(e) => setStatus(e.target.value)} aria-label={tr("Status")}>
            <option value="">{tr("All statuses")}</option>{["ACTIVE", "RESTRICTED", "BLOCKED", "INACTIVE", "DECEASED"].map((s) => <option key={s}>{s}</option>)}</NativeSelect>
          <Button type="submit" variant="secondary">{tr("Search")}</Button></form>} />
    </>
  );
}
