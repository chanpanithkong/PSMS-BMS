"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { Suspense, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { CheckCircle2, Printer } from "lucide-react";
import { toast } from "sonner";
import { ApiError, api, errorMessage, newKey, openFile } from "@/lib/api";
import { useSession } from "@/lib/session";
import { isDecimal, minorUnits } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Alert, Input } from "@/components/ui/primitives";
import { ConfirmDialog, DL, Field, Money, MoneyInput, PageHeader, QuoteBreakdown, Section, type Quote } from "@/components/common";
import { ContractCard, ContractLookup, MethodPicker, useMySession, type ContractSummary } from "@/components/counter";

interface PaymentResult { payment_id: string; receipt_number: string; amount: string; currency: string; allocations: { component: string; amount: string }[]; balances_after: Record<string, string>; interest_paid_to: string; contract_status: string }

function Take() {
  const sp = useSearchParams();
  const { can } = useSession();
  const session = useMySession();
  const [c, setC] = useState<ContractSummary | null>(null);
  const [quote, setQuote] = useState<Quote | null>(null);
  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState("CASH");
  const [reference, setReference] = useState("");
  const [dupReason, setDupReason] = useState<string | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [result, setResult] = useState<PaymentResult | null>(null);
  const key = useRef(newKey());

  useEffect(() => {
    if (!c) { setQuote(null); return; }
    api.get<Quote>(`/contracts/${c.id}/quote`, { method }).then(setQuote).catch((e) => toast.error(errorMessage(e)));
  }, [c, method]);
  const select = (x: ContractSummary | null) => { setC(x); setResult(null); setAmount(""); key.current = newKey(); };
  const cur = c?.currency ?? "USD";
  const valid = isDecimal(amount, minorUnits(cur)) && amount !== "0";
  const canPost = can("payment.record") && c && ["ACTIVE", "FORFEITURE_REVIEW"].includes(c.status) && valid && (method !== "CASH" || session);

  const post = async () => {
    try {
      const r = await api.post<PaymentResult>(`/contracts/${c!.id}/payments`, { amount, currency: cur, method, reference: reference || null,
        cashier_session_id: method === "CASH" ? session?.id : null, duplicate_confirmation_reason: dupReason || null }, key.current);
      setResult(r); toast.success(tr("Payment posted · receipt {n}", { n: r.receipt_number })); key.current = newKey(); setDupReason(null);
    } catch (e) {
      if (e instanceof ApiError && e.code === "POSSIBLE_DUPLICATE") { setDupReason(""); toast.warning(e.problem.detail); return; }
      throw e;
    }
  };

  return (
    <>
      <PageHeader title={tr("Take repayment")} crumbs={[{ label: "Repayments", href: "/payments" }, { label: "Take repayment" }]}
        description={tr("Partial or full repayment. Interest and charges are settled to today; the remainder reduces principal. The backend calculates every amount.")} />
      <div className="grid gap-4 xl:grid-cols-5">
        <div className="space-y-4 xl:col-span-3">
          <Section title={tr("1. Find contract")}><ContractLookup onFound={select} initialId={sp.get("contract")} />{c && <div className="mt-3"><ContractCard c={c} /></div>}</Section>
          {quote && <Section title={tr("2. Amounts due today")}><QuoteBreakdown q={quote} cash={method === "CASH"} /></Section>}
        </div>
        <div className="space-y-4 xl:col-span-2">
          {c && !result && <Section title={tr("3. Payment")}>
            {!["ACTIVE", "FORFEITURE_REVIEW"].includes(c.status) && <Alert tone="danger" className="mb-3">{tr("Payments cannot be posted to a contract in status")} {c.status}.</Alert>}
            {c.status === "FORFEITURE_REVIEW" && <Alert tone="warning" className="mb-3">{tr("A payment now cancels the open forfeiture review (BR-FOR-003).")}</Alert>}
            <div className="space-y-3">
              <Field label={tr("Amount received")} required hint={quote ? `Payoff ${quote.total} ${cur}. Use Redemption for full payoff and item release.` : undefined}>
                <MoneyInput value={amount} onChange={setAmount} currency={cur} autoFocus /></Field>
              <MethodPicker method={method} setMethod={setMethod} reference={reference} setReference={setReference} session={session} currency={cur} />
              {dupReason !== null && <Field label={tr("Possible duplicate — confirm with reason")} required><Input value={dupReason} onChange={(e) => setDupReason(e.target.value)} /></Field>}
              {!can("payment.record") && <Alert tone="info">{tr("Your role can view quotes but not post payments.")}</Alert>}
              <Button className="w-full" disabled={!canPost || (dupReason !== null && dupReason.trim().length < 3)} onClick={() => setConfirm(true)}>{tr("Review payment")}</Button>
            </div>
          </Section>}
          {result && <Section title={tr("Payment posted")}>
            <div className="mb-3 flex items-center gap-2 text-success"><CheckCircle2 /> <b>{tr("Receipt")} {result.receipt_number}</b></div>
            <DL cols={2} items={[["Amount", <Money key="a" value={result.amount} currency={result.currency} />], ["Interest paid to", result.interest_paid_to],
              ...result.allocations.map((a) => [`Allocated · ${a.component.toLowerCase()}`, <Money key={a.component} value={a.amount} currency={result.currency} />] as [string, React.ReactNode]),
              ["Principal remaining", <Money key="p" value={result.balances_after?.PRINCIPAL} currency={result.currency} />], ["Contract status", result.contract_status]]} />
            <div className="mt-4 flex flex-wrap gap-2">
              <Button variant="outline" onClick={async () => {
                const d = await api.get<{ items: { id: string }[] }>("/documents", { entity_id: result.payment_id, page_size: 1 });
                if (d.items[0]) openFile(`/documents/${d.items[0].id}/pdf`); else toast.info(tr("The receipt is being generated; try again in a few seconds."));
              }}><Printer /> {tr("Print receipt")}</Button>
              <Button asChild variant="ghost"><Link href={`/payments/${result.payment_id}`}>{tr("Payment detail")}</Link></Button>
              <Button variant="ghost" onClick={() => select(null)}>{tr("Next customer")}</Button>
            </div>
          </Section>}
        </div>
      </div>
      {c && <ConfirmDialog open={confirm} onOpenChange={setConfirm} title={tr("Confirm repayment")} amount={<Money value={amount} currency={cur} />}
        lines={[["Contract", c.contract_number], ["Customer", c.customer.full_name_en], ["Method", `${method}${reference ? " · " + reference : ""}`],
          ["Payoff before payment", <Money key="p" value={quote?.total} currency={cur} />],
          ["Allocation order", "Per contract terms; computed and shown on the receipt"]]}
        effect={tr("Interest and overdue charges to today are posted, then the payment is allocated in the contract's order. The remainder reduces principal. A receipt is issued.")}
        onConfirm={post} />}
    </>
  );
}

export default function TakePayment() { return <Suspense><Take /></Suspense>; }
