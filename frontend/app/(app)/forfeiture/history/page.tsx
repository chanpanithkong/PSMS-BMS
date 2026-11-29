"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import type { ColumnDef } from "@tanstack/react-table";
import { Badge } from "@/components/ui/primitives";
import { DataTable, Money, PageHeader } from "@/components/common";

interface D { disposal_number: string; item_number: string; item_id: string; method: string; disposed_at: string; sale_price: string; costs: string; proceeds: string; currency: string; outstanding_apportioned: string; surplus_deficit: string; surplus_handling: string; receipt_number: string }
const cols: ColumnDef<D, unknown>[] = [
  { header: "Disposal", accessorKey: "disposal_number" },
  { header: "Item", cell: ({ row }) => <Link className="text-primary hover:underline" href={`/items/${row.original.item_id}`}>{row.original.item_number}</Link> },
  { header: "Method", accessorKey: "method" }, { header: "Date", accessorKey: "disposed_at" },
  { header: "Sale price", cell: ({ row }) => <Money value={row.original.sale_price} currency={row.original.currency} /> },
  { header: "Costs", cell: ({ row }) => <Money value={row.original.costs} currency={row.original.currency} /> },
  { header: "Outstanding (apportioned)", cell: ({ row }) => <Money value={row.original.outstanding_apportioned} currency={row.original.currency} /> },
  { header: "Surplus / deficit", cell: ({ row }) => <span className="flex items-center gap-1"><Money value={row.original.surplus_deficit} currency={row.original.currency} />
    {row.original.surplus_handling === "PENDING_POLICY" && <Badge tone="warning">{tr("Policy pending")}</Badge>}</span> },
  { header: "Receipt", accessorKey: "receipt_number" },
];

export default function DisposalHistory() {
  return (
    <>
      <PageHeader title={tr("Disposal history")} crumbs={[{ label: "Forfeiture & disposal" }, { label: "History" }]}
        description={tr("Surplus/deficit = proceeds − costs − outstanding balance at forfeiture, apportioned by assessed value (RPT-11). Surplus amounts are flagged for policy handling (OQ-19).")} />
      <DataTable<D> path="/disposals" columns={cols} />
    </>
  );
}
