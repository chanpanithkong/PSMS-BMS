"use client";
import { useState } from "react";
import { Plus } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Card, Dialog, DialogContent, Input, NativeSelect, TBody, TD, TH, THead, TR, Table } from "@/components/ui/primitives";
import { ErrorState, Field, PageHeader, StatusBadge, useApi } from "@/components/common";

interface Loc { id: string; code: string; name: string; type: string; parent_id: string | null; capacity: number | null; is_active: boolean; item_count: number }

export default function Locations() {
  const { can } = useSession();
  const { data, error, reload } = useApi<Loc[]>("/storage-locations");
  const [edit, setEdit] = useState<Partial<Loc> | null>(null);
  const save = async () => {
    try {
      const body = { code: edit!.code, name: edit!.name, type: edit!.type ?? "VAULT", parent_id: edit!.parent_id || null, capacity: edit!.capacity || null, is_active: edit!.is_active ?? true };
      if (edit!.id) await api.put(`/storage-locations/${edit!.id}`, body); else await api.post("/storage-locations", body);
      setEdit(null); reload(); toast.success("Location saved");
    } catch (e) { toast.error(errorMessage(e)); }
  };
  const name = (id: string | null) => data?.find((l) => l.id === id)?.code ?? "—";
  return (
    <>
      <PageHeader title="Storage locations" crumbs={[{ label: "Inventory" }, { label: "Locations" }]} description="Vault, safe, shelf and bin hierarchy. Locations holding items cannot be deactivated."
        actions={can("custody.manage") && <Button onClick={() => setEdit({ type: "VAULT", is_active: true })}><Plus /> Add location</Button>} />
      {error && <ErrorState error={error} retry={reload} />}
      <Card><Table><THead><TR><TH>Code</TH><TH>Name</TH><TH>Type</TH><TH>Parent</TH><TH>Items / capacity</TH><TH>Status</TH><TH /></TR></THead>
        <TBody>{data?.map((l) => <TR key={l.id}><TD className="font-medium">{l.code}</TD><TD>{l.name}</TD><TD>{l.type}</TD><TD>{name(l.parent_id)}</TD>
          <TD>{l.item_count}{l.capacity ? ` / ${l.capacity}` : ""}</TD><TD><StatusBadge status={l.is_active ? "ACTIVE" : "INACTIVE"} /></TD>
          <TD>{can("custody.manage") && <Button size="sm" variant="ghost" onClick={() => setEdit(l)}>Edit</Button>}</TD></TR>)}</TBody></Table></Card>
      <Dialog open={!!edit} onOpenChange={(o) => !o && setEdit(null)}><DialogContent title={edit?.id ? "Edit location" : "Add location"}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Code" required><Input value={edit?.code ?? ""} onChange={(e) => setEdit({ ...edit, code: e.target.value })} /></Field>
          <Field label="Name" required><Input value={edit?.name ?? ""} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
          <Field label="Type"><NativeSelect value={edit?.type ?? "VAULT"} onChange={(e) => setEdit({ ...edit, type: e.target.value })}>{["VAULT", "SAFE", "SHELF", "BIN"].map((t) => <option key={t}>{t}</option>)}</NativeSelect></Field>
          <Field label="Parent"><NativeSelect value={edit?.parent_id ?? ""} onChange={(e) => setEdit({ ...edit, parent_id: e.target.value || null })}><option value="">None</option>{data?.filter((l) => l.id !== edit?.id).map((l) => <option key={l.id} value={l.id}>{l.code}</option>)}</NativeSelect></Field>
          <Field label="Capacity (optional)"><Input inputMode="numeric" value={edit?.capacity ?? ""} onChange={(e) => setEdit({ ...edit, capacity: e.target.value ? Number.parseInt(e.target.value, 10) : null })} /></Field>
          <Field label="Active"><NativeSelect value={edit?.is_active === false ? "0" : "1"} onChange={(e) => setEdit({ ...edit, is_active: e.target.value === "1" })}><option value="1">Active</option><option value="0">Inactive</option></NativeSelect></Field>
        </div>
        <div className="flex justify-end"><Button disabled={!edit?.code || !edit?.name} onClick={save}>Save</Button></div>
      </DialogContent></Dialog>
    </>
  );
}
