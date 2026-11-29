"use client";
/** Outgoing email/SMS log (FR-DOC-009, FR-MAT-003): reminders, emailed documents and password-reset emails. */
import { useState } from "react";
import Link from "next/link";
import type { ColumnDef } from "@tanstack/react-table";
import { RotateCcw } from "lucide-react";
import { toast } from "sonner";
import { t as tr, ts } from "@/lib/i18n";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { label } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Alert, Badge, NativeSelect } from "@/components/ui/primitives";
import { DataTable, PageHeader, StatusBadge, useApi } from "@/components/common";

interface M { id: string; created_at: string; channel: string; purpose: string; recipient: string; subject: string | null; body: string;
  status: string; attempts: number; last_error: string | null; sent_at: string | null; contract_id: string | null; customer_id: string | null; has_attachment: boolean }

export default function Messages() {
  const { can } = useSession();
  const [f, setF] = useState({ status: "", channel: "", purpose: "" });
  const [tick, setTick] = useState(0);
  const { data: info } = useApi<{ channels: Record<string, boolean> }>("/messages", { page_size: 1 });
  const retry = async (id: string) => {
    try { await api.post(`/messages/${id}/retry`); toast.success(tr("Queued to send again")); setTick(tick + 1); } catch (e) { toast.error(errorMessage(e)); }
  };
  const cols: ColumnDef<M, unknown>[] = [
    { header: "Queued", cell: ({ row }) => new Date(row.original.created_at).toLocaleString() },
    { header: "Channel", cell: ({ row }) => <Badge>{tr(label(row.original.channel))}</Badge> },
    { header: "Purpose", cell: ({ row }) => tr(label(row.original.purpose)) },
    { header: "To", accessorKey: "recipient" },
    { header: "Message", cell: ({ row }) => <span className="line-clamp-2 max-w-md text-xs">{row.original.subject && <b className="block font-medium">{row.original.subject}</b>}{ts(row.original.body)}</span> },
    { header: "Contract", cell: ({ row }) => row.original.contract_id ? <Link className="text-primary hover:underline" href={`/contracts/${row.original.contract_id}`}>{tr("Open")}</Link> : "—" },
    { header: "Status", cell: ({ row }) => <span className="space-y-0.5"><StatusBadge status={row.original.status} />{row.original.last_error && <span className="block max-w-xs truncate text-[11px] text-destructive" title={row.original.last_error}>{ts(row.original.last_error)}</span>}</span> },
    { header: "", id: "a", cell: ({ row }) => row.original.status === "FAILED" && row.original.purpose !== "PASSWORD_RESET" && can("system.jobs.run")
      ? <Button size="sm" variant="ghost" onClick={() => retry(row.original.id)}><RotateCcw /> {tr("Send again")}</Button> : null },
  ];
  const off = info ? Object.entries(info.channels).filter(([, on]) => !on).map(([ch]) => tr(label(ch))) : [];
  return (
    <>
      <PageHeader title={tr("Outgoing messages")} crumbs={[{ label: "Administration" }, { label: "Outgoing messages" }]}
        description={tr("Maturity reminders, emailed documents and password-reset emails. Messages are sent by the background worker and retried; customers are messaged only on contacts with consent.")} />
      {off.length > 0 && <Alert tone="info" className="mb-4" title={tr("Some channels are switched off")}>{tr("Not configured on this server: {list}. The technical administrator sets EMAIL_BACKEND / SMS_BACKEND (see INSTALLATION.md).", { list: off.join(", ") })}</Alert>}
      <DataTable<M> key={tick} path="/messages" query={{ status: f.status || undefined, channel: f.channel || undefined, purpose: f.purpose || undefined }} columns={cols}
        toolbar={<div className="flex flex-wrap gap-2">
          <NativeSelect className="w-36" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })} aria-label={tr("Status")}><option value="">{tr("Any status")}</option>{["QUEUED", "SENT", "FAILED"].map((s) => <option key={s}>{s}</option>)}</NativeSelect>
          <NativeSelect className="w-32" value={f.channel} onChange={(e) => setF({ ...f, channel: e.target.value })} aria-label={tr("Channel")}><option value="">{tr("Any channel")}</option>{["EMAIL", "SMS"].map((s) => <option key={s}>{s}</option>)}</NativeSelect>
          <NativeSelect className="w-48" value={f.purpose} onChange={(e) => setF({ ...f, purpose: e.target.value })} aria-label={tr("Purpose")}><option value="">{tr("Any purpose")}</option>{["MATURITY_REMINDER", "DOCUMENT", "PASSWORD_RESET"].map((s) => <option key={s}>{s}</option>)}</NativeSelect>
        </div>} />
    </>
  );
}
