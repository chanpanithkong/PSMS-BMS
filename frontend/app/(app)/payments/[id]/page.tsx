"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { use, useState } from "react";
import { Printer, Undo2 } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage, newKey, openFile } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, TBody, TD, TH, THead, TR, Table, Textarea } from "@/components/ui/primitives";
import { ConfirmDialog, DL, ErrorState, Field, Money, PageHeader, Section, StatusBadge, useApi } from "@/components/common";

interface P {
  id: string; receipt_number: string; contract_id: string; contract_number: string; ticket_number: string; customer: { id: string; full_name_en: string };
  payment_type: string; business_date: string; amount: string; currency: string; method: string; reference: string | null; cash_rounding: string; status: string;
  received_at: string; allocations: { component: string; amount: string; status: string; period_from: string | null; period_to: string | null }[];
  balances_after: Record<string, string> | null; interest_paid_to: string | null; contract_status: string; cashier: string;
  reversal: { reversed_at: string; reason: string } | null; reversal_pending: boolean;
}

export default function PaymentDetail({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { can } = useSession();
  const { data: p, error, reload } = useApi<P>(`/payments/${id}`);
  const { data: docs } = useApi<{ items: { id: string; document_number: string; is_reprint: boolean }[] }>("/documents", { entity_id: id });
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  if (error) return <ErrorState error={error} retry={reload} />;
  if (!p) return null;
  return (
    <>
      <PageHeader title={`Receipt ${p.receipt_number}`} crumbs={[{ label: "Payment history", href: "/payments" }, { label: p.receipt_number }]}
        description={`${p.payment_type} on ${p.business_date} by ${p.cashier}`}
        actions={<>
          <StatusBadge status={p.status} className="text-sm" />
          {docs?.items[0] && <Button size="sm" variant="outline" onClick={() => openFile(`/documents/${docs.items[0].id}/pdf`).catch((e) => toast.error(errorMessage(e)))}><Printer /> {tr("Receipt")}</Button>}
          {p.status === "POSTED" && can("payment.reverse.request") && !p.reversal_pending && <Button size="sm" variant="destructive" onClick={() => setOpen(true)}><Undo2 /> {tr("Request reversal")}</Button>}
        </>} />
      {p.reversal_pending && <Alert tone="warning" className="mb-4">{tr("A reversal request is awaiting approval by a manager or owner.")}</Alert>}
      {p.reversal && <Alert tone="danger" className="mb-4" title={tr("Reversed")}>{tr("On")} {p.reversal.reversed_at.slice(0, 10)}: {p.reversal.reason}{tr(". The original record is retained; allocations were cancelled and balances recalculated.")}</Alert>}
      <div className="grid gap-4 lg:grid-cols-2">
        <Section title={tr("Payment")}><DL cols={2} items={[["Contract", <Link key="c" className="text-primary hover:underline" href={`/contracts/${p.contract_id}`}>{p.contract_number}</Link>],
          ["Ticket", p.ticket_number], ["Customer", <Link key="cu" className="text-primary hover:underline" href={`/customers/${p.customer.id}`}>{p.customer.full_name_en}</Link>],
          ["Amount", <Money key="a" value={p.amount} currency={p.currency} />], ["Method", p.method], ["Reference", p.reference], ["Received", new Date(p.received_at).toLocaleString()],
          ["Interest paid to", p.interest_paid_to], ["Cash rounding", <Money key="r" value={p.cash_rounding} currency={p.currency} />], ["Contract status now", p.contract_status]]} /></Section>
        <Section title={tr("Allocation")}><Table><THead><TR><TH>{tr("Component")}</TH><TH>{tr("Period")}</TH><TH>{tr("Status")}</TH><TH className="text-right">{tr("Amount")}</TH></TR></THead>
          <TBody>{p.allocations.map((a, i) => <TR key={i}><TD>{a.component}</TD><TD className="text-xs">{a.period_from ? `${a.period_from} → ${a.period_to}` : "—"}</TD><TD><StatusBadge status={a.status} /></TD><TD className="text-right"><Money value={a.amount} currency={p.currency} /></TD></TR>)}</TBody></Table>
          {p.balances_after && <><p className="mt-4 mb-1 text-xs font-medium text-muted-foreground">{tr("Balances after posting")}</p>
            <DL cols={2} items={Object.entries(p.balances_after).map(([k, v]) => [k, <Money key={k} value={v} currency={p.currency} />])} /></>}
        </Section>
      </div>
      <ConfirmDialog open={open} onOpenChange={setOpen} title={tr("Request payment reversal")} destructive confirmLabel={tr("Send for approval")} requireReason="Reason for reversal"
        amount={<Money value={p.amount} currency={p.currency} />}
        lines={[["Receipt", p.receipt_number], ["Contract", p.contract_number], ...(p.contract_status === "REDEEMED" ? [["Incident note (items released — owner approval required)", <Field key="n" label=""><Textarea value={note} onChange={(e) => setNote(e.target.value)} /></Field>] as [string, React.ReactNode]] : [])]}
        effect={tr("A different authorised user must approve. On approval the allocations are cancelled, charges posted by this payment are reversed, interest accrues again from the previous settlement date, and cash is returned in the original session or recorded as a refund liability.")}
        onConfirm={async (reason) => { await api.post(`/payments/${id}/reversal-requests`, { reason, incident_note: note || null }, newKey()); toast.success(tr("Reversal request sent")); reload(); }} />
    </>
  );
}
