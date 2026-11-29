"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { Printer } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage, openFile } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { DataTable, PageHeader, ReasonDialog, StatusBadge } from "@/components/common";

interface N { id: string; contract_id: string; contract_number: string; notice_number: string; notice_type: string; delivery_method: string; issued_at: string; delivered_at: string | null; delivery_evidence: string | null; document_record_id: string | null }

export default function Notices() {
  const { can } = useSession();
  const [deliver, setDeliver] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const cols: ColumnDef<N, unknown>[] = [
    { header: "Notice", accessorKey: "notice_number" },
    { header: "Contract", cell: ({ row }) => <Link className="text-primary hover:underline" href={`/contracts/${row.original.contract_id}`}>{row.original.contract_number}</Link> },
    { header: "Type", accessorKey: "notice_type" }, { header: "Method", accessorKey: "delivery_method" },
    { header: "Issued", cell: ({ row }) => row.original.issued_at.slice(0, 10) },
    { header: "Delivered", cell: ({ row }) => row.original.delivered_at ? <span>{row.original.delivered_at.slice(0, 10)} <span className="text-xs text-muted-foreground">{row.original.delivery_evidence}</span></span> : <StatusBadge status="PENDING" /> },
    { header: "", id: "a", cell: ({ row }) => <div className="flex gap-1">
      {row.original.document_record_id && <Button size="sm" variant="ghost" onClick={() => openFile(`/documents/${row.original.document_record_id}/pdf`).catch((e) => toast.error(errorMessage(e)))}><Printer /> PDF</Button>}
      {!row.original.delivered_at && can("notice.issue") && <Button size="sm" variant="outline" onClick={() => setDeliver(row.original.id)}>{tr("Record delivery")}</Button>}</div> },
  ];
  return (
    <>
      <PageHeader title={tr("Customer notices")} crumbs={[{ label: "Collections" }, { label: "Notices" }]} description={tr("Notices are generated from approved templates; delivery date and evidence are recorded (FR-DOC-006). Issue new notices from the maturing or overdue lists.")} />
      <DataTable<N> path="/notices" columns={cols} refreshKey={tick} />
      <ReasonDialog open={!!deliver} onOpenChange={(o) => !o && setDeliver(null)} title={tr("Record notice delivery")} fieldLabel="Delivery evidence" submitLabel="Save"
        onSubmit={async (evidence) => { await api.post(`/notices/${deliver}/delivery`, { evidence }); setTick((t) => t + 1); }} />
    </>
  );
}
