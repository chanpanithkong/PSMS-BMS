"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { use, useEffect, useState } from "react";
import { Camera, Eye, FileUp, Plus, ShieldAlert, UserRound } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage, openFile } from "@/lib/api";
import { useSession } from "@/lib/session";
import { label, moneyMap } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge, Dialog, DialogContent, Input, NativeSelect, TBody, TD, TH, THead, TR, Table, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/primitives";
import { DL, EmptyState, ErrorState, Field, Money, PageHeader, ReasonDialog, Section, StatusBadge, useApi } from "@/components/common";
import { WebcamCapture } from "@/components/webcam-capture";

/** Latest customer photograph (a sensitive customer document, FR-CUS-010), loaded privately as a blob. */
function CustomerPhoto({ customerId, docId }: { customerId: string; docId: string | undefined }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!docId) return;
    let u: string | null = null, live = true;
    api.blob("GET", `/customers/${customerId}/documents/${docId}/file`).then((b) => { if (live) { u = URL.createObjectURL(b); setUrl(u); } }).catch(() => undefined);
    return () => { live = false; if (u) URL.revokeObjectURL(u); };
  }, [customerId, docId]);
  return <span className="grid size-16 shrink-0 place-items-center overflow-hidden rounded-lg border bg-muted text-muted-foreground">
    {/* eslint-disable-next-line @next/next/no-img-element */}
    {docId && url ? <img src={url} alt={tr("Customer photograph")} className="size-full object-cover" /> : <UserRound className="size-7" />}</span>;
}

interface Ident { id: string; id_type: string; masked_number: string; issuer: string | null; issue_date: string | null; expiry_date: string | null; expired: boolean; verified: boolean; verification_method: string | null; duplicate_override: boolean }
interface Profile {
  id: string; customer_number: string; full_name_en: string; full_name_km: string | null; status: string; status_reason: string | null;
  primary_phone: string | null; date_of_birth: string | null; address: string | null; gender: string | null; nationality: string | null;
  occupation: string | null; notes: string | null; preferred_language: string; created_at: string; sensitive_visible: boolean; row_version: number;
  contacts: { id: string; type: string; value: string; is_primary: boolean; consent_sms: boolean; consent_email: boolean }[];
  identifications: Ident[]; documents: { id: string; doc_type: string; is_sensitive: boolean; created_at: string }[];
}
interface Overview {
  contracts: { id: string; contract_number: string | null; draft_number: string; status: string; condition: string | null; currency: string; principal: string; maturity_date: string | null; quote?: { total: string } | null }[];
  payments: { id: string; receipt_number: string; payment_type: string; amount: string; currency: string; method: string; business_date: string; status: string }[];
  renewals: { contract_id: string; renewal_no: number; renewal_date: string; new_maturity: string; amount_paid: string }[];
  notices: { notice_number: string; notice_type: string; issued_at: string; delivery_method: string }[];
  items: { id: string; item_number: string; description: string; status: string; assessed_value: string; currency: string }[];
  outstanding_by_currency: Record<string, string>;
}

export default function CustomerProfile({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { can, runtime } = useSession();
  const { data: c, error, reload } = useApi<Profile>(`/customers/${id}`);
  const { data: ov, reload: reloadOv } = useApi<Overview>(can("contract.view") ? `/customers/${id}/history` : null);
  const [revealed, setRevealed] = useState<Record<string, string>>({});
  const [revealFor, setRevealFor] = useState<string | null>(null);
  const [statusOpen, setStatusOpen] = useState(false);
  const [newStatus, setNewStatus] = useState("RESTRICTED");
  const [idOpen, setIdOpen] = useState(false);
  const [camOpen, setCamOpen] = useState(false);
  const [ident, setIdent] = useState({ id_type: "", id_number: "", expiry_date: "", verified: false, verification_method: "" });
  if (error) return <ErrorState error={error} retry={reload} />;
  if (!c) return null;

  const photo = c.documents.find((d) => d.doc_type === "PHOTO");
  const savePhoto = async (file: File) => {
    const fd = new FormData();
    fd.append("file", file); fd.append("doc_type", "PHOTO"); fd.append("is_sensitive", "true");
    try { await api.upload(`/customers/${id}/documents`, fd); toast.success(tr("Photograph saved to the customer documents")); reload(); }
    catch (e) { toast.error(errorMessage(e)); throw e; }
  };
  const upload = async (file: File) => {
    const fd = new FormData();
    fd.append("file", file); fd.append("doc_type", "ID_COPY"); fd.append("is_sensitive", "true");
    try { await api.upload(`/customers/${id}/documents`, fd); toast.success(tr("Document uploaded")); reload(); } catch (e) { toast.error(errorMessage(e)); }
  };

  return (
    <>
      <div className="mb-2 flex items-center gap-3"><CustomerPhoto customerId={c.id} docId={photo?.id} />
        {runtime?.customer_photo_permitted && can("customer.edit") && <Button size="sm" variant="outline" onClick={() => setCamOpen(true)}><Camera /> {photo ? "Retake photo" : "Take photo"}</Button>}</div>
      <WebcamCapture open={camOpen} onOpenChange={setCamOpen} onCapture={savePhoto} title={`Photograph of ${c.full_name_en}`} />
      <PageHeader title={c.full_name_en} crumbs={[{ label: "Customers", href: "/customers" }, { label: c.customer_number }]}
        description={`${c.customer_number}${c.full_name_km ? " · " + c.full_name_km : ""} · registered ${c.created_at.slice(0, 10)}`}
        actions={<>
          <StatusBadge status={c.status} className="text-sm" />
          {can("contract.create") && <Button asChild size="sm"><Link href={`/contracts/new?customer=${c.id}`}><Plus /> {tr("New contract")}</Link></Button>}
          {can("item.create") && <Button asChild size="sm" variant="outline"><Link href={`/items/new?customer=${c.id}`}>{tr("Register item")}</Link></Button>}
          {can("customer.status.manage") && <Button size="sm" variant="outline" onClick={() => setStatusOpen(true)}><ShieldAlert /> {tr("Change status")}</Button>}
        </>} />
      {c.status !== "ACTIVE" && <div className="mb-4 rounded-lg border border-warning/40 bg-warning/8 px-4 py-2 text-sm">{tr("Status")} <b>{c.status}</b>{c.status_reason && `: ${c.status_reason}`}</div>}
      <div className="grid gap-4 xl:grid-cols-3">
        <Section title={tr("Profile")} className="xl:col-span-2">
          <DL cols={3} items={[["Primary phone", c.primary_phone], ["Date of birth", c.date_of_birth], ["Gender", c.gender], ["Nationality", c.nationality],
            ["Occupation", c.occupation], ["Language", c.preferred_language === "km" ? "Khmer" : "English"], ["Address", c.address],
            ["Outstanding (engine payoff)", ov ? moneyMap(ov.outstanding_by_currency) : "—"], ["Notes", c.notes]]} />
          {!c.sensitive_visible && <p className="mt-3 text-xs text-muted-foreground">{tr("Some fields are masked for your role (FR-CUS-011).")}</p>}
        </Section>
        <Section title={tr("Identification")} actions={can("customer.edit") && (runtime?.id_types.length ?? 0) > 0 && <Button size="sm" variant="outline" onClick={() => { setIdent({ ...ident, id_type: runtime!.id_types[0] }); setIdOpen(true); }}><Plus /> {tr("Add")}</Button>}>
          {c.identifications.length === 0 ? <p className="text-sm text-muted-foreground">{tr("No identification recorded.")}</p> :
            <ul className="space-y-2">{c.identifications.map((i) => (
              <li key={i.id} className="rounded-md border p-2.5 text-sm">
                <div className="flex items-center justify-between gap-2"><b>{i.id_type}</b>
                  <span className="flex gap-1">{i.verified ? <Badge tone="success">{tr("Verified")}</Badge> : <Badge tone="warning">{tr("Unverified")}</Badge>}{i.expired && <Badge tone="danger">{tr("Expired")}</Badge>}</span></div>
                <div className="mt-1 flex items-center justify-between gap-2"><span className="tabular">{revealed[i.id] ?? i.masked_number}</span>
                  {can("customer.id.view") && !revealed[i.id] && <Button size="sm" variant="ghost" onClick={() => setRevealFor(i.id)}><Eye /> {tr("Reveal")}</Button>}</div>
                <p className="text-xs text-muted-foreground">{i.issuer ?? ""} {i.expiry_date && `· expires ${i.expiry_date}`}</p>
                {!i.verified && can("customer.id.view") && can("customer.edit") && <Button size="sm" variant="link" className="h-auto p-0" onClick={async () => {
                  try { await api.post(`/customers/${id}/identifications/${i.id}/verify`, { verification_method: "Original sighted" }); reload(); } catch (e) { toast.error(errorMessage(e)); }
                }}>{tr("Mark verified")}</Button>}
              </li>))}</ul>}
        </Section>
      </div>
      <Tabs defaultValue="contracts" className="mt-5">
        <TabsList><TabsTrigger value="contracts">{tr("Contracts (")}{ov?.contracts.length ?? 0})</TabsTrigger><TabsTrigger value="payments">{tr("Payments")}</TabsTrigger>
          <TabsTrigger value="items">{tr("Items")}</TabsTrigger><TabsTrigger value="notices">{tr("Notices & renewals")}</TabsTrigger><TabsTrigger value="documents">{tr("Documents")}</TabsTrigger><TabsTrigger value="contacts">{tr("Contacts")}</TabsTrigger></TabsList>
        <TabsContent value="contracts"><Section title={tr("Contracts (all statuses)")}>
          {!ov?.contracts.length ? <EmptyState title={tr("No contracts")} /> : <Table><THead><TR><TH>{tr("Contract")}</TH><TH>{tr("Status")}</TH><TH>{tr("Maturity")}</TH><TH className="text-right">{tr("Principal")}</TH><TH className="text-right">{tr("Payoff today")}</TH></TR></THead>
            <TBody>{ov.contracts.map((k) => <TR key={k.id}><TD><Link className="font-medium text-primary hover:underline" href={`/contracts/${k.id}`}>{k.contract_number ?? k.draft_number}</Link></TD>
              <TD className="space-x-1"><StatusBadge status={k.status} /><StatusBadge status={k.condition} /></TD><TD>{k.maturity_date ?? "—"}</TD>
              <TD className="text-right"><Money value={k.principal} currency={k.currency} /></TD><TD className="text-right">{k.quote ? <Money value={k.quote.total} currency={k.currency} /> : "—"}</TD></TR>)}</TBody></Table>}
        </Section></TabsContent>
        <TabsContent value="payments"><Section title={tr("Payment history")}>
          {!ov?.payments.length ? <EmptyState title={tr("No payments")} /> : <Table><THead><TR><TH>{tr("Receipt")}</TH><TH>{tr("Date")}</TH><TH>{tr("Type")}</TH><TH>{tr("Method")}</TH><TH>{tr("Status")}</TH><TH className="text-right">{tr("Amount")}</TH></TR></THead>
            <TBody>{ov.payments.map((p) => <TR key={p.id}><TD><Link className="text-primary hover:underline" href={`/payments/${p.id}`}>{p.receipt_number}</Link></TD><TD>{p.business_date}</TD><TD>{p.payment_type}</TD><TD>{p.method}</TD><TD><StatusBadge status={p.status} /></TD><TD className="text-right"><Money value={p.amount} currency={p.currency} /></TD></TR>)}</TBody></Table>}
        </Section></TabsContent>
        <TabsContent value="items"><Section title={tr("Items pledged")}>
          {!ov?.items.length ? <EmptyState title={tr("No items")} /> : <Table><THead><TR><TH>{tr("Item")}</TH><TH>{tr("Description")}</TH><TH>{tr("Status")}</TH><TH className="text-right">{tr("Collateral value")}</TH></TR></THead>
            <TBody>{ov.items.map((i) => <TR key={i.id}><TD><Link className="text-primary hover:underline" href={`/items/${i.id}`}>{i.item_number}</Link></TD><TD>{i.description}</TD><TD><StatusBadge status={i.status} /></TD><TD className="text-right"><Money value={i.assessed_value} currency={i.currency} /></TD></TR>)}</TBody></Table>}
        </Section></TabsContent>
        <TabsContent value="notices"><Section title={tr("Notices and renewals")}>
          <ul className="space-y-1.5 text-sm">{ov?.notices.map((n) => <li key={n.notice_number}>{n.issued_at.slice(0, 10)} {tr("· notice")} {n.notice_number} ({n.notice_type}, {n.delivery_method})</li>)}
            {ov?.renewals.map((r) => <li key={r.contract_id + r.renewal_no}>{r.renewal_date} {tr("· renewal #")}{r.renewal_no}{tr(", new maturity")} {r.new_maturity}{tr(", paid")} <Money value={r.amount_paid} /></li>)}
            {!ov?.notices.length && !ov?.renewals.length && <li className="text-muted-foreground">{tr("None recorded.")}</li>}</ul>
        </Section></TabsContent>
        <TabsContent value="documents"><Section title={tr("Customer documents")} description={tr("JPEG, PNG or PDF up to 10 MB. Files are private; downloads of sensitive documents are audited.")}
          actions={can("customer.edit") && <label className="inline-flex cursor-pointer items-center gap-2 rounded-md border px-3 py-1.5 text-sm hover:bg-accent"><FileUp className="size-4" /> {tr("Upload")}
            <input type="file" className="sr-only" accept="image/jpeg,image/png,application/pdf" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} /></label>}>
          {!c.documents.length ? <EmptyState title={tr("No documents")} /> : <ul className="divide-y">{c.documents.map((d) => <li key={d.id} className="flex items-center justify-between py-2 text-sm">
            <span>{d.doc_type} · {d.created_at.slice(0, 10)} {d.is_sensitive && <Badge tone="warning">{tr("Sensitive")}</Badge>}</span>
            <Button size="sm" variant="outline" onClick={() => openFile(`/customers/${id}/documents/${d.id}/file`).catch((e) => toast.error(errorMessage(e)))}>{tr("Open")}</Button></li>)}</ul>}
        </Section></TabsContent>
        <TabsContent value="contacts"><Section title={tr("Contacts")}>
          <ContactConsent key={c.row_version} profile={c} editable={can("customer.edit")} onSaved={reload} />
        </Section></TabsContent>
      </Tabs>
      <ReasonDialog open={!!revealFor} onOpenChange={(o) => !o && setRevealFor(null)} title={tr("Reveal identification number")} description={tr("Full ID access is audited (NFR-PRIV-002).")} submitLabel={tr("Reveal")}
        onSubmit={async (reason) => { const r = await api.post<{ id_number: string }>(`/customers/${id}/identifications/${revealFor}/reveal`, { reason }); setRevealed((s) => ({ ...s, [revealFor!]: r.id_number })); }} />
      <Dialog open={statusOpen} onOpenChange={setStatusOpen}><DialogContent title={tr("Change customer status")} description={tr("Blocked customers cannot receive new contracts; restricted customers require approval (BR-CUS-003).")}>
        <Field label={tr("New status")}><NativeSelect value={newStatus} onChange={(e) => setNewStatus(e.target.value)}>{["ACTIVE", "RESTRICTED", "BLOCKED", "INACTIVE", "DECEASED"].map((s) => <option key={s}>{s}</option>)}</NativeSelect></Field>
        <StatusReason onSubmit={async (reason) => { await api.post(`/customers/${id}/status`, { status: newStatus, reason }); setStatusOpen(false); toast.success(tr("Status updated")); reload(); reloadOv(); }} />
      </DialogContent></Dialog>
      <Dialog open={idOpen} onOpenChange={setIdOpen}><DialogContent title={tr("Add identification")}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={tr("Type")}><NativeSelect value={ident.id_type} onChange={(e) => setIdent({ ...ident, id_type: e.target.value })}>{runtime?.id_types.map((t) => <option key={t}>{t}</option>)}</NativeSelect></Field>
          <Field label={tr("Number")}><Input autoComplete="off" value={ident.id_number} onChange={(e) => setIdent({ ...ident, id_number: e.target.value })} /></Field>
          <Field label={tr("Expiry date")}><Input type="date" value={ident.expiry_date} onChange={(e) => setIdent({ ...ident, expiry_date: e.target.value })} /></Field>
          {can("customer.id.view") && <label className="flex items-end gap-2 text-sm"><input type="checkbox" checked={ident.verified} onChange={(e) => setIdent({ ...ident, verified: e.target.checked, verification_method: "Original sighted" })} /> {tr("Verified")}</label>}
        </div>
        <div className="flex justify-end"><Button onClick={async () => {
          try { await api.post(`/customers/${id}/identifications`, { ...ident, expiry_date: ident.expiry_date || null, verification_method: ident.verification_method || null }); setIdOpen(false); reload(); }
          catch (e) { toast.error(errorMessage(e)); } }}>{tr("Save")}</Button></div>
      </DialogContent></Dialog>
    </>
  );
}

function StatusReason({ onSubmit }: { onSubmit: (r: string) => Promise<void> }) {
  const [r, setR] = useState("");
  return <><Field label={tr("Reason")} required><Input value={r} onChange={(e) => setR(e.target.value)} /></Field>
    <div className="flex justify-end"><Button disabled={r.trim().length < 3} onClick={() => onSubmit(r).catch((e) => toast.error(errorMessage(e)))}>{tr("Save status")}</Button></div></>;
}

/** Reminder and document consent per contact (FR-MAT-003 AC1, FR-DOC-009); saved as a new contact version, audited. */
function ContactConsent({ profile, editable, onSaved }: { profile: Profile; editable: boolean; onSaved: () => void }) {
  const [rows, setRows] = useState(profile.contacts);
  const [busy, setBusy] = useState(false);
  const dirty = rows.some((r, i) => r.consent_sms !== profile.contacts[i].consent_sms || r.consent_email !== profile.contacts[i].consent_email);
  const save = async () => {
    setBusy(true);
    try {
      await api.patch(`/customers/${profile.id}`, { row_version: profile.row_version,
        contacts: rows.map(({ type, value, is_primary, consent_sms, consent_email }) => ({ type, value, is_primary, consent_sms, consent_email })) });
      toast.success(tr("Consent saved")); onSaved();
    } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); }
  };
  const set = (i: number, k: "consent_sms" | "consent_email", v: boolean) => setRows(rows.map((r, j) => (j === i ? { ...r, [k]: v } : r)));
  return <div className="space-y-2 text-sm">
    <ul className="divide-y rounded-md border">{rows.map((x, i) => <li key={x.id} className="flex flex-wrap items-center gap-3 px-3 py-2">
      <span className="min-w-0 flex-1">{tr(label(x.type))}: <b className="font-medium">{x.value}</b> {x.is_primary && <Badge tone="primary">{tr("Primary")}</Badge>}</span>
      {x.type !== "EMAIL" && <label className="flex items-center gap-1.5 text-xs"><input type="checkbox" disabled={!editable} checked={x.consent_sms} onChange={(e) => set(i, "consent_sms", e.target.checked)} /> {tr("SMS consent")}</label>}
      {x.type === "EMAIL" && <label className="flex items-center gap-1.5 text-xs"><input type="checkbox" disabled={!editable} checked={x.consent_email} onChange={(e) => set(i, "consent_email", e.target.checked)} /> {tr("Email consent")}</label>}
    </li>)}</ul>
    <p className="text-xs text-muted-foreground">{tr("Only contacts with consent receive maturity reminders and emailed documents; for the others staff get a call task.")}</p>
    {editable && dirty && <Button size="sm" disabled={busy} onClick={save}>{tr("Save consent")}</Button>}
  </div>;
}

