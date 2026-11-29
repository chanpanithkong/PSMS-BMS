"use client";
import { t as tr } from "@/lib/i18n";
import { useState } from "react";
import { locationOptions } from "@/lib/locations";
import type { ColumnDef } from "@tanstack/react-table";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input, NativeSelect } from "@/components/ui/primitives";
import { DataTable, EmptyState, PageHeader, useApi } from "@/components/common";
import type { ItemRow } from "@/components/columns";

export default function Intake() {
  const { data: locs } = useApi<{ id: string; code: string; name: string; parent_id: string | null; is_active: boolean }[]>("/storage-locations");
  const [sel, setSel] = useState<Record<string, { loc: string; seal: string }>>({});
  const [tick, setTick] = useState(0);
  const cols: ColumnDef<ItemRow, unknown>[] = [
    { header: "Item", accessorKey: "item_number" },
    { header: "Description", cell: ({ row }) => row.original.description },
    { header: "Contract", cell: ({ row }) => row.original.contract?.number },
    { header: "Location", cell: ({ row }) => <NativeSelect className="w-44" value={sel[row.original.id]?.loc ?? ""} aria-label={tr("Location")}
      onChange={(e) => setSel({ ...sel, [row.original.id]: { seal: sel[row.original.id]?.seal ?? "", loc: e.target.value } })}>
      <option value="">{tr("Choose…")}</option>{locationOptions(locs).map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}</NativeSelect> },
    { header: "Seal / bag", cell: ({ row }) => <Input className="w-32" value={sel[row.original.id]?.seal ?? ""} aria-label={tr("Seal number")}
      onChange={(e) => setSel({ ...sel, [row.original.id]: { loc: sel[row.original.id]?.loc ?? "", seal: e.target.value } })} /> },
    { header: "", id: "a", cell: ({ row }) => <Button size="sm" disabled={!sel[row.original.id]?.loc} onClick={async () => {
      try {
        const r = await api.post<{ warning?: string }>(`/items/${row.original.id}/intake`, { location_id: sel[row.original.id].loc, seal_number: sel[row.original.id].seal || null });
        toast.success(tr("{n} received into custody", { n: row.original.item_number })); if (r.warning) toast.warning(r.warning); setTick((t) => t + 1);
      } catch (e) { toast.error(errorMessage(e)); } }}>{tr("Confirm intake")}</Button> },
  ];
  return (
    <>
      <PageHeader title={tr("Intake tasks")} crumbs={[{ label: "Inventory" }, { label: "Intake tasks" }]} description={tr("Confirm physical receipt, seal/bag number and storage location for items of newly activated contracts (FR-INV-001).")} />
      <DataTable<ItemRow> path="/items" query={{ awaiting_intake: true }} columns={cols} refreshKey={tick} empty={<EmptyState title={tr("No items awaiting intake")} />} />
    </>
  );
}
