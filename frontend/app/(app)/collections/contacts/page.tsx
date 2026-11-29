"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import type { ColumnDef } from "@tanstack/react-table";
import { DataTable, PageHeader } from "@/components/common";

interface L { id: string; contract_id: string | null; contract_number: string | null; channel: string; outcome: string; notes: string | null; contacted_at: string; user: string }

const cols: ColumnDef<L, unknown>[] = [
  { header: "When", cell: ({ row }) => new Date(row.original.contacted_at).toLocaleString() },
  { header: "Contract", cell: ({ row }) => row.original.contract_id ? <Link className="text-primary hover:underline" href={`/contracts/${row.original.contract_id}`}>{row.original.contract_number}</Link> : "—" },
  { header: "Channel", accessorKey: "channel" }, { header: "Outcome", accessorKey: "outcome" },
  { header: "Notes", cell: ({ row }) => <span className="line-clamp-2 max-w-md">{row.original.notes}</span> }, { header: "Staff", accessorKey: "user" },
];

export default function Contacts() {
  return (
    <>
      <PageHeader title={tr("Customer contact logs")} crumbs={[{ label: "Collections" }, { label: "Contact logs" }]} description={tr("Contact attempts are evidence for collections and forfeiture review (FR-MAT-007).")} />
      <DataTable<L> path="/contact-logs" columns={cols} />
    </>
  );
}
