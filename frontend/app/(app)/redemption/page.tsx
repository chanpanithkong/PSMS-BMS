"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { Suspense, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { CheckCircle2 } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage, newKey } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert } from "@/components/ui/primitives";
import { ConfirmDialog, Money, PageHeader, QuoteBreakdown, Section, type Quote } from "@/components/common";
import { ContractCard, ContractLookup, MethodPicker, useMySession, type ContractSummary } from "@/components/counter";

function Redeem() {
  const sp = useSearchParams();
  const { can } = useSession();
  const session = useMySession();
  const [c, setC] = useState<ContractSummary | null>(null);
  const [q, setQ] = useState<Quote | null>(null);
  const [method, setMethod] = useState("CASH");
  const [reference, setReference] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const key = useRef(newKey());
  useEffect(() => {
    if (!c || !["ACTIVE", "FORFEITURE_REVIEW"].includes(c.status)) { setQ(null); return; }
    api.get<Quote>(`/contracts/${c.id}/quote`, { method }).then(setQ).catch((e) => toast.error(errorMessage(e)));
  }, [c, method]);
  const payable = method === "CASH" ? q?.cash_payable : q?.total;
  const redeemable = c && ["ACTIVE", "FORFEITURE_REVIEW"].includes(c.status);
  return (
    <>
      <PageHeader title={tr("Redemption payment")} crumbs={[{ label: "Redemption" }, { label: "Payment" }]}
        description={tr("The payment must equal the payoff as of today (FR-PAY-001). Items are then released by a custodian after verification — never by the cashier.")} />
      <div className="grid gap-4 xl:grid-cols-5">
        <div className="space-y-4 xl:col-span-3">
          <Section title={tr("Find contract")}><ContractLookup onFound={(x) => { setC(x); setDone(null); key.current = newKey(); }} initialId={sp.get("contract")} />{c && <div className="mt-3"><ContractCard c={c} /></div>}</Section>
          {c && !redeemable && <Alert tone="danger">{tr("Contracts in status")} {c.status} {tr("cannot be redeemed (FR-RED-001).")}</Alert>}
          {q && <Section title={tr("Payoff (redemption amount)")}><QuoteBreakdown q={q} cash={method === "CASH"} /></Section>}
        </div>
        <div className="space-y-4 xl:col-span-2">
          {q && !done && <Section title={tr("Payment")}>
            <div className="mb-3 rounded-lg bg-muted px-4 py-3"><p className="text-xs text-muted-foreground">{tr("Amount payable")}</p><p className="text-2xl font-semibold tabular"><Money value={payable} currency={c!.currency} /></p></div>
            <MethodPicker method={method} setMethod={setMethod} reference={reference} setReference={setReference} session={session} currency={c!.currency} />
            <Button className="mt-4 w-full" disabled={!can("payment.record") || (method === "CASH" && !session)} onClick={() => setConfirm(true)}>{tr("Review redemption")}</Button>
          </Section>}
          {done && <Section title={tr("Redemption paid")}><div className="flex items-center gap-2 text-success"><CheckCircle2 /> {tr("Receipt")} <b>{done}</b></div>
            <p className="mt-2 text-sm text-muted-foreground">{tr("The contract is now Redemption Paid. A custodian (not the cashier who received payment, BR-AUT-003) must verify the ticket and identity and release the items.")}</p>
            <Button asChild variant="outline" className="mt-3"><Link href={`/redemption/release?contract=${c!.id}`}>{tr("Go to item release")}</Link></Button></Section>}
        </div>
      </div>
      {c && q && <ConfirmDialog open={confirm} onOpenChange={setConfirm} title={tr("Confirm redemption payment")} amount={<Money value={payable} currency={c.currency} />}
        lines={[["Contract", c.contract_number], ["Customer", c.customer.full_name_en], ["Method", method]]}
        effect={tr("Settles all charges and principal to zero; the contract becomes Redemption Paid and a release task is created for the custodian.")}
        onConfirm={async () => {
          const r = await api.post<{ receipt_number: string }>(`/contracts/${c.id}/redeem`, { amount: payable, currency: c.currency, method, reference: reference || null,
            cashier_session_id: method === "CASH" ? session?.id : null, expected_payoff: q.total }, key.current);
          setDone(r.receipt_number); toast.success(tr("Redemption payment posted"));
        }} />}
    </>
  );
}

export default function Redemption() { return <Suspense><Redeem /></Suspense>; }
