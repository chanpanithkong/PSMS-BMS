"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { toast } from "sonner";
import { api, newKey } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/primitives";
import { ConfirmDialog, DataTable, Money, PageHeader, StatusBadge } from "@/components/common";
import { MethodPicker, useMySession } from "@/components/counter";

interface R { id: string; refund_number: string; contract_id: string; contract_number: string; amount: string; currency: string; source: string; method: string | null; reason: string; status: string; created_at: string; approval_request_id: string | null }

export default function Refunds() {
  const { can } = useSession();
  const session = useMySession();
  const [status, setStatus] = useState("LIABILITY,REQUESTED,APPROVED");
  const [act, setAct] = useState<{ r: R; mode: "request" | "complete" } | null>(null);
  const [method, setMethod] = useState("CASH");
  const [reference, setReference] = useState("");
  const [tick, setTick] = useState(0);
  const cols: ColumnDef<R, unknown>[] = [
    { header: "Refund", accessorKey: "refund_number" },
    { header: "Contract", cell: ({ row }) => <Link className="hover:underline" href={`/contracts/${row.original.contract_id}`}>{row.original.contract_number}</Link> },
    { header: "Source", accessorKey: "source" },
    { header: "Reason", cell: ({ row }) => <span className="line-clamp-1 max-w-xs">{row.original.reason}</span> },
    { header: "Status", cell: ({ row }) => <StatusBadge status={row.original.status} /> },
    { header: "Amount", cell: ({ row }) => <Money value={row.original.amount} currency={row.original.currency} /> },
    { header: "", id: "act", cell: ({ row }) => row.original.status === "LIABILITY" && can("refund.request") ? <Button size="sm" variant="outline" onClick={() => setAct({ r: row.original, mode: "request" })}>{tr("Request refund")}</Button>
      : row.original.status === "APPROVED" && can("refund.complete") ? <Button size="sm" onClick={() => setAct({ r: row.original, mode: "complete" })}>{tr("Pay refund")}</Button>
        : row.original.approval_request_id ? <Link className="text-xs text-primary underline" href={`/approvals/${row.original.approval_request_id}`}>{tr("Approval")}</Link> : null },
  ];
  return (
    <>
      <PageHeader title={tr("Reversals and refunds")} crumbs={[{ label: "Repayments" }, { label: "Reversals & refunds" }]}
        description={tr("Reversals outside the original open session create a refund liability. Refunds need approval and cannot exceed the reversed amount or credit (BR-REV-003).")} />
      <Tabs value={status} onValueChange={setStatus} className="mb-3"><TabsList>
        <TabsTrigger value="LIABILITY,REQUESTED,APPROVED">{tr("Open")}</TabsTrigger><TabsTrigger value="COMPLETED">{tr("Completed")}</TabsTrigger><TabsTrigger value="REJECTED">{tr("Rejected")}</TabsTrigger></TabsList></Tabs>
      <DataTable<R> path="/refunds" query={{ status }} columns={cols} refreshKey={tick} />
      <DataTable<{ id: string; receipt_number: string; contract_number: string; amount: string; currency: string; business_date: string; status: string }>
        path="/payments" query={{ status: "REVERSED" }} columns={[{ header: "Reversed payments", accessorKey: "receipt_number" }, { header: "Contract", accessorKey: "contract_number" },
          { header: "Date", accessorKey: "business_date" }, { header: "Amount", cell: ({ row }) => <Money value={row.original.amount} currency={row.original.currency} /> }]}
        rowHref={(r) => `/payments/${r.id}`} />
      {act && <ConfirmDialog open onOpenChange={(o) => !o && setAct(null)} title={act.mode === "request" ? "Request refund" : "Pay out refund"}
        amount={<Money value={act.r.amount} currency={act.r.currency} />} requireReason={act.mode === "request" ? "Reason" : undefined}
        lines={[["Refund", act.r.refund_number], ["Contract", act.r.contract_number], ["Method", <MethodPicker key="m" method={method} setMethod={setMethod} reference={reference} setReference={setReference} session={session} currency={act.r.currency} />]]}
        effect={act.mode === "request" ? "A manager or owner must approve before payout." : "Records the payout; cash refunds create a cash-out movement in your session."}
        onConfirm={async (reason) => {
          if (act.mode === "request") await api.post("/refunds", { contract_id: act.r.contract_id, amount: act.r.amount, method, reason, liability_id: act.r.id }, newKey());
          else await api.post(`/refunds/${act.r.id}/complete`, { method, cashier_session_id: method === "CASH" ? session?.id : null, reference: reference || null }, newKey());
          toast.success(tr("Done")); setTick((t) => t + 1);
        }} />}
    </>
  );
}
