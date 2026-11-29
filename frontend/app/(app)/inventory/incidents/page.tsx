"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, NativeSelect, Tabs, TabsList, TabsTrigger, Textarea } from "@/components/ui/primitives";
import { DataTable, Field, PageHeader, StatusBadge } from "@/components/common";

interface I { id: string; item_id: string; item_number: string; item_status: string; type: string; description: string; status: string; resolution: string | null; created_at: string }

export default function Incidents() {
  const { can } = useSession();
  const [status, setStatus] = useState("OPEN");
  const [res, setRes] = useState<I | null>(null);
  const [f, setF] = useState({ resolution: "FOUND", notes: "" });
  const [tick, setTick] = useState(0);
  const cols: ColumnDef<I, unknown>[] = [
    { header: "Reported", cell: ({ row }) => row.original.created_at.slice(0, 10) },
    { header: "Item", cell: ({ row }) => <Link className="text-primary hover:underline" href={`/items/${row.original.item_id}`}>{row.original.item_number}</Link> },
    { header: "Type", accessorKey: "type" }, { header: "Description", cell: ({ row }) => <span className="line-clamp-2 max-w-md">{row.original.description}</span> },
    { header: "Item status", cell: ({ row }) => <StatusBadge status={row.original.item_status} /> }, { header: "Status", cell: ({ row }) => <StatusBadge status={row.original.status} /> },
    { header: "", id: "a", cell: ({ row }) => row.original.status === "OPEN" && can("incident.resolve") ? <Button size="sm" variant="outline" onClick={() => setRes(row.original)}>{tr("Resolve")}</Button> : row.original.resolution },
  ];
  return (
    <>
      <PageHeader title={tr("Incidents")} crumbs={[{ label: "Inventory" }, { label: "Incidents" }]} description={tr("Missing and damaged items block release, forfeiture and disposal until a manager reviews them (BR-ITM-006).")} />
      <Tabs value={status} onValueChange={setStatus} className="mb-3"><TabsList><TabsTrigger value="OPEN">{tr("Open")}</TabsTrigger><TabsTrigger value="RESOLVED">{tr("Resolved")}</TabsTrigger></TabsList></Tabs>
      <DataTable<I> path="/incidents" query={{ status }} columns={cols} refreshKey={tick} />
      <Dialog open={!!res} onOpenChange={(o) => !o && setRes(null)}><DialogContent title={`Resolve incident — ${res?.item_number}`}>
        <Field label={tr("Resolution")}><NativeSelect value={f.resolution} onChange={(e) => setF({ ...f, resolution: e.target.value })}>
          {["FOUND", "NO_ISSUE", "DAMAGE_ACCEPTED", "COMPENSATED", "INSURANCE_CLAIM", "WRITTEN_OFF", "OTHER"].map((r) => <option key={r}>{r}</option>)}</NativeSelect></Field>
        <Field label={tr("Investigation and resolution notes")} required><Textarea value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></Field>
        <div className="flex justify-end"><Button disabled={f.notes.length < 3} onClick={async () => {
          try { await api.post(`/incidents/${res!.id}/resolve`, f); setRes(null); setTick((t) => t + 1); toast.success(tr("Incident resolved")); } catch (e) { toast.error(errorMessage(e)); } }}>{tr("Resolve")}</Button></div>
      </DialogContent></Dialog>
    </>
  );
}
