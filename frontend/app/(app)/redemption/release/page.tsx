"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { Suspense, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import type { ColumnDef } from "@tanstack/react-table";
import { CheckCircle2 } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage, newKey, openFile } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Checkbox, Input, Label, NativeSelect, Textarea } from "@/components/ui/primitives";
import { ConfirmDialog, DataTable, Field, Money, PageHeader, ReasonDialog, RuleList, Section, StatusBadge } from "@/components/common";
import { ContractCard, ContractLookup, type ContractSummary } from "@/components/counter";

interface Ready { outstanding: string; blockers: { rule_id: string; message: string }[]; exception_approved: boolean; redemption_cashier_id: string | null; sod_enforced: boolean; representative_allowed: boolean;
  items: { id: string; item_number: string; description: string; status: string; location: { code: string } | null }[] }

function Release() {
  const sp = useSearchParams();
  const { me, can, runtime } = useSession();
  const [c, setC] = useState<ContractSummary | null>(null);
  const [r, setR] = useState<Ready | null>(null);
  const [v, setV] = useState({ ticket_number: "", lost_ticket: false, recipient_name: "", recipient_id_type: "", recipient_id_ref: "", is_representative: false,
    identity_checked: false, id_matches_record: false, condition_note: "", customer_acknowledged: false, sod_override_reason: "" });
  const [confirm, setConfirm] = useState(false);
  const [exc, setExc] = useState(false);
  const [excForm, setExcForm] = useState({ reason_category: "LOST_TICKET", write_off: false });
  const [revFor, setRevFor] = useState<string | null>(null);
  const [done, setDone] = useState<{ release_id: string; release_number: string } | null>(null);
  const key = useRef(newKey());
  useEffect(() => {
    if (!c) { setR(null); return; }
    api.get<Ready>(`/contracts/${c.id}/release-readiness`).then(setR).catch((e) => toast.error(errorMessage(e)));
    setV((s) => ({ ...s, recipient_name: c.customer.full_name_en, recipient_id_type: runtime?.id_types[0] ?? "" }));
  }, [c, runtime]);
  const sameUser = r?.sod_enforced && r.redemption_cashier_id === me?.id;
  const ok = r && r.blockers.length === 0 && v.identity_checked && (v.lost_ticket || v.ticket_number.trim()) && v.recipient_name.trim().length > 1 && v.recipient_id_ref.trim().length > 2 && !sameUser;

  return (
    <>
      <PageHeader title={tr("Item release")} crumbs={[{ label: "Redemption" }, { label: "Item release" }]}
        description={tr("Release only when the balance is exactly zero (or an owner-approved exception exists), the ticket is presented and identity verified (BR-REL-001/002).")} />
      <div className="grid gap-4 xl:grid-cols-5">
        <div className="space-y-4 xl:col-span-3">
          <Section title={tr("Find contract")}><ContractLookup onFound={(x) => { setC(x); setDone(null); key.current = newKey(); }} initialId={sp.get("contract")} />{c && <div className="mt-3"><ContractCard c={c} /></div>}</Section>
          {r && <Section title={tr("Release readiness")}>
            <p className="mb-2 text-sm">{tr("Outstanding balance:")} <Money value={r.outstanding} currency={c?.currency} className="font-semibold" />{r.exception_approved && <span className="ml-2"><StatusBadge status="APPROVED" /> {tr("exception")}</span>}</p>
            {r.blockers.length > 0 ? <RuleList items={r.blockers.map((b) => ({ ...b, ok: false }))} /> : <p className="text-sm text-success">{tr("Ready for release.")}</p>}
            {sameUser && <Alert tone="danger" className="mt-3">{tr("You received the redemption payment for this contract. Another custodian must release the items (BR-AUT-003).")}</Alert>}
            {can("item.release.exception.request") && r.blockers.length > 0 && !r.exception_approved && <Button size="sm" variant="outline" className="mt-3" onClick={() => setExc(true)}>{tr("Request exception release (owner approval)")}</Button>}
            <ul className="mt-4 divide-y rounded-md border text-sm">{r.items.map((i) => <li key={i.id} className="flex justify-between gap-2 px-3 py-2"><span><b>{i.item_number}</b> · {i.description}</span>
              <span className="flex gap-2"><StatusBadge status={i.status} /><span className="text-muted-foreground">{i.location?.code ?? "—"}</span></span></li>)}</ul>
          </Section>}
        </div>
        <div className="space-y-4 xl:col-span-2">
          {r && !done && can("item.release") && <Section title={tr("Verification")}>
            <div className="space-y-3">
              <Field label={tr("Ticket number presented")} required={!v.lost_ticket}><Input value={v.ticket_number} disabled={v.lost_ticket} onChange={(e) => setV({ ...v, ticket_number: e.target.value })} placeholder={tr("Scan ticket")} /></Field>
              <Label className="flex items-center gap-2"><Checkbox checked={v.lost_ticket} onCheckedChange={(x) => setV({ ...v, lost_ticket: !!x })} /> {tr("Lost ticket procedure")}</Label>
              <Field label={tr("Recipient name")} required><Input value={v.recipient_name} onChange={(e) => setV({ ...v, recipient_name: e.target.value })} /></Field>
              <div className="grid grid-cols-2 gap-2">
                <Field label={tr("ID type")} required><NativeSelect value={v.recipient_id_type} onChange={(e) => setV({ ...v, recipient_id_type: e.target.value })}>{(runtime?.id_types.length ? runtime.id_types : ["OTHER"]).map((t) => <option key={t}>{t}</option>)}</NativeSelect></Field>
                <Field label={tr("ID number")} required><Input autoComplete="off" value={v.recipient_id_ref} onChange={(e) => setV({ ...v, recipient_id_ref: e.target.value })} /></Field>
              </div>
              {r.representative_allowed && <Label className="flex items-center gap-2"><Checkbox checked={v.is_representative} onCheckedChange={(x) => setV({ ...v, is_representative: !!x })} /> {tr("Authorised representative")}</Label>}
              <Label className="flex items-center gap-2"><Checkbox checked={v.identity_checked} onCheckedChange={(x) => setV({ ...v, identity_checked: !!x })} /> {tr("Identity checked against original ID")}</Label>
              <Label className="flex items-center gap-2"><Checkbox checked={v.id_matches_record} onCheckedChange={(x) => setV({ ...v, id_matches_record: !!x })} /> {tr("ID matches the customer record")}</Label>
              <Field label={tr("Condition at release")}><Textarea rows={2} value={v.condition_note} onChange={(e) => setV({ ...v, condition_note: e.target.value })} /></Field>
              <Label className="flex items-center gap-2"><Checkbox checked={v.customer_acknowledged} onCheckedChange={(x) => setV({ ...v, customer_acknowledged: !!x })} /> {tr("Customer acknowledged receipt")}</Label>
              <Button className="w-full" disabled={!ok} onClick={() => setConfirm(true)}>{tr("Review release")}</Button>
            </div>
          </Section>}
          {done && <Section title={tr("Items released")}><div className="flex items-center gap-2 text-success"><CheckCircle2 /> {tr("Release")} <b>{done.release_number}</b></div>
            <div className="mt-3 flex gap-2"><Button variant="outline" onClick={async () => {
              const d = await api.get<{ items: { id: string }[] }>("/documents", { entity_id: done.release_id, page_size: 1 });
              if (d.items[0]) openFile(`/documents/${d.items[0].id}/pdf`); else toast.info(tr("The redemption receipt is being generated; try again shortly."));
            }}>{tr("Redemption receipt")}</Button><Button asChild variant="ghost"><Link href={`/contracts/${c!.id}`}>{tr("Contract")}</Link></Button></div></Section>}
        </div>
      </div>
      <Section title={tr("Recent releases")} className="mt-4">
        <DataTable<{ id: string; release_number: string; contract_number: string; recipient_name: string; business_date: string; is_exception: boolean; reversed: boolean }>
          path="/releases" columns={[{ header: "Release", accessorKey: "release_number" }, { header: "Contract", accessorKey: "contract_number" }, { header: "Recipient", accessorKey: "recipient_name" },
            { header: "Date", accessorKey: "business_date" }, { header: "Flags", cell: ({ row }) => <>{row.original.is_exception && <StatusBadge status="EXCEPTION" />}{row.original.reversed && <StatusBadge status="REVERSED" />}</> },
            { header: "", id: "rev", cell: ({ row }) => can("item.release.reverse") && !row.original.reversed && row.original.business_date === me?.business_date ? <Button size="sm" variant="ghost" onClick={() => setRevFor(row.original.id)}>{tr("Reverse (same day)")}</Button> : null },
          ] as ColumnDef<{ id: string; release_number: string; contract_number: string; recipient_name: string; business_date: string; is_exception: boolean; reversed: boolean }, unknown>[]} />
      </Section>
      {c && <ConfirmDialog open={confirm} onOpenChange={setConfirm} title={tr("Confirm item release")} confirmLabel={tr("Release items")}
        lines={[["Contract", c.contract_number], ["Recipient", `${v.recipient_name} (${v.recipient_id_type})`], ["Items", r?.items.map((i) => i.item_number).join(", ")]]}
        effect={tr("Records the release, appends a release movement for each item and clears its storage location, and closes the contract as Redeemed.")}
        onConfirm={async () => {
          const res = await api.post<{ release_id: string; release_number: string }>(`/contracts/${c.id}/release`, {
            ticket_number: v.lost_ticket ? null : v.ticket_number, lost_ticket: v.lost_ticket, recipient_name: v.recipient_name, recipient_id_type: v.recipient_id_type,
            recipient_id_ref: v.recipient_id_ref, is_representative: v.is_representative, verification: { identity_checked: v.identity_checked, id_matches_record: v.id_matches_record },
            condition_note: v.condition_note || null, customer_acknowledged: v.customer_acknowledged, sod_override_reason: v.sod_override_reason || null }, key.current);
          setDone(res); toast.success(tr("Items released"));
        }} />}
      {c && <ConfirmDialog open={exc} onOpenChange={setExc} title={tr("Request exception release")} confirmLabel={tr("Send to owner")} requireReason="Incident note"
        lines={[["Reason category", <NativeSelect key="r" value={excForm.reason_category} onChange={(e) => setExcForm({ ...excForm, reason_category: e.target.value })}>
          {["LOST_TICKET", "COURT_ORDER", "SETTLEMENT_AGREEMENT", "WRITE_OFF", "OTHER"].map((x) => <option key={x}>{x}</option>)}</NativeSelect>],
          ["Write off outstanding balance", <Checkbox key="w" checked={excForm.write_off} onCheckedChange={(x) => setExcForm({ ...excForm, write_off: !!x })} />]]}
        effect={tr("The business owner must approve (BR-REL-003). Exception releases are flagged in reports and audit.")}
        onConfirm={async (note) => { await api.post(`/contracts/${c.id}/exception-release-requests`, { ...excForm, incident_note: note }); toast.success(tr("Exception request sent")); }} />}
      <ReasonDialog open={!!revFor} onOpenChange={(o) => !o && setRevFor(null)} title={tr("Reverse release recorded in error")} description={tr("Only for items not actually handed over; requires approval and appends a correction movement.")}
        onSubmit={async (reason) => { await api.post(`/releases/${revFor}/reverse`, { reason }); toast.success(tr("Reversal requested")); }} />
    </>
  );
}

export default function ReleasePage() { return <Suspense><Release /></Suspense>; }
