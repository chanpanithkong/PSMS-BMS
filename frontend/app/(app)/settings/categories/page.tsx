"use client";
import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Badge, Card, Dialog, DialogContent, Input, NativeSelect, TBody, TD, TH, THead, TR, Table } from "@/components/ui/primitives";
import { ErrorState, Field, PageHeader, StatusBadge, useApi } from "@/components/common";

interface Attr { key: string; label: string; type: string; required: boolean; options: string[]; unit: string | null }
interface Cat { id?: string; code: string; name_en: string; name_km?: string | null; attribute_schema: Attr[]; condition_checklist: string[]; max_ltv: string | null; min_photos: number; is_active: boolean; is_illustrative?: boolean }

export default function Categories() {
  const { can } = useSession();
  const { data, error, reload } = useApi<Cat[]>("/item-categories", { include_inactive: true });
  const [edit, setEdit] = useState<Cat | null>(null);
  const [check, setCheck] = useState("");
  if (error) return <ErrorState error={error} retry={reload} />;
  const save = async () => {
    try {
      const body = { code: edit!.code, name_en: edit!.name_en, name_km: edit!.name_km || null, attribute_schema: edit!.attribute_schema.map((a) => ({ ...a, options: a.type === "select" ? a.options : [], unit: a.unit || null })),
        condition_checklist: edit!.condition_checklist, max_ltv: edit!.max_ltv || null, min_photos: edit!.min_photos, is_active: edit!.is_active };
      if (edit!.id) await api.put(`/item-categories/${edit!.id}`, body); else await api.post("/item-categories", body);
      toast.success("Category saved"); setEdit(null); reload();
    } catch (e) { toast.error(errorMessage(e)); }
  };
  const upAttr = (i: number, k: keyof Attr, v: unknown) => setEdit({ ...edit!, attribute_schema: edit!.attribute_schema.map((a, j) => j === i ? { ...a, [k]: v } : a) });
  return (
    <>
      <PageHeader title="Item categories" crumbs={[{ label: "Settings" }, { label: "Item categories" }]}
        description="Categories are data, not code: attributes (e.g. karat, weight), condition checklists, minimum intake photos and an optional category LTV limit (FR-ITM-002, OQ-23). Categories in use are deactivated, never deleted."
        actions={can("item.category.manage") && <Button onClick={() => setEdit({ code: "", name_en: "", attribute_schema: [], condition_checklist: [], max_ltv: null, min_photos: 1, is_active: true })}><Plus /> New category</Button>} />
      <Card><Table><THead><TR><TH>Code</TH><TH>Name</TH><TH>Attributes</TH><TH>Min photos</TH><TH>Max LTV</TH><TH>Status</TH><TH /></TR></THead>
        <TBody>{data?.map((c) => <TR key={c.id}><TD className="font-medium">{c.code}{c.is_illustrative && <Badge tone="warning" className="ml-1">Illustrative</Badge>}</TD><TD>{c.name_en}{c.name_km && <span className="block text-xs text-muted-foreground">{c.name_km}</span>}</TD>
          <TD className="text-xs">{c.attribute_schema.map((a) => `${a.label}${a.required ? "*" : ""}`).join(", ") || "—"}</TD><TD>{c.min_photos}</TD><TD>{c.max_ltv ?? "Product limit"}</TD>
          <TD><StatusBadge status={c.is_active ? "ACTIVE" : "INACTIVE"} /></TD><TD>{can("item.category.manage") && <Button size="sm" variant="ghost" onClick={() => setEdit({ ...c })}>Edit</Button>}</TD></TR>)}</TBody></Table></Card>
      <Dialog open={!!edit} onOpenChange={(o) => !o && setEdit(null)}><DialogContent wide title={edit?.id ? `Edit ${edit.code}` : "New category"}>
        {edit && <>
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Code" required><Input disabled={!!edit.id} value={edit.code} onChange={(e) => setEdit({ ...edit, code: e.target.value.toUpperCase() })} /></Field>
            <Field label="Name (English)" required><Input value={edit.name_en} onChange={(e) => setEdit({ ...edit, name_en: e.target.value })} /></Field>
            <Field label="Name (Khmer)"><Input lang="km" value={edit.name_km ?? ""} onChange={(e) => setEdit({ ...edit, name_km: e.target.value })} /></Field>
            <Field label="Minimum intake photos"><Input inputMode="numeric" value={edit.min_photos} onChange={(e) => setEdit({ ...edit, min_photos: Number.parseInt(e.target.value || "0", 10) })} /></Field>
            <Field label="Category max LTV (optional)" hint="Fraction, e.g. 0.60"><Input value={edit.max_ltv ?? ""} onChange={(e) => setEdit({ ...edit, max_ltv: e.target.value })} /></Field>
            <Field label="Status"><NativeSelect value={edit.is_active ? "1" : "0"} onChange={(e) => setEdit({ ...edit, is_active: e.target.value === "1" })}><option value="1">Active</option><option value="0">Inactive</option></NativeSelect></Field>
          </div>
          <div><div className="mb-2 flex items-center justify-between"><p className="text-sm font-medium">Attributes</p>
            <Button size="sm" variant="outline" onClick={() => setEdit({ ...edit, attribute_schema: [...edit.attribute_schema, { key: "", label: "", type: "text", required: false, options: [], unit: null }] })}><Plus /> Attribute</Button></div>
            {edit.attribute_schema.map((a, i) => <div key={i} className="mb-2 grid gap-2 sm:grid-cols-7">
              <Input placeholder="key" value={a.key} onChange={(e) => upAttr(i, "key", e.target.value.toLowerCase().replace(/[^a-z0-9_]/g, "_"))} aria-label="Attribute key" />
              <Input placeholder="Label" value={a.label} onChange={(e) => upAttr(i, "label", e.target.value)} className="sm:col-span-2" aria-label="Label" />
              <NativeSelect value={a.type} onChange={(e) => upAttr(i, "type", e.target.value)} aria-label="Type">{["text", "number", "select", "boolean"].map((t) => <option key={t}>{t}</option>)}</NativeSelect>
              {a.type === "select" ? <Input placeholder="Options, comma separated" value={a.options.join(",")} onChange={(e) => upAttr(i, "options", e.target.value.split(",").map((x) => x.trim()).filter(Boolean))} aria-label="Options" />
                : <Input placeholder="Unit" value={a.unit ?? ""} onChange={(e) => upAttr(i, "unit", e.target.value)} aria-label="Unit" />}
              <label className="flex items-center gap-1 text-xs"><input type="checkbox" checked={a.required} onChange={(e) => upAttr(i, "required", e.target.checked)} /> Required</label>
              <Button size="icon" variant="ghost" onClick={() => setEdit({ ...edit, attribute_schema: edit.attribute_schema.filter((_, j) => j !== i) })} aria-label="Remove"><Trash2 /></Button>
            </div>)}</div>
          <div><p className="mb-2 text-sm font-medium">Condition checklist</p><div className="mb-2 flex flex-wrap gap-1">{edit.condition_checklist.map((c) => <Badge key={c} tone="outline">{c}
            <button className="ml-1 cursor-pointer" onClick={() => setEdit({ ...edit, condition_checklist: edit.condition_checklist.filter((x) => x !== c) })} aria-label={`Remove ${c}`}>×</button></Badge>)}</div>
            <div className="flex gap-2"><Input placeholder="e.g. Clasp works" value={check} onChange={(e) => setCheck(e.target.value)} /><Button variant="outline" onClick={() => { if (check.trim()) { setEdit({ ...edit, condition_checklist: [...edit.condition_checklist, check.trim()] }); setCheck(""); } }}>Add</Button></div></div>
          <div className="flex justify-end"><Button disabled={!edit.code || !edit.name_en} onClick={save}>Save</Button></div>
        </>}
      </DialogContent></Dialog>
    </>
  );
}
