"use client";
import { t as tr, ts } from "@/lib/i18n";
import Link from "next/link";
import { use, useState } from "react";
import { Check, X } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { label } from "@/lib/utils";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Textarea } from "@/components/ui/primitives";
import { DL, ErrorState, Field, Money, PageHeader, Section, StatusBadge, useApi } from "@/components/common";

interface Approval { id: string; request_number: string; request_type: string; entity_type: string; entity_id: string; action: string; amount: string | null; currency: string | null; reason: string;
  payload: Record<string, unknown>; status: string; requested_by_name: string; requested_at: string; decided_by_name: string | null; decided_at: string | null; decision_note: string | null;
  execution_result: Record<string, unknown> | null; required_permission: string; can_decide: boolean; is_mine: boolean;
  required_approvals: number; approvals: { sequence: number; user_id: string; name: string | null; note: string | null; decided_at: string }[] }

const LINK: Record<string, (id: string, p: Record<string, unknown>) => string> = {
  contract: (id) => `/contracts/${id}`, payment: (id) => `/payments/${id}`, item: (id) => `/items/${id}`, loan_product: (id) => `/settings/products/${id}`,
  setting: () => "/settings/policies", cashier_session: (id) => `/cashier/sessions/${id}`, cash_transfer: () => "/cashier/transfers", refund: () => "/payments/refunds",
  forfeiture_review: (_id, p) => `/contracts/${p.contract_id}`, item_release: (_id, p) => `/contracts/${p.contract_id}`,
};

function Payload({ p }: { p: Record<string, unknown> }) {
  const { before, after, preview, reasons, eligibility, ...rest } = p as Record<string, unknown>;
  return (
    <div className="space-y-3 text-sm">
      {(before !== undefined || after !== undefined) && <div className="grid gap-3 sm:grid-cols-2">
        <div><p className="mb-1 text-xs text-muted-foreground">{tr("Current")}</p><pre className="overflow-auto rounded-md bg-muted p-2 text-xs">{JSON.stringify(before ?? null, null, 2)}</pre></div>
        <div><p className="mb-1 text-xs text-muted-foreground">{tr("Proposed")}</p><pre className="overflow-auto rounded-md bg-primary/5 p-2 text-xs">{JSON.stringify(after, null, 2)}</pre></div></div>}
      {Array.isArray(reasons) && <ul className="list-disc pl-5">{(reasons as { message: string }[]).map((r, i) => <li key={i}>{r.message}</li>)}</ul>}
      {!!eligibility && <pre className="max-h-48 overflow-auto rounded-md bg-muted p-2 text-xs">{JSON.stringify(eligibility, null, 2)}</pre>}
      {!!preview && <pre className="max-h-48 overflow-auto rounded-md bg-muted p-2 text-xs">{JSON.stringify(preview, null, 2)}</pre>}
      {Object.keys(rest).length > 0 && <pre className="max-h-64 overflow-auto rounded-md bg-muted p-2 text-xs">{JSON.stringify(rest, null, 2)}</pre>}
    </div>
  );
}

export default function ApprovalDetail({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { me } = useSession();
  const { data: a, error, reload } = useApi<Approval>(`/approval-requests/${id}`);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  if (error) return <ErrorState error={error} retry={reload} />;
  if (!a) return null;
  const decide = async (decision: "APPROVE" | "REJECT") => {
    setBusy(true);
    try { const r = await api.post<Approval>(`/approval-requests/${id}/decision`, { decision, note: note || null }); toast.success(r.status === "PENDING" ? tr("Approval {a} of {b} recorded", { a: r.approvals.length, b: r.required_approvals }) : tr("Request {s}", { s: tr(label(r.status)) })); reload(); }
    catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); }
  };
  const approvedByMe = a.approvals.some((x) => x.user_id === me?.id);
  const target = LINK[a.entity_type]?.(a.entity_id, a.payload);
  return (
    <>
      <PageHeader title={a.request_number} crumbs={[{ label: "Approvals", href: "/approvals" }, { label: a.request_number }]} description={ts(a.action)}
        actions={<><StatusBadge status={a.status} className="text-sm" />{target && <Button asChild variant="outline" size="sm"><Link href={target}>{tr("Open record")}</Link></Button>}
          {a.is_mine && a.status === "PENDING" && <Button size="sm" variant="ghost" onClick={async () => { try { await api.post(`/approval-requests/${id}/cancel`, { reason: "Withdrawn by requester" }); reload(); } catch (e) { toast.error(errorMessage(e)); } }}>{tr("Withdraw")}</Button>}</>} />
      <div className="grid gap-4 xl:grid-cols-3">
        <Section title={tr("Request")} className="xl:col-span-2">
          <DL cols={3} items={[["Type", a.request_type.replace(/_/g, " ").toLowerCase()], ["Amount", a.amount ? <Money key="a" value={a.amount} currency={a.currency} /> : "—"], ["Required permission", a.required_permission],
            ["Requested by", a.requested_by_name], ["Requested at", new Date(a.requested_at).toLocaleString()], ["Entity", a.entity_type]]} />
          <p className="mt-4 text-sm"><span className="text-muted-foreground">{tr("Reason:")} </span>{a.reason}</p>
          <div className="mt-4"><Payload p={a.payload} /></div>
        </Section>
        <Section title={tr("Decision")}>
          {(a.required_approvals > 1 || a.approvals.length > 1) && <div className="mb-4 space-y-2 text-sm">
            <p className="font-medium">{tr("Approvals")} {a.approvals.length} of {a.required_approvals} <span className="font-normal text-muted-foreground">{tr("· each by a different eligible user (FR-CFG-005)")}</span></p>
            {a.approvals.map((x) => <div key={x.sequence} className="rounded-md border p-2"><div className="flex justify-between gap-2"><b>{x.name}</b><span className="text-xs text-muted-foreground">{new Date(x.decided_at).toLocaleString()}</span></div>
              {x.note && <p className="text-xs text-muted-foreground">{x.note}</p>}</div>)}
          </div>}
          {a.status === "PENDING" ? a.can_decide ? <div className="space-y-3">
            <Field label={tr("Note")} hint={tr("Required when rejecting")}><Textarea value={note} onChange={(e) => setNote(e.target.value)} /></Field>
            <div className="flex gap-2"><Button variant="success" disabled={busy} onClick={() => decide("APPROVE")}><Check /> {tr("Approve")}</Button>
              <Button variant="destructive" disabled={busy || note.trim().length < 3} onClick={() => decide("REJECT")}><X /> {tr("Reject")}</Button></div>
          </div> : <Alert tone="info">{approvedByMe ? "You have approved this request. It needs another approver; no one can approve twice." : a.is_mine ? "You raised this request and cannot decide it (BR-AUT-002)." : `Deciding requires ${a.required_permission}, an adequate amount band, and not being the creator of the transaction.`}</Alert>
            : <DL cols={1} items={[["Decided by", a.decided_by_name], ["Decided at", a.decided_at && new Date(a.decided_at).toLocaleString()], ["Note", a.decision_note],
              ["Result", a.execution_result ? <pre key="r" className="text-xs whitespace-pre-wrap">{JSON.stringify(a.execution_result, null, 2)}</pre> : "—"]]} />}
        </Section>
      </div>
    </>
  );
}
