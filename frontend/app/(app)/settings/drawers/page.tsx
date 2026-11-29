"use client";
import { t as tr } from "@/lib/i18n";
import { useState } from "react";
import { Plus } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Card, Dialog, DialogContent, Input, NativeSelect, TBody, TD, TH, THead, TR, Table } from "@/components/ui/primitives";
import { ErrorState, Field, PageHeader, StatusBadge, useApi } from "@/components/common";

interface D { id?: string; code: string; name: string; currency: string; is_active: boolean; session?: { status: string } | null }

export default function Drawers() {
  const { can, runtime } = useSession();
  const { data, error, reload } = useApi<D[]>("/cash-drawers");
  const [edit, setEdit] = useState<D | null>(null);
  const manage = can("settings.manage", "policy.manage");
  if (error) return <ErrorState error={error} retry={reload} />;
  return (
    <>
      <PageHeader title={tr("Cash drawers")} crumbs={[{ label: "Settings" }, { label: "Cash drawers" }]} description={tr("Each drawer holds one currency. One open session per drawer (BR-CSH-001).")}
        actions={manage && <Button disabled={!runtime?.currencies.length} onClick={() => setEdit({ code: "", name: "", currency: runtime?.currencies[0] ?? "", is_active: true })}><Plus /> {tr("New drawer")}</Button>} />
      {!runtime?.currencies.length && <Alert tone="warning" className="mb-4">{tr("Operating currencies have not been configured and approved (OQ-06); drawers cannot be created yet.")}</Alert>}
      <Card><Table><THead><TR><TH>{tr("Code")}</TH><TH>{tr("Name")}</TH><TH>{tr("Currency")}</TH><TH>{tr("Status")}</TH><TH>{tr("Session")}</TH><TH /></TR></THead>
        <TBody>{data?.map((d) => <TR key={d.id}><TD className="font-medium">{d.code}</TD><TD>{d.name}</TD><TD>{d.currency}</TD><TD><StatusBadge status={d.is_active ? "ACTIVE" : "INACTIVE"} /></TD>
          <TD>{d.session ? <StatusBadge status={d.session.status} /> : "—"}</TD><TD>{manage && <Button size="sm" variant="ghost" onClick={() => setEdit(d)}>{tr("Edit")}</Button>}</TD></TR>)}</TBody></Table></Card>
      <Dialog open={!!edit} onOpenChange={(o) => !o && setEdit(null)}><DialogContent title={edit?.id ? "Edit drawer" : "New drawer"}>
        {edit && <div className="grid gap-3 sm:grid-cols-2">
          <Field label={tr("Code")} required><Input value={edit.code} onChange={(e) => setEdit({ ...edit, code: e.target.value })} /></Field>
          <Field label={tr("Name")} required><Input value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
          <Field label={tr("Currency")}><NativeSelect value={edit.currency} onChange={(e) => setEdit({ ...edit, currency: e.target.value })}>{runtime?.currencies.map((c) => <option key={c}>{c}</option>)}</NativeSelect></Field>
          <Field label={tr("Status")}><NativeSelect value={edit.is_active ? "1" : "0"} onChange={(e) => setEdit({ ...edit, is_active: e.target.value === "1" })}><option value="1">{tr("Active")}</option><option value="0">{tr("Inactive")}</option></NativeSelect></Field>
        </div>}
        <div className="flex justify-end"><Button onClick={async () => {
          try { const b = { code: edit!.code, name: edit!.name, currency: edit!.currency, is_active: edit!.is_active }; if (edit!.id) await api.put(`/cash-drawers/${edit!.id}`, b); else await api.post("/cash-drawers", b); setEdit(null); reload(); }
          catch (e) { toast.error(errorMessage(e)); } }}>{tr("Save")}</Button></div>
      </DialogContent></Dialog>
    </>
  );
}
