"use client";
import { t as tr } from "@/lib/i18n";
import { useMemo, useState } from "react";
import { ChevronDown, ChevronRight, Plus } from "lucide-react";
import { locationTree, subtreeIds } from "@/lib/locations";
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
      setEdit(null); reload(); toast.success(tr("Location saved"));
    } catch (e) { toast.error(errorMessage(e)); }
  };
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const tree = useMemo(() => locationTree(data ?? []), [data]);
  const visible = tree.filter((r) => !r.ancestors.some((a) => collapsed.has(a)));
  const toggle = (id: string) => setCollapsed((c) => { const n = new Set(c); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const blocked = edit?.id && data ? subtreeIds(data, edit.id) : new Set<string>();
  return (
    <>
      <PageHeader title={tr("Storage locations")} crumbs={[{ label: "Inventory" }, { label: "Locations" }]} description={tr("Vault, safe, shelf and bin hierarchy. A location cannot sit inside itself or its own sub-locations; locations holding items or active sub-locations cannot be deactivated.")}
        actions={can("custody.manage") && <Button onClick={() => setEdit({ type: "VAULT", is_active: true })}><Plus /> {tr("Add location")}</Button>} />
      {error && <ErrorState error={error} retry={reload} />}
      <Card>{tree.length > 0 && <div className="flex justify-end gap-2 border-b px-3 py-2">
          <Button size="sm" variant="ghost" onClick={() => setCollapsed(new Set())}>{tr("Expand all")}</Button>
          <Button size="sm" variant="ghost" onClick={() => setCollapsed(new Set(tree.filter((r) => r.hasChildren).map((r) => r.loc.id)))}>{tr("Collapse all")}</Button></div>}
        <Table><THead><TR><TH>{tr("Location")}</TH><TH>{tr("Name")}</TH><TH>{tr("Type")}</TH><TH>{tr("Items here / capacity")}</TH><TH>{tr("Items incl. sub-locations")}</TH><TH>{tr("Status")}</TH><TH /></TR></THead>
        <TBody>{visible.map(({ loc: l, depth, hasChildren, subtreeItems, path }) => <TR key={l.id}>
          <TD className="font-medium"><span className="flex items-center gap-1" style={{ paddingLeft: depth * 20 }} title={path}>
            {hasChildren ? <button type="button" className="cursor-pointer rounded p-0.5 hover:bg-accent" aria-expanded={!collapsed.has(l.id)} aria-label={`${collapsed.has(l.id) ? "Expand" : "Collapse"} ${l.code}`} onClick={() => toggle(l.id)}>
              {collapsed.has(l.id) ? <ChevronRight className="size-4" /> : <ChevronDown className="size-4" />}</button> : <span className="inline-block w-5" />}{l.code}</span></TD>
          <TD>{l.name}</TD><TD>{l.type}</TD>
          <TD className={l.capacity && l.item_count >= l.capacity ? "font-medium text-destructive" : ""}>{l.item_count}{l.capacity ? ` / ${l.capacity}` : ""}</TD><TD>{subtreeItems}</TD><TD><StatusBadge status={l.is_active ? "ACTIVE" : "INACTIVE"} /></TD>
          <TD>{can("custody.manage") && <Button size="sm" variant="ghost" onClick={() => setEdit(l)}>{tr("Edit")}</Button>}</TD></TR>)}</TBody></Table></Card>
      <Dialog open={!!edit} onOpenChange={(o) => !o && setEdit(null)}><DialogContent title={edit?.id ? "Edit location" : "Add location"}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={tr("Code")} required><Input value={edit?.code ?? ""} onChange={(e) => setEdit({ ...edit, code: e.target.value })} /></Field>
          <Field label={tr("Name")} required><Input value={edit?.name ?? ""} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></Field>
          <Field label={tr("Type")}><NativeSelect value={edit?.type ?? "VAULT"} onChange={(e) => setEdit({ ...edit, type: e.target.value })}>{["VAULT", "SAFE", "SHELF", "BIN"].map((t) => <option key={t}>{t}</option>)}</NativeSelect></Field>
          <Field label={tr("Parent")}><NativeSelect value={edit?.parent_id ?? ""} onChange={(e) => setEdit({ ...edit, parent_id: e.target.value || null })}><option value="">{tr("None")}</option>{tree.filter((t) => t.loc.is_active && !blocked.has(t.loc.id)).map((t) => <option key={t.loc.id} value={t.loc.id}>{t.path}</option>)}</NativeSelect></Field>
          <Field label={tr("Capacity (optional)")}><Input inputMode="numeric" value={edit?.capacity ?? ""} onChange={(e) => setEdit({ ...edit, capacity: e.target.value ? Number.parseInt(e.target.value, 10) : null })} /></Field>
          <Field label={tr("Active")}><NativeSelect value={edit?.is_active === false ? "0" : "1"} onChange={(e) => setEdit({ ...edit, is_active: e.target.value === "1" })}><option value="1">{tr("Active")}</option><option value="0">{tr("Inactive")}</option></NativeSelect></Field>
        </div>
        <div className="flex justify-end"><Button disabled={!edit?.code || !edit?.name} onClick={save}>{tr("Save")}</Button></div>
      </DialogContent></Dialog>
    </>
  );
}
