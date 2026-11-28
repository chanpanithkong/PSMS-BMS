"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { locationOptions } from "@/lib/locations";
import { use, useEffect, useState } from "react";
import { AlertTriangle, MoveRight, Tag } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Dialog, DialogContent, Input, NativeSelect, TBody, TD, TH, THead, TR, Table, Textarea } from "@/components/ui/primitives";
import { DL, ErrorState, Field, Money, PageHeader, Section, StatusBadge, useApi } from "@/components/common";

interface Item {
  id: string; item_number: string; description: string; brand: string | null; model: string | null; serial_number: string | null; quantity: number;
  condition_grade: string; condition_notes: string | null; accessories: string | null; currency: string; market_value: string; assessed_value: string;
  valuation_basis: string; valuation_date: string; status: string; attributes: Record<string, unknown>; seal_number: string | null; valuation_ok: boolean;
  category: { name: string; min_photos: number }; location: { id: string; code: string; name: string } | null; contract: { id: string; number: string; status: string } | null;
  customer_id: string; photos: { id: string; stage: string; taken_at: string }[]; open_incident: boolean; intake_confirmed: boolean;
}
interface History {
  movements: { id: number; type: string; from: string | null; to: string | null; status_before: string | null; status_after: string | null; reason: string | null; by: string; at: string }[];
  incidents: { id: string; type: string; status: string; description: string; resolution: string | null; created_at: string }[];
  appraisals: { stage: string; condition_grade: string | null; condition_notes: string | null; market_value: string | null; assessed_value: string | null; by: string; at: string }[];
  releases: { release_number: string; released_at: string; recipient: string; exception: boolean; reversed: boolean }[];
  disposal: { disposal_number: string; method: string; disposed_at: string; sale_price: string; proceeds: string | null; surplus_deficit: string | null } | null;
}
interface Loc { id: string; code: string; name: string; parent_id: string | null; is_active: boolean }

function Photo({ itemId, photoId }: { itemId: string; photoId: string }) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    let url: string | null = null;
    api.blob("GET", `/items/${itemId}/photos/${photoId}`).then((b) => { url = URL.createObjectURL(b); setSrc(url); }).catch(() => undefined);
    return () => { if (url) URL.revokeObjectURL(url); };
  }, [itemId, photoId]);
  // eslint-disable-next-line @next/next/no-img-element -- authenticated blob URL, not optimisable by next/image
  return src ? <img src={src} alt={tr("Item photograph")} className="aspect-square w-full rounded-md border object-cover" /> : <div className="aspect-square animate-pulse rounded-md bg-muted" />;
}

export default function ItemDetail({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { can } = useSession();
  const { data: it, error, reload } = useApi<Item>(`/items/${id}`);
  const { data: h, reload: reloadH } = useApi<History>(`/items/${id}/history`);
  const { data: locs } = useApi<Loc[]>("/storage-locations");
  const [dlg, setDlg] = useState<null | "intake" | "move" | "incident" | "observe">(null);
  const [form, setForm] = useState({ location_id: "", seal_number: "", reason: "", movement_type: "TRANSFER", type: "DAMAGED", notes: "" });
  if (error) return <ErrorState error={error} retry={reload} />;
  if (!it) return null;
  const refresh = () => { reload(); reloadH(); setDlg(null); };
  const act = async (fn: () => Promise<{ warning?: string | null } | unknown>, msg: string) => {
    try { const r = await fn() as { warning?: string | null }; toast.success(msg); if (r?.warning) toast.warning(r.warning); refresh(); } catch (e) { toast.error(errorMessage(e)); }
  };
  const inCustody = !!it.location;
  const label = async () => {
    const b = await api.blob("GET", `/items/${id}/label`);
    const url = URL.createObjectURL(b);
    const w = window.open("", "_blank");
    w?.document.write(`<title>${it.item_number}</title><body style="margin:8mm;font-family:sans-serif"><img src="${url}" style="width:70mm"/><p style="font-size:9pt">${it.item_number}</p><script>setTimeout(()=>print(),300)</script></body>`);
  };

  return (
    <>
      <PageHeader title={`${it.item_number}`} crumbs={[{ label: "Pawn items", href: "/items" }, { label: it.item_number }]} description={it.description}
        actions={<>
          <StatusBadge status={it.status} className="text-sm" />
          <Button size="sm" variant="outline" onClick={label}><Tag /> {tr("Print label")}</Button>
          {can("custody.manage") && it.status === "IN_CUSTODY" && !it.intake_confirmed && <Button size="sm" onClick={() => setDlg("intake")}>{tr("Confirm intake")}</Button>}
          {can("custody.manage") && inCustody && <Button size="sm" variant="outline" onClick={() => setDlg("move")}><MoveRight /> {tr("Move")}</Button>}
          {can("custody.manage") && !["RELEASED", "DISPOSED", "RETURNED", "DRAFT"].includes(it.status) && <Button size="sm" variant="outline" onClick={() => setDlg("incident")}><AlertTriangle /> {tr("Report incident")}</Button>}
          {can("item.edit", "custody.manage") && <Button size="sm" variant="ghost" onClick={() => setDlg("observe")}>{tr("Add observation")}</Button>}
        </>} />
      {!it.valuation_ok && <Alert tone="warning" className="mb-4" title={tr("Valuation exception pending")}>{tr("Collateral value exceeds market value; a manager must approve before contract activation.")}</Alert>}
      {it.open_incident && <Alert tone="danger" className="mb-4" title={tr("Open incident")}>{tr("Release, forfeiture and disposal are blocked until a manager resolves the incident (BR-ITM-006).")}</Alert>}
      <div className="grid gap-4 xl:grid-cols-3">
        <Section title={tr("Appraisal")} className="xl:col-span-2">
          <DL cols={3} items={[["Category", it.category.name], ["Brand / model", [it.brand, it.model].filter(Boolean).join(" ") || "—"], ["Serial", it.serial_number],
            ["Quantity", it.quantity], ["Condition", it.condition_grade], ["Accessories", it.accessories], ["Market value", <Money key="m" value={it.market_value} currency={it.currency} />],
            ["Collateral value", <Money key="a" value={it.assessed_value} currency={it.currency} />], ["Valuation date", it.valuation_date], ["Valuation basis", it.valuation_basis],
            ["Location", it.location ? `${it.location.code} · ${it.location.name}` : "—"], ["Seal / bag", it.seal_number],
            ["Contract", it.contract ? <Link key="c" className="text-primary hover:underline" href={`/contracts/${it.contract.id}`}>{it.contract.number}</Link> : "—"],
            ["Customer", <Link key="cu" className="text-primary hover:underline" href={`/customers/${it.customer_id}`}>{tr("Open profile")}</Link>],
            ...Object.entries(it.attributes).map(([k, v]) => [k.replace(/_/g, " "), String(v)] as [string, string])]} />
          {it.condition_notes && <p className="mt-3 text-sm"><span className="text-muted-foreground">{tr("Condition notes:")} </span>{it.condition_notes}</p>}
        </Section>
        <Section title={`Photographs (${it.photos.length})`}>
          {it.photos.length === 0 ? <p className="text-sm text-muted-foreground">{tr("No photographs. Minimum")} {it.category.min_photos} {tr("required at intake.")}</p> :
            <div className="grid grid-cols-3 gap-2">{it.photos.map((p) => <div key={p.id}><Photo itemId={id} photoId={p.id} /><p className="mt-0.5 text-[10px] text-muted-foreground">{p.stage}</p></div>)}</div>}
          {can("item.edit", "custody.manage") && <label className="mt-3 inline-flex cursor-pointer items-center rounded-md border px-3 py-1.5 text-sm hover:bg-accent">{tr("Add photo")}
            <input type="file" accept="image/jpeg,image/png" capture="environment" className="sr-only" onChange={async (e) => {
              const f = e.target.files?.[0]; if (!f) return;
              const fd = new FormData(); fd.append("file", f); fd.append("stage", it.status === "DRAFT" ? "INTAKE" : "CUSTODY");
              await act(() => api.upload(`/items/${id}/photos`, fd), "Photo added");
            }} /></label>}
        </Section>
      </div>
      <Section title={tr("Custody and disposition trail")} description={tr("Append-only; corrections are new movements (FR-INV-010).")} className="mt-4">
        <Table><THead><TR><TH>{tr("When")}</TH><TH>{tr("Movement")}</TH><TH>{tr("From")}</TH><TH>{tr("To")}</TH><TH>{tr("Status")}</TH><TH>{tr("By")}</TH><TH>{tr("Reason")}</TH></TR></THead>
          <TBody>{h?.movements.map((m) => <TR key={m.id}><TD className="whitespace-nowrap">{new Date(m.at).toLocaleString()}</TD><TD>{m.type}</TD><TD>{m.from ?? "—"}</TD><TD>{m.to ?? "—"}</TD>
            <TD className="text-xs">{m.status_before} → {m.status_after}</TD><TD>{m.by}</TD><TD className="max-w-xs truncate">{m.reason}</TD></TR>)}</TBody></Table>
      </Section>
      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Section title={tr("Appraisal history")}>
          <ul className="space-y-2 text-sm">{h?.appraisals.map((a, i) => <li key={i} className="border-b pb-2"><b>{a.stage}</b> · {new Date(a.at).toLocaleDateString()} · {a.by}
            <p className="text-muted-foreground">{[a.condition_grade, a.condition_notes, a.assessed_value && `collateral ${a.assessed_value}`].filter(Boolean).join(" · ")}</p></li>)}</ul>
        </Section>
        <Section title={tr("Incidents, releases and disposal")}>
          <ul className="space-y-2 text-sm">
            {h?.incidents.map((x) => <li key={x.id}><StatusBadge status={x.status} /> {x.type} — {x.description}{x.resolution && ` (resolved: ${x.resolution})`}</li>)}
            {h?.releases.map((r) => <li key={r.release_number}>{tr("Release")} {r.release_number} to {r.recipient} on {r.released_at.slice(0, 10)}{r.exception && " · exception"}{r.reversed && " · reversed"}</li>)}
            {h?.disposal && <li>{tr("Disposal")} {h.disposal.disposal_number} by {h.disposal.method} on {h.disposal.disposed_at}{tr(": sale")} {h.disposal.sale_price}{tr(", surplus/deficit")} {h.disposal.surplus_deficit}</li>}
            {!h?.incidents.length && !h?.releases.length && !h?.disposal && <li className="text-muted-foreground">{tr("None.")}</li>}
          </ul>
        </Section>
      </div>

      <Dialog open={dlg === "intake" || dlg === "move"} onOpenChange={(o) => !o && setDlg(null)}>
        <DialogContent title={dlg === "intake" ? "Confirm intake into custody" : "Record custody movement"} description={tr("The item will show at the new location once recorded.")}>
          {dlg === "move" && <Field label={tr("Movement type")}><NativeSelect value={form.movement_type} onChange={(e) => setForm({ ...form, movement_type: e.target.value })}>
            <option value="TRANSFER">{tr("Transfer")}</option><option value="RETRIEVE">{tr("Retrieve for inspection")}</option><option value="RETURN_TO_LOCATION">{tr("Return to location")}</option></NativeSelect></Field>}
          <Field label={tr("Storage location")} required><NativeSelect value={form.location_id} onChange={(e) => setForm({ ...form, location_id: e.target.value })}>
            <option value="">{tr("Choose…")}</option>{locationOptions(locs).map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}</NativeSelect></Field>
          {dlg === "intake" ? <Field label={tr("Seal / bag number")}><Input value={form.seal_number} onChange={(e) => setForm({ ...form, seal_number: e.target.value })} /></Field>
            : <Field label={tr("Reason")} required><Input value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></Field>}
          <div className="flex justify-end"><Button disabled={!form.location_id || (dlg === "move" && form.reason.length < 2)} onClick={() => dlg === "intake"
            ? act(() => api.post(`/items/${id}/intake`, { location_id: form.location_id, seal_number: form.seal_number || null }), "Intake confirmed")
            : act(() => api.post(`/items/${id}/movements`, { movement_type: form.movement_type, to_location_id: form.location_id, reason: form.reason }), "Movement recorded")}>{tr("Save")}</Button></div>
        </DialogContent>
      </Dialog>
      <Dialog open={dlg === "incident"} onOpenChange={(o) => !o && setDlg(null)}>
        <DialogContent title={tr("Report incident")} description={tr("Managers are notified. Missing/damaged items are blocked from release until reviewed.")}>
          <Field label={tr("Type")}><NativeSelect value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value })}><option>DAMAGED</option><option>MISSING</option><option>OTHER</option></NativeSelect></Field>
          <Field label={tr("Description")} required><Textarea value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></Field>
          <div className="flex justify-end"><Button variant="destructive" disabled={form.notes.length < 3} onClick={() => act(() => api.post(`/items/${id}/incidents`, { type: form.type, description: form.notes }), "Incident reported")}>{tr("Report")}</Button></div>
        </DialogContent>
      </Dialog>
      <Dialog open={dlg === "observe"} onOpenChange={(o) => !o && setDlg(null)}>
        <DialogContent title={tr("Add condition observation")} description={tr("Intake condition cannot be edited after activation; observations are recorded separately (FR-ITM-004).")}>
          <Field label={tr("Observation")} required><Textarea value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></Field>
          <div className="flex justify-end"><Button disabled={form.notes.length < 2} onClick={() => act(() => api.post(`/items/${id}/observations`, { notes: form.notes }), "Observation recorded")}>{tr("Save")}</Button></div>
        </DialogContent>
      </Dialog>
    </>
  );
}
