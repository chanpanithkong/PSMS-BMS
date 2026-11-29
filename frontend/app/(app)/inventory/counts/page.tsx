"use client";
import { t as tr } from "@/lib/i18n";
import { label } from "@/lib/utils";
import { useState } from "react";
import { useRouter } from "next/navigation";
import type { ColumnDef } from "@tanstack/react-table";
import { Plus } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, NativeSelect } from "@/components/ui/primitives";
import { DataTable, Field, PageHeader, StatusBadge, useApi } from "@/components/common";

interface C { id: string; count_number: string; scope: string; status: string; expected: number; variance_summary: Record<string, number> | null; created_at: string }
const cols: ColumnDef<C, unknown>[] = [
  { header: "Count", accessorKey: "count_number" }, { header: "Scope", accessorKey: "scope" }, { header: "Status", cell: ({ row }) => <StatusBadge status={row.original.status} /> },
  { header: "Expected", accessorKey: "expected" },
  { header: "Variances", cell: ({ row }) => row.original.variance_summary ? ["FOUND", "MISSING", "WRONG_LOCATION", "UNEXPECTED"].map((k) => `${tr(label(k))} ${row.original.variance_summary?.[k] ?? 0}`).join(" · ") : "—" },
  { header: "Opened", cell: ({ row }) => row.original.created_at.slice(0, 10) },
];

export default function Counts() {
  const { can } = useSession();
  const router = useRouter();
  const { data: locs } = useApi<{ id: string; code: string; name: string }[]>("/storage-locations");
  const [open, setOpen] = useState(false);
  const [scope, setScope] = useState("ALL");
  const [loc, setLoc] = useState("");
  return (
    <>
      <PageHeader title={tr("Stock counts")} crumbs={[{ label: "Inventory" }, { label: "Stock counts" }]} description={tr("Count by location or in full. Variances are reported; closing requires manager sign-off and creates incidents. Custody is never changed automatically.")}
        actions={can("custody.count") && <Button onClick={() => setOpen(true)}><Plus /> {tr("Start count")}</Button>} />
      <DataTable<C> path="/stock-counts" columns={cols} rowHref={(r) => `/inventory/counts/${r.id}`} />
      <Dialog open={open} onOpenChange={setOpen}><DialogContent title={tr("Start stock count")}>
        <Field label={tr("Scope")}><NativeSelect value={scope} onChange={(e) => setScope(e.target.value)}><option value="ALL">{tr("All locations")}</option><option value="LOCATION">{tr("One location")}</option></NativeSelect></Field>
        {scope === "LOCATION" && <Field label={tr("Location")}><NativeSelect value={loc} onChange={(e) => setLoc(e.target.value)}><option value="">{tr("Choose…")}</option>{locs?.map((l) => <option key={l.id} value={l.id}>{l.code} · {l.name}</option>)}</NativeSelect></Field>}
        <div className="flex justify-end"><Button disabled={scope === "LOCATION" && !loc} onClick={async () => {
          try { const c = await api.post<{ id: string }>("/stock-counts", { scope, location_id: loc || null }); router.push(`/inventory/counts/${c.id}`); } catch (e) { toast.error(errorMessage(e)); }
        }}>{tr("Start")}</Button></div>
      </DialogContent></Dialog>
    </>
  );
}
