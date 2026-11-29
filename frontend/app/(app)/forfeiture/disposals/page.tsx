"use client";
import { label } from "@/lib/utils";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { useRef, useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { toast } from "sonner";
import { api, newKey } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Input, NativeSelect } from "@/components/ui/primitives";
import { ConfirmDialog, DataTable, Money, MoneyInput, PageHeader, StatusBadge } from "@/components/common";
import { MethodPicker, useMySession } from "@/components/counter";

interface FI { id: string; item_number: string; description: string; status: string; currency: string; assessed_value: string; market_value: string;
  disposal_approval: { id: string; method: string; minimum_price: string; status: string; approval_request_id: string } | null }

export default function Disposals() {
  const { can, runtime } = useSession();
  const session = useMySession();
  const [mode, setMode] = useState<{ it: FI; kind: "request" | "record" } | null>(null);
  const [req, setReq] = useState({ method: "", minimum_price: "", valuation_basis: "" });
  const [rec, setRec] = useState({ sale_price: "", costs: "0", buyer: "", method: "CASH", reference: "" });
  const [result, setResult] = useState<Record<string, unknown> | null>(null);
  const [tick, setTick] = useState(0);
  const key = useRef(newKey());
  const methods = runtime?.disposal_methods ?? [];
  const cols: ColumnDef<FI, unknown>[] = [
    { header: "Item", cell: ({ row }) => <Link className="text-primary hover:underline" href={`/items/${row.original.id}`}>{row.original.item_number}</Link> },
    { header: "Description", accessorKey: "description" }, { header: "Status", cell: ({ row }) => <StatusBadge status={row.original.status} /> },
    { header: "Collateral / market", cell: ({ row }) => <span><Money value={row.original.assessed_value} currency={row.original.currency} /> / <Money value={row.original.market_value} currency={row.original.currency} /></span> },
    { header: "Disposal approval", cell: ({ row }) => row.original.disposal_approval ? <span>{row.original.disposal_approval.method} · min <Money value={row.original.disposal_approval.minimum_price} currency={row.original.currency} /> <StatusBadge status={row.original.disposal_approval.status} /></span> : "—" },
    { header: "", id: "a", cell: ({ row }) => row.original.status === "FORFEITED" && can("disposal.request") && (!row.original.disposal_approval || row.original.disposal_approval.status === "REJECTED")
      ? <Button size="sm" variant="outline" onClick={() => { setReq({ method: methods[0] ?? "", minimum_price: "", valuation_basis: "" }); setMode({ it: row.original, kind: "request" }); }}>{tr("Request disposal")}</Button>
      : row.original.status === "DISPOSAL_APPROVED" && can("disposal.record") ? <Button size="sm" onClick={() => { key.current = newKey(); setMode({ it: row.original, kind: "record" }); }}>{tr("Record disposal")}</Button> : null },
  ];
  return (
    <>
      <PageHeader title={tr("Disposal processing")} crumbs={[{ label: "Forfeiture & disposal" }, { label: "Disposal processing" }]}
        description={tr("Only forfeited items with an owner-approved disposal may be disposed of; sale below the approved minimum needs a new approval (BR-DSP-001). Surplus/deficit is computed and recorded per policy.")} />
      {!methods.length && <Alert tone="warning" className="mb-4">{tr("Disposal methods have not been configured and approved (OQ-19).")}</Alert>}
      {result && <Alert tone="success" className="mb-4" title={tr("Disposal {n} recorded", { n: String(result.disposal_number) })}>
        {tr("Proceeds {p}, outstanding at forfeiture (apportioned) {o}, surplus/deficit {s} — handling: {h}.", { p: String(result.proceeds), o: String(result.outstanding_apportioned), s: String(result.surplus_deficit), h: tr(label(String(result.surplus_handling))) })}</Alert>}
      <DataTable<FI> path="/forfeiture/items" columns={cols} refreshKey={tick} />
      {mode?.kind === "request" && <ConfirmDialog open onOpenChange={(o) => !o && setMode(null)} title={`${tr("Request disposal")} — ${mode.it.item_number}`} confirmLabel={tr("Send to owner")} requireReason="Reason"
        lines={[["Method", <NativeSelect key="m" value={req.method} onChange={(e) => setReq({ ...req, method: e.target.value })}>{methods.map((m) => <option key={m}>{m}</option>)}</NativeSelect>],
          ["Minimum price", <MoneyInput key="p" value={req.minimum_price} onChange={(x) => setReq({ ...req, minimum_price: x })} currency={mode.it.currency} />],
          ["Valuation basis", <Input key="v" value={req.valuation_basis} onChange={(e) => setReq({ ...req, valuation_basis: e.target.value })} />]]}
        effect={tr("The owner must approve the disposal method and minimum price.")}
        onConfirm={async (reason) => { await api.post(`/items/${mode.it.id}/disposal-requests`, { ...req, reason }); toast.success(tr("Disposal request sent")); setTick((t) => t + 1); }} />}
      {mode?.kind === "record" && <ConfirmDialog open onOpenChange={(o) => !o && setMode(null)} title={`${tr("Record disposal")} — ${mode.it.item_number}`} confirmLabel={tr("Record disposal")}
        lines={[["Approved", mode.it.disposal_approval ? `${mode.it.disposal_approval.method}, minimum ${mode.it.disposal_approval.minimum_price}` : "—"],
          ["Sale price", <MoneyInput key="s" value={rec.sale_price} onChange={(x) => setRec({ ...rec, sale_price: x })} currency={mode.it.currency} />],
          ["Disposal costs", <MoneyInput key="c" value={rec.costs} onChange={(x) => setRec({ ...rec, costs: x })} currency={mode.it.currency} />],
          ["Buyer", <Input key="b" value={rec.buyer} onChange={(e) => setRec({ ...rec, buyer: e.target.value })} />],
          ["Proceeds received by", <MethodPicker key="mp" method={rec.method} setMethod={(m) => setRec({ ...rec, method: m })} reference={rec.reference} setReference={(r) => setRec({ ...rec, reference: r })} session={session} currency={mode.it.currency} />]]}
        effect="Records the sale, proceeds (through your cashier session or a non-cash reference), custodian handover, and the surplus/deficit snapshot against the outstanding balance at forfeiture."
        onConfirm={async () => {
          const r = await api.post<Record<string, unknown>>(`/items/${mode.it.id}/disposals`, { sale_price: rec.sale_price, costs: rec.costs || "0", buyer: rec.buyer ? { name: rec.buyer } : null,
            proceeds_method: rec.method, cashier_session_id: rec.method === "CASH" ? session?.id : null, reference: rec.reference || null }, key.current);
          setResult(r); setTick((t) => t + 1); toast.success(tr("Disposal recorded"));
        }} />}
      <p className="mt-3 text-xs text-muted-foreground">{tr("Field-level calculations are performed by the server; see")} <Link className="underline" href="/forfeiture/history">{tr("disposal history")}</Link> {tr("for results.")}</p>
    </>
  );
}
