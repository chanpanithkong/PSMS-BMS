"use client";
import { t as tr, ts } from "@/lib/i18n";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Badge, Card, Dialog, DialogContent, FilterTabs, Input, Textarea } from "@/components/ui/primitives";
import { ErrorState, Field, PageHeader, StatusBadge, useApi } from "@/components/common";

interface S { key: string; classification: "POLICY" | "TECHNICAL"; label: string; description: string; srs: string; approver: string; unconfigured_behaviour: string;
  status: string; value: unknown; version: number | null; seed_note: string | null; business_approved: boolean | null; legal_review_reference: string | null;
  pending: { version: number; value: unknown; approval_request_id: string } | null }

const fmt = (v: unknown) => v === null || v === undefined ? "—" : typeof v === "object" ? JSON.stringify(v) : String(v);

export default function Policies() {
  const { can } = useSession();
  const { data, error, reload } = useApi<S[]>("/settings");
  const [tab, setTab] = useState("POLICY");
  const [edit, setEdit] = useState<S | null>(null);
  const [value, setValue] = useState("");
  const [reason, setReason] = useState("");
  const [legal, setLegal] = useState("");
  if (error) return <ErrorState error={error} retry={reload} />;
  const open = (s: S) => { setEdit(s); setValue(s.pending ? JSON.stringify(s.pending.value) : s.value === null || s.value === undefined ? "" : JSON.stringify(s.value)); setReason(""); setLegal(s.legal_review_reference ?? ""); };
  const save = async () => {
    let parsed: unknown;
    try { parsed = JSON.parse(value); } catch { toast.error(tr("Value must be valid JSON, e.g. true, 7, [\"CASH\"], {\"USD\": \"1000.00\"}")); return; }
    try {
      const r = await api.put<{ status: string }>(`/settings/${edit!.key}`, { value: parsed, reason, legal_review_reference: legal || null });
      toast.success(r.status === "ACTIVE" ? "Setting updated" : "Change submitted for business-owner approval"); setEdit(null); reload();
    } catch (e) { toast.error(errorMessage(e)); }
  };
  const editableFor = (s: S) => s.classification === "TECHNICAL" ? can("settings.manage") : can("policy.manage");
  return (
    <>
      <PageHeader title={tr("Policies and thresholds")} crumbs={[{ label: "Settings" }, { label: "Policies & thresholds" }]}
        description={tr("Business policies are drafted by managers and activated only after a different user (business owner) approves. Unconfigured policies have no value and the dependent workflow is refused — nothing is assumed (CN-09).")} />
      <FilterTabs label={tr("Settings group")} className="mb-3" value={tab} onChange={setTab} options={[["POLICY", "Business policy"], ["TECHNICAL", "Technical"]]} />
      <div className="grid gap-3 lg:grid-cols-2">{data?.filter((s) => s.classification === tab).map((s) => (
        <Card key={s.key} className="p-4">
          <div className="flex items-start justify-between gap-2">
            <div><p className="font-medium">{ts(s.label)}</p><p className="font-mono text-[11px] text-muted-foreground">{s.key} · {s.srs}</p></div>
            <div className="flex flex-wrap justify-end gap-1"><StatusBadge status={s.status} />
              {s.classification === "POLICY" && s.status === "ACTIVE" && (s.business_approved ? <Badge tone="success">{tr("Owner approved")}</Badge> : <Badge tone="warning">{tr("Pending business-owner approval")}</Badge>)}
              {s.pending && <Link href={`/approvals/${s.pending.approval_request_id}`}><Badge tone="warning">Change v{s.pending.version} pending</Badge></Link>}</div>
          </div>
          <p className="mt-2 text-sm text-muted-foreground">{ts(s.description)}</p>
          <p className="mt-2 rounded-md bg-muted px-2 py-1.5 font-mono text-xs break-all">{fmt(s.value)}</p>
          {s.status === "UNCONFIGURED" && s.unconfigured_behaviour && <p className="mt-2 text-xs text-destructive">{tr("Until configured:")} {ts(s.unconfigured_behaviour)}</p>}
          {s.seed_note && <p className="mt-1 text-xs text-muted-foreground">Seeded: {s.seed_note}</p>}
          <div className="mt-2 flex items-center justify-between text-xs text-muted-foreground"><span>{tr("Approver:")} {ts(s.approver)}</span>
            {editableFor(s) && !s.pending && <Button size="sm" variant="outline" onClick={() => open(s)}>{s.classification === "POLICY" ? "Propose change" : "Change"}</Button>}</div>
        </Card>))}</div>
      <Dialog open={!!edit} onOpenChange={(o) => !o && setEdit(null)}><DialogContent wide title={ts(edit?.label)} description={edit?.classification === "POLICY" ? "Your proposal is sent to the business owner for approval; it takes effect only once approved." : "Technical settings take effect immediately and are audited."}>
        <Field label={tr("Value (JSON)")} hint="Examples: true · 7 · [&quot;CASH&quot;,&quot;BANK_TRANSFER&quot;] · {&quot;USD&quot;:&quot;1000.00&quot;} — money as decimal strings"><Textarea className="font-mono" rows={4} value={value} onChange={(e) => setValue(e.target.value)} /></Field>
        {edit?.classification === "POLICY" && <Field label={tr("Legal review reference (optional)")}><Input value={legal} onChange={(e) => setLegal(e.target.value)} /></Field>}
        <Field label={tr("Reason")} required><Textarea rows={2} value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
        <div className="flex justify-end"><Button disabled={reason.length < 3 || !value} onClick={save}>{edit?.classification === "POLICY" ? "Submit for approval" : "Save"}</Button></div>
      </DialogContent></Dialog>
    </>
  );
}
