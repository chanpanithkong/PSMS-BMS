"use client";
import { t as tr } from "@/lib/i18n";
import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Loader2 } from "lucide-react";
import { toast } from "sonner";
import { ApiError, api, errorMessage, fieldErrors } from "@/lib/api";
import { useSession } from "@/lib/session";
import { isDecimal } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Alert, Card, Input, NativeSelect, Textarea } from "@/components/ui/primitives";
import { Field, MoneyInput, PageHeader, Section, useApi } from "@/components/common";

interface Attr { key: string; label: string; type: string; required: boolean; options: string[]; unit: string | null }
interface Category { id: string; code: string; name_en: string; attribute_schema: Attr[]; condition_checklist: string[]; min_photos: number; is_illustrative: boolean }
interface Cust { id: string; customer_number: string; full_name_en: string }

const GRADES = ["NEW", "EXCELLENT", "GOOD", "FAIR", "POOR", "DAMAGED"];

function Form() {
  const router = useRouter();
  const sp = useSearchParams();
  const { me, runtime } = useSession();
  const { data: cats } = useApi<Category[]>("/item-categories");
  const [customer, setCustomer] = useState<Cust | null>(null);
  const [custQ, setCustQ] = useState("");
  const [custResults, setCustResults] = useState<Cust[]>([]);
  const [v, setV] = useState({ category_id: "", description: "", brand: "", model: "", serial_number: "", quantity: "1", identifying_marks: "",
    condition_grade: "GOOD", condition_notes: "", accessories: "", currency: "", market_value: "", assessed_value: "", valuation_basis: "" });
  const [attrs, setAttrs] = useState<Record<string, string | boolean>>({});
  const [checklist, setChecklist] = useState<Record<string, boolean>>({});
  const [photos, setPhotos] = useState<File[]>([]);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [serialDup, setSerialDup] = useState<string[] | null>(null);
  const [dupReason, setDupReason] = useState("");
  const [busy, setBusy] = useState(false);
  const cat = cats?.find((c) => c.id === v.category_id);

  useEffect(() => { const id = sp.get("customer"); if (id) api.get<Cust>(`/customers/${id}`).then(setCustomer).catch(() => undefined); }, [sp]);
  useEffect(() => { if (!v.currency) setV((s) => ({ ...s, currency: runtime?.currencies[0] ?? me?.branch.default_currency ?? "USD" })); }, [runtime, me, v.currency]);
  useEffect(() => {
    if (custQ.trim().length < 2) { setCustResults([]); return; }
    const h = setTimeout(() => api.get<{ items: Cust[] }>("/customers", { q: custQ.trim(), page_size: 8 }).then((r) => setCustResults(r.items)).catch(() => undefined), 250);
    return () => clearTimeout(h);
  }, [custQ]);

  const set = (k: keyof typeof v) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => setV({ ...v, [k]: e.target.value });
  const submit = async () => {
    const err: Record<string, string> = {};
    if (!customer) err.customer_id = "Choose the pledging customer";
    if (!cat) err.category_id = "Choose a category";
    if (v.description.trim().length < 2) err.description = "Describe the item";
    if (!isDecimal(v.market_value)) err.market_value = "Enter a decimal amount";
    if (!isDecimal(v.assessed_value)) err.assessed_value = "Enter a decimal amount";
    if (v.valuation_basis.trim().length < 2) err.valuation_basis = "Explain the valuation basis";
    cat?.attribute_schema.forEach((a) => { if (a.required && (attrs[a.key] === undefined || attrs[a.key] === "")) err[`attributes.${a.key}`] = `${a.label} is required`; });
    if (cat && photos.length < cat.min_photos) err.photos = `At least ${cat.min_photos} intake photo(s) are required before activation`;
    setErrors(err);
    if (Object.keys(err).length) return;
    setBusy(true);
    try {
      const body = { customer_id: customer!.id, category_id: cat!.id, description: v.description, brand: v.brand || null, model: v.model || null,
        serial_number: v.serial_number || null, quantity: Number.parseInt(v.quantity || "1", 10), attributes: Object.fromEntries(Object.entries(attrs).filter(([, x]) => x !== "")),
        identifying_marks: v.identifying_marks || null, condition_grade: v.condition_grade, condition_notes: v.condition_notes || null,
        checklist, accessories: v.accessories || null, currency: v.currency, market_value: v.market_value, assessed_value: v.assessed_value,
        valuation_basis: v.valuation_basis, serial_duplicate_reason: serialDup ? dupReason : null };
      const it = await api.post<{ id: string; item_number: string; valuation_ok: boolean }>("/items", body);
      for (const p of photos) { const fd = new FormData(); fd.append("file", p); fd.append("stage", "INTAKE"); await api.upload(`/items/${it.id}/photos`, fd); }
      toast.success(it.valuation_ok ? tr("Item {n} registered", { n: it.item_number }) : tr("Item {n} registered — collateral above market value sent for manager approval", { n: it.item_number }));
      router.push(sp.get("return") === "contract" ? `/contracts/new?customer=${customer!.id}` : `/items/${it.id}`);
    } catch (e) {
      if (e instanceof ApiError && e.code === "POSSIBLE_DUPLICATE") setSerialDup(e.problem.duplicates as string[]);
      else { setErrors(fieldErrors(e)); toast.error(errorMessage(e)); }
    } finally { setBusy(false); }
  };

  return (
    <>
      <PageHeader title={tr("Register and appraise item")} crumbs={[{ label: "Pawn items", href: "/items" }, { label: "Register" }]}
        description={tr("Category attributes, condition, photographs and valuation are required before a contract can be activated (BR-ITM-001, BR-ITM-003).")} />
      <div className="grid gap-4 xl:grid-cols-3">
        <div className="space-y-4 xl:col-span-2">
          <Section title={tr("Pledging customer")}>
            {customer ? <div className="flex items-center justify-between rounded-md border px-3 py-2"><span><b>{customer.full_name_en}</b> · {customer.customer_number}</span>
              <Button size="sm" variant="ghost" onClick={() => setCustomer(null)}>{tr("Change")}</Button></div> : (
              <Field label={tr("Find customer")} error={errors.customer_id}>
                <Input value={custQ} onChange={(e) => setCustQ(e.target.value)} placeholder={tr("Name, number or phone")} />
                {custResults.length > 0 && <ul className="mt-1 rounded-md border">{custResults.map((c) => <li key={c.id}><button className="w-full cursor-pointer px-3 py-2 text-left text-sm hover:bg-accent" onClick={() => { setCustomer(c); setCustResults([]); }}>{c.full_name_en} · {c.customer_number}</button></li>)}</ul>}
              </Field>)}
          </Section>
          <Section title={tr("Item details")}>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label={tr("Category")} required error={errors.category_id}><NativeSelect value={v.category_id} onChange={(e) => { setV({ ...v, category_id: e.target.value }); setAttrs({}); setChecklist({}); }}>
                <option value="">{tr("Choose…")}</option>{cats?.map((c) => <option key={c.id} value={c.id}>{c.name_en}{c.is_illustrative ? " (illustrative)" : ""}</option>)}</NativeSelect></Field>
              <Field label={tr("Quantity")}><Input inputMode="numeric" value={v.quantity} onChange={set("quantity")} /></Field>
              <div className="sm:col-span-2"><Field label={tr("Description")} required error={errors.description}><Textarea rows={2} value={v.description} onChange={set("description")} /></Field></div>
              <Field label={tr("Brand")}><Input value={v.brand} onChange={set("brand")} /></Field>
              <Field label={tr("Model")}><Input value={v.model} onChange={set("model")} /></Field>
              <Field label={tr("Serial number / IMEI")} hint={tr("Duplicates on other items require a reason (BR-ITM-002)")}><Input value={v.serial_number} onChange={set("serial_number")} /></Field>
              <Field label={tr("Identifying marks")}><Input value={v.identifying_marks} onChange={set("identifying_marks")} /></Field>
            </div>
            {cats && cats.length === 0 && <Alert tone="warning" className="mt-3">{tr("No item categories are configured. A manager must create categories under Settings → Item categories.")}</Alert>}
            {cat && cat.attribute_schema.length > 0 && <div className="mt-4 grid gap-4 border-t pt-4 sm:grid-cols-3">
              {cat.attribute_schema.map((a) => <Field key={a.key} label={`${a.label}${a.unit ? ` (${a.unit})` : ""}`} required={a.required} error={errors[`attributes.${a.key}`]}>
                {a.type === "select" ? <NativeSelect value={String(attrs[a.key] ?? "")} onChange={(e) => setAttrs({ ...attrs, [a.key]: e.target.value })}><option value="">—</option>{a.options.map((o) => <option key={o}>{o}</option>)}</NativeSelect>
                  : a.type === "boolean" ? <input type="checkbox" checked={!!attrs[a.key]} onChange={(e) => setAttrs({ ...attrs, [a.key]: e.target.checked })} />
                    : <Input inputMode={a.type === "number" ? "decimal" : "text"} value={String(attrs[a.key] ?? "")} onChange={(e) => setAttrs({ ...attrs, [a.key]: e.target.value })} />}
              </Field>)}</div>}
          </Section>
          <Section title={tr("Condition")}>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label={tr("Condition grade")} required><NativeSelect value={v.condition_grade} onChange={set("condition_grade")}>{GRADES.map((g) => <option key={g}>{g}</option>)}</NativeSelect></Field>
              <Field label={tr("Accessories included")}><Input value={v.accessories} onChange={set("accessories")} /></Field>
              <div className="sm:col-span-2"><Field label={tr("Defects and condition notes")}><Textarea rows={2} value={v.condition_notes} onChange={set("condition_notes")} /></Field></div>
            </div>
            {cat && cat.condition_checklist.length > 0 && <div className="mt-3 flex flex-wrap gap-4">{cat.condition_checklist.map((c) =>
              <label key={c} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!checklist[c]} onChange={(e) => setChecklist({ ...checklist, [c]: e.target.checked })} /> {c}</label>)}</div>}
          </Section>
        </div>
        <div className="space-y-4">
          <Section title={tr("Valuation")} description={tr("Collateral value above market value requires manager approval (FR-ITM-007).")}>
            <div className="space-y-3">
              <Field label={tr("Currency")}><NativeSelect value={v.currency} onChange={set("currency")}>{(runtime?.currencies.length ? runtime.currencies : [v.currency]).map((c) => <option key={c}>{c}</option>)}</NativeSelect></Field>
              <Field label={tr("Estimated market value")} required error={errors.market_value}><MoneyInput value={v.market_value} onChange={(x) => setV({ ...v, market_value: x })} currency={v.currency} /></Field>
              <Field label={tr("Collateral (assessed) value")} required error={errors.assessed_value}><MoneyInput value={v.assessed_value} onChange={(x) => setV({ ...v, assessed_value: x })} currency={v.currency} /></Field>
              <Field label={tr("Valuation basis")} required error={errors.valuation_basis} hint={tr("e.g. 12.5 g × reference price, comparable sale")}><Textarea rows={2} value={v.valuation_basis} onChange={set("valuation_basis")} /></Field>
            </div>
          </Section>
          <Section title={tr("Intake photographs")} description={cat ? `Minimum ${cat.min_photos} for this category` : "JPEG or PNG"}>
            <input type="file" accept="image/jpeg,image/png" capture="environment" multiple onChange={(e) => setPhotos(Array.from(e.target.files ?? []))} aria-label={tr("Photos")} className="text-sm" />
            {photos.length > 0 && <p className="mt-2 text-xs text-muted-foreground">{photos.length} {tr("photo(s) selected")}</p>}
            {errors.photos && <p className="mt-2 text-xs text-destructive">{errors.photos}</p>}
          </Section>
          {serialDup && <Card className="border-warning/50 p-4"><p className="font-semibold">{tr("Serial number already recorded")}</p>
            <p className="text-sm text-muted-foreground">{tr("Found on:")} {serialDup.join(", ")}{tr(". Confirm with a reason to continue.")}</p>
            <Field label={tr("Reason")} required><Textarea value={dupReason} onChange={(e) => setDupReason(e.target.value)} /></Field></Card>}
          <Card className="p-4"><Button className="w-full" onClick={submit} disabled={busy || (!!serialDup && dupReason.trim().length < 3)}>{busy && <Loader2 className="animate-spin" />} {tr("Save item")}</Button></Card>
        </div>
      </div>
    </>
  );
}

export default function NewItem() { return <Suspense><Form /></Suspense>; }
