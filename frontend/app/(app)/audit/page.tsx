"use client";
import { t as tr } from "@/lib/i18n";
import { useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { Download } from "lucide-react";
import { toast } from "sonner";
import { errorMessage, openFile, qs } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Badge, Dialog, DialogContent, Input, NativeSelect } from "@/components/ui/primitives";
import { DataTable, DL, PageHeader } from "@/components/common";

interface A { id: number; occurred_at: string; business_date: string | null; username: string | null; roles: string[] | null; action: string; entity_type: string | null; entity_id: string | null;
  before: unknown; after: unknown; reason: string | null; request_id: string | null; ip: string | null; outcome: string; amount: string | null; approval_request_id: string | null }

export default function Audit() {
  const { can } = useSession();
  const [f, setF] = useState({ date_from: "", date_to: "", action: "", entity_type: "", entity_id: "", outcome: "" });
  const [q, setQ] = useState({});
  const [sel, setSel] = useState<A | null>(null);
  const cols: ColumnDef<A, unknown>[] = [
    { header: "Time", cell: ({ row }) => <button className="cursor-pointer text-left text-primary hover:underline" onClick={() => setSel(row.original)}>{new Date(row.original.occurred_at).toLocaleString()}</button> },
    { header: "User", cell: ({ row }) => row.original.username ?? tr("system") },
    { header: "Action", cell: ({ row }) => <span title={row.original.action}>{tr(row.original.action)}{tr(row.original.action) !== row.original.action && <span className="ml-1 font-mono text-[11px] text-muted-foreground">{row.original.action}</span>}</span> },
    { header: "Entity", cell: ({ row }) => row.original.entity_type ? `${row.original.entity_type}` : "—" },
    { header: "Outcome", cell: ({ row }) => <Badge tone={row.original.outcome === "SUCCESS" ? "success" : "danger"}>{row.original.outcome}</Badge> },
    { header: "Reason", cell: ({ row }) => <span className="line-clamp-1 max-w-xs">{row.original.reason}</span> }, { header: "IP", accessorKey: "ip" },
  ];
  const clean = Object.fromEntries(Object.entries(f).filter(([, v]) => v));
  return (
    <>
      <PageHeader title={tr("Audit log")} crumbs={[{ label: "Audit log" }]} description={tr("Append-only audit trail (BR-AUD-001). Entries cannot be edited or deleted, including at database level.")}
        actions={can("audit.export") && <Button variant="outline" onClick={() => openFile(`/audit-logs/export${qs(clean)}`, { download: "audit-export.csv" }).catch((e) => toast.error(errorMessage(e)))}><Download /> {tr("Export CSV")}</Button>} />
      <DataTable<A> path="/audit-logs" query={q} columns={cols}
        toolbar={<form className="flex w-full flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); setQ(clean); }}>
          <Input type="date" className="w-40" value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} aria-label={tr("From")} />
          <Input type="date" className="w-40" value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} aria-label={tr("To")} />
          <Input className="w-44" placeholder={tr("Action prefix (e.g. payment.)")} value={f.action} onChange={(e) => setF({ ...f, action: e.target.value })} aria-label={tr("Action")} />
          <Input className="w-36" placeholder={tr("Entity type")} value={f.entity_type} onChange={(e) => setF({ ...f, entity_type: e.target.value })} aria-label={tr("Entity type")} />
          <Input className="w-56" placeholder={tr("Entity ID")} value={f.entity_id} onChange={(e) => setF({ ...f, entity_id: e.target.value })} aria-label={tr("Entity ID")} />
          <NativeSelect className="w-36" value={f.outcome} onChange={(e) => setF({ ...f, outcome: e.target.value })} aria-label={tr("Outcome")}><option value="">{tr("Any outcome")}</option>{["SUCCESS", "FAILURE", "DENIED", "LOCKED"].map((o) => <option key={o}>{o}</option>)}</NativeSelect>
          <Button variant="secondary">{tr("Search")}</Button></form>} />
      <Dialog open={!!sel} onOpenChange={(o) => !o && setSel(null)}><DialogContent wide title={sel ? tr(sel.action) : ""}>
        {sel && <><DL cols={3} items={[["Time", new Date(sel.occurred_at).toLocaleString()], ["Business date", sel.business_date], ["User", sel.username], ["Roles", sel.roles?.join(", ")],
          ["Entity", `${sel.entity_type ?? ""} ${sel.entity_id ?? ""}`], ["Outcome", sel.outcome], ["Request ID", sel.request_id], ["IP", sel.ip], ["Amount", sel.amount], ["Reason", sel.reason]]} />
          <div className="grid gap-3 sm:grid-cols-2"><div><p className="text-xs text-muted-foreground">{tr("Before")}</p><pre className="max-h-72 overflow-auto rounded-md bg-muted p-2 text-xs">{JSON.stringify(sel.before, null, 2)}</pre></div>
            <div><p className="text-xs text-muted-foreground">{tr("After")}</p><pre className="max-h-72 overflow-auto rounded-md bg-muted p-2 text-xs">{JSON.stringify(sel.after, null, 2)}</pre></div></div></>}
      </DialogContent></Dialog>
    </>
  );
}
