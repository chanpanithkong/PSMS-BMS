"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { useState } from "react";
import { CheckCheck, XCircle } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, TBody, TD, TH, THead, TR, Table } from "@/components/ui/primitives";
import { DL, Money, MoneyInput, ReasonDialog, Section, StatusBadge } from "@/components/common";

export interface SessionDetail {
  id: string; session_number: string; currency: string; business_date: string; opening_amount: string; opening_source: string; status: string; opened_at: string; closed_at: string | null;
  opening_expected_amount: string | null; opening_confirmed_at: string | null; opening_approval_request_id: string | null; opening_note: string | null;
  opening_confirmed_by: { id: string; name: string } | null;
  cashier: { id: string; name: string }; drawer: { code: string; name: string }; is_mine: boolean; blind_count: boolean;
  summary: { opening: string; cash_in: string; cash_out: string; expected?: string; by_purpose: { direction: string; purpose: string; amount: string; count: number }[] };
  movements: { id: number; direction: string; purpose: string; amount: string; source_type: string; reference: string | null; occurred_at: string }[];
  reconciliations: { id: string; sequence: number; expected_amount?: string; counted_amount: string; difference: string; tolerance: string | null; status: string; explanation: string | null; approval_request_id: string | null }[];
}
/** FR-CSH-001: a session that has not opened yet — second-user confirmation, manager approval, or cancellation. */
export function PendingOpening({ s, reload }: { s: SessionDetail; reload: () => void }) {
  const { me, can } = useSession();
  const [counted, setCounted] = useState("");
  const [cancel, setCancel] = useState(false);
  if (s.status !== "PENDING_OPENING") return null;
  const mine = s.cashier.id === me?.id;
  const awaitingApproval = !!s.opening_approval_request_id;
  return (
    <Alert tone="warning" className="mb-4" title={awaitingApproval ? "Opening float awaiting manager approval" : "Opening float awaiting second-user confirmation"}>
      <p>{awaitingApproval
        ? <>{tr("The float of")} <Money value={s.opening_amount} currency={s.currency} /> {s.opening_expected_amount ? <>{tr("differs from the reference amount")} <Money value={s.opening_expected_amount} currency={s.currency} /></> : "has no vault or previous-closing reference"}{tr(". No transactions can be posted until a manager approves it.")} <Link className="text-primary underline" href={`/approvals/${s.opening_approval_request_id}`}>{tr("Approval request")}</Link></>
        : <>{tr("A different user must count the drawer and confirm the float before the session opens.")}</>}</p>
      {s.opening_note && <p className="mt-1 text-xs">{tr("Note:")} {s.opening_note}</p>}
      <div className="mt-3 flex flex-wrap items-end gap-2">
        {!awaitingApproval && !mine && can("cash.transfer.confirm") && <>
          <div className="w-48"><MoneyInput value={counted} onChange={setCounted} currency={s.currency} aria-label={tr("Your count")} /></div>
          <Button disabled={!counted} onClick={async () => {
            try { const r = await api.post<SessionDetail>(`/cashier-sessions/${s.id}/confirm-opening`, { counted_amount: counted });
              toast[r.status === "OPEN" ? "success" : "warning"](r.status === "OPEN" ? "Opening float confirmed" : "Difference sent for manager approval"); reload(); }
            catch (e) { toast.error(errorMessage(e)); } }}><CheckCheck /> {tr("Confirm my count")}</Button></>}
        {mine && <Button variant="outline" onClick={() => setCancel(true)}><XCircle /> {tr("Cancel opening")}</Button>}
      </div>
      <ReasonDialog open={cancel} onOpenChange={setCancel} title={tr("Cancel this opening")} description={tr("The session has no transactions; it is marked cancelled and you can open again with the agreed amount.")}
        onSubmit={async (reason) => { await api.post(`/cashier-sessions/${s.id}/cancel-opening`, { reason }); toast.success(tr("Opening cancelled")); reload(); }} />
    </Alert>
  );
}

export function SessionView({ s }: { s: SessionDetail }) {
  return (
    <div className="grid gap-4 xl:grid-cols-3">
      <Section title={tr("Session {n}", { n: s.session_number })} actions={<StatusBadge status={s.status} />}>
        <DL cols={2} items={[["Drawer", `${s.drawer.code} · ${s.drawer.name}`], ["Cashier", s.cashier.name], ["Business date", s.business_date], ["Opened", new Date(s.opened_at).toLocaleTimeString()],
          ["Opening float", <Money key="o" value={s.summary.opening} currency={s.currency} />], ["Opening source", s.opening_source],
          ...(s.opening_expected_amount ? [["Reference amount", <Money key="r" value={s.opening_expected_amount} currency={s.currency} />] as [string, React.ReactNode]] : []),
          ...(s.opening_confirmed_by ? [["Float confirmed by", s.opening_confirmed_by.name] as [string, React.ReactNode]] : []),
          ["Cash in", <Money key="i" value={s.summary.cash_in} currency={s.currency} />], ["Cash out", <Money key="u" value={s.summary.cash_out} currency={s.currency} />],
          ["Expected balance", s.blind_count ? <span key="b" className="text-muted-foreground">{tr("Hidden (blind count)")}</span> : <Money key="e" value={s.summary.expected} currency={s.currency} className="font-semibold" />]]} />
      </Section>
      <Section title={tr("By purpose")} className="xl:col-span-2"><Table><THead><TR><TH>{tr("Direction")}</TH><TH>{tr("Purpose")}</TH><TH>{tr("Count")}</TH><TH className="text-right">{tr("Amount")}</TH></TR></THead>
        <TBody>{s.summary.by_purpose.map((p) => <TR key={p.direction + p.purpose}><TD>{p.direction}</TD><TD>{p.purpose.replace(/_/g, " ").toLowerCase()}</TD><TD>{p.count}</TD><TD className="text-right"><Money value={p.amount} currency={s.currency} /></TD></TR>)}</TBody></Table></Section>
      <Section title={tr("Cash movements (append-only)")} className="xl:col-span-2"><Table><THead><TR><TH>{tr("Time")}</TH><TH>{tr("Direction")}</TH><TH>{tr("Purpose")}</TH><TH>{tr("Reference")}</TH><TH className="text-right">{tr("Amount")}</TH></TR></THead>
        <TBody>{s.movements.map((m) => <TR key={m.id}><TD>{new Date(m.occurred_at).toLocaleTimeString()}</TD><TD>{m.direction}</TD><TD>{m.purpose.replace(/_/g, " ").toLowerCase()}</TD><TD>{m.reference}</TD>
          <TD className={`text-right ${m.direction === "OUT" ? "text-destructive" : ""}`}>{m.direction === "OUT" ? "−" : "+"}<Money value={m.amount} currency={s.currency} /></TD></TR>)}</TBody></Table></Section>
      <Section title={tr("Reconciliations")}>{s.reconciliations.length === 0 ? <p className="text-sm text-muted-foreground">{tr("Not yet closed.")}</p> : s.reconciliations.map((r) => (
        <div key={r.id} className="mb-3 rounded-md border p-3 text-sm"><div className="flex justify-between"><b>#{r.sequence}</b><StatusBadge status={r.status} /></div>
          <DL cols={2} items={[["Expected", r.expected_amount ? <Money key="e" value={r.expected_amount} currency={s.currency} /> : "—"], ["Counted", <Money key="c" value={r.counted_amount} currency={s.currency} />],
            ["Difference", <Money key="d" value={r.difference} currency={s.currency} className={r.difference.startsWith("-") ? "text-destructive" : ""} />], ["Tolerance", r.tolerance]]} />
          {r.explanation && <p className="mt-1 text-xs text-muted-foreground">{r.explanation}</p>}
          {r.approval_request_id && <Link className="text-xs text-primary underline" href={`/approvals/${r.approval_request_id}`}>{tr("Approval request")}</Link>}</div>))}</Section>
    </div>
  );
}

