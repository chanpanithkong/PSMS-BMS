"use client";
import { t as tr } from "@/lib/i18n";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import type { ColumnDef } from "@tanstack/react-table";
import { Badge, NativeSelect, Tabs, TabsList, TabsTrigger } from "@/components/ui/primitives";
import { DataTable, Money, PageHeader, StatusBadge } from "@/components/common";

interface Approval { required_approvals: number; approvals: unknown[]; id: string; request_number: string; request_type: string; entity_type: string; entity_id: string; action: string; amount: string | null; currency: string | null; reason: string;
  payload: Record<string, unknown>; status: string; requested_by_name: string; requested_at: string; decided_by_name: string | null; decided_at: string | null; decision_note: string | null;
  execution_result: Record<string, unknown> | null; required_permission: string; can_decide: boolean; is_mine: boolean }

const TYPES = ["LOAN_LIMIT", "CONTRACT_AMENDMENT", "PAYMENT_REVERSAL", "REFUND", "FEE_WAIVER", "CASH_DIFFERENCE", "CASH_TRANSFER", "EXCEPTION_RELEASE", "FORFEITURE", "DISPOSAL",
  "POLICY_CHANGE", "SESSION_REOPEN", "RENEWAL_EXCEPTION", "CUSTOMER_OVERRIDE", "VALUATION_EXCEPTION", "RELEASE_REVERSAL", "PAYMENT_ARRANGEMENT"];

const cols: ColumnDef<Approval, unknown>[] = [
  { header: "Request", accessorKey: "request_number" }, { header: "Type", cell: ({ row }) => <Badge tone="outline">{row.original.request_type.replace(/_/g, " ").toLowerCase()}</Badge> },
  { header: "Action", cell: ({ row }) => <span className="line-clamp-1 max-w-sm">{row.original.action}</span> },
  { header: "Amount", cell: ({ row }) => row.original.amount ? <Money value={row.original.amount} currency={row.original.currency} /> : "—" },
  { header: "Requested by", cell: ({ row }) => <span>{row.original.requested_by_name}<span className="block text-xs text-muted-foreground">{new Date(row.original.requested_at).toLocaleString()}</span></span> },
  { header: "Status", cell: ({ row }) => <span className="flex gap-1"><StatusBadge status={row.original.status} />{row.original.status === "PENDING" && row.original.required_approvals > 1 && <Badge tone="warning">{row.original.approvals.length}/{row.original.required_approvals} approvals</Badge>}{row.original.can_decide && <Badge tone="primary">{tr("You can decide")}</Badge>}</span> },
];

function List() {
  const sp = useSearchParams();
  const [view, setView] = useState(sp.get("status") === "all" ? "all" : "actionable");
  const [type, setType] = useState(sp.get("type") ?? "");
  const q = { actionable: view === "actionable" || undefined, mine: view === "mine" || undefined, status: view === "all" ? undefined : view === "actionable" ? "PENDING" : undefined, request_type: type || undefined };
  return (
    <>
      <PageHeader title={tr("Approvals")} crumbs={[{ label: "Approvals" }]} description={tr("The approver must hold the permission and amount band and cannot be the requester or the creator of the underlying transaction (BR-AUT-002). Approved actions execute immediately.")} />
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Tabs value={view} onValueChange={setView}><TabsList><TabsTrigger value="actionable">{tr("Awaiting my decision")}</TabsTrigger><TabsTrigger value="mine">{tr("My requests")}</TabsTrigger><TabsTrigger value="all">{tr("History")}</TabsTrigger></TabsList></Tabs>
        <NativeSelect className="w-56" value={type} onChange={(e) => setType(e.target.value)} aria-label={tr("Type")}><option value="">{tr("All types")}</option>{TYPES.map((t) => <option key={t} value={t}>{t.replace(/_/g, " ").toLowerCase()}</option>)}</NativeSelect>
      </div>
      <DataTable<Approval> path="/approval-requests" query={q} columns={cols} rowHref={(r) => `/approvals/${r.id}`} />
    </>
  );
}

export default function Approvals() { return <Suspense><List /></Suspense>; }
