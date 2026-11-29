"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { Button } from "@/components/ui/button";
import { Input, NativeSelect } from "@/components/ui/primitives";
import { DataTable, PageHeader } from "@/components/common";

interface M { id: number; item_id: string; item_number: string; type: string; from: string | null; to: string | null; reason: string | null; status_before: string | null; status_after: string | null; by: string; at: string }
const cols: ColumnDef<M, unknown>[] = [
  { header: "When", cell: ({ row }) => new Date(row.original.at).toLocaleString() },
  { header: "Item", cell: ({ row }) => <Link className="text-primary hover:underline" href={`/items/${row.original.item_id}`}>{row.original.item_number}</Link> },
  { header: "Movement", accessorKey: "type" }, { header: "From", cell: ({ row }) => row.original.from ?? "—" }, { header: "To", cell: ({ row }) => row.original.to ?? "—" },
  { header: "Status", cell: ({ row }) => <span className="text-xs">{row.original.status_before} → {row.original.status_after}</span> },
  { header: "By", accessorKey: "by" }, { header: "Reason", cell: ({ row }) => <span className="line-clamp-1 max-w-xs">{row.original.reason}</span> },
];

export default function Movements() {
  const [f, setF] = useState({ date_from: "", date_to: "", movement_type: "" });
  const [q, setQ] = useState({});
  return (
    <>
      <PageHeader title={tr("Item movements")} crumbs={[{ label: "Inventory" }, { label: "Movements" }]} description="Append-only custody movements across all items. Record moves from an item's page." />
      <DataTable<M> path="/movements" query={q} columns={cols}
        toolbar={<form className="flex flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); setQ(Object.fromEntries(Object.entries(f).filter(([, v]) => v))); }}>
          <Input type="date" className="w-40" value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} aria-label={tr("From")} />
          <Input type="date" className="w-40" value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} aria-label={tr("To")} />
          <NativeSelect className="w-48" value={f.movement_type} onChange={(e) => setF({ ...f, movement_type: e.target.value })} aria-label={tr("Type")}><option value="">{tr("All types")}</option>
            {["INTAKE", "TRANSFER", "RETRIEVE", "RETURN_TO_LOCATION", "RELEASE", "FORFEIT", "DISPOSAL_HANDOVER", "COUNT_CORRECTION", "INCIDENT", "RELEASE_REVERSAL"].map((t) => <option key={t}>{t}</option>)}</NativeSelect>
          <Button variant="secondary">{tr("Filter")}</Button></form>} />
    </>
  );
}
