"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { Suspense, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { CheckCircle2 } from "lucide-react";
import { toast } from "sonner";
import { ApiError, api, errorMessage, newKey, openFile } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Checkbox, Label } from "@/components/ui/primitives";
import { ConfirmDialog, DL, Field, Money, MoneyInput, PageHeader, ReasonDialog, RuleList, Section } from "@/components/common";
import { ContractCard, ContractLookup, MethodPicker, useMySession, type ContractSummary } from "@/components/counter";
import { ReappraisalSection, type RenewalItem } from "@/components/reappraisal";

interface RQ {
  eligibility: { eligible: boolean; failing: { rule_id: string; message: string }[]; approval_required: { rule_id: string; message: string }[]; reappraisal_required?: boolean };
  items?: RenewalItem[];
  as_of?: string; currency?: string; required?: Record<string, string>; renewal_fees?: { fee_code: string; amount: string }[]; principal_reduction?: string;
  capitalised_interest?: string; amount?: string; cash_rounding_adjustment?: string; cash_payable?: string; new_principal?: string; new_start_date?: string;
  new_maturity_date?: string; new_grace_end_date?: string; previous_maturity?: string; renewal_no?: number; explanation?: string[];
  approved_exception?: boolean; capitalisation_available?: boolean; principal_reduction_allowed?: boolean;
}

function Renew() {
  const sp = useSearchParams();
  const { can } = useSession();
  const session = useMySession();
  const [c, setC] = useState<ContractSummary | null>(null);
  const [rq, setRq] = useState<RQ | null>(null);
  const [reduction, setReduction] = useState("");
  const [capitalise, setCapitalise] = useState(false);
  const [method, setMethod] = useState("CASH");
  const [reference, setReference] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [askApproval, setAskApproval] = useState(false);
  const [result, setResult] = useState<{ renewal_id: string; ticket_number: string; new_maturity_date: string; previous_maturity: string; receipt_number: string | null; new_principal: string } | null>(null);
  const key = useRef(newKey());
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!c) { setRq(null); return; }
    const h = setTimeout(() => api.get<RQ>(`/contracts/${c.id}/renewal-quote`, { principal_reduction: reduction || "0", capitalise, method })
      .then(setRq).catch((e) => toast.error(errorMessage(e))), 250);
    return () => clearTimeout(h);
  }, [c, reduction, capitalise, method, tick]);
  const cur = c?.currency ?? "";
  const payable = method === "CASH" ? rq?.cash_payable : rq?.amount;
  const blocked = !rq?.eligibility.eligible || (rq.eligibility.approval_required.length > 0 && !rq.approved_exception);

  return (
    <>
      <PageHeader title={tr("Renewal processing")} crumbs={[{ label: "Renewals" }, { label: "Renewal processing" }]}
        description={tr("Renewal settles the charges required by the renewal rule, creates a new term version and extends maturity. Original terms are preserved.")} />
      <div className="grid gap-4 xl:grid-cols-5">
        <div className="space-y-4 xl:col-span-3">
          <Section title={tr("Find contract")}><ContractLookup onFound={(x) => { setC(x); setResult(null); key.current = newKey(); }} initialId={sp.get("contract")} />{c && <div className="mt-3"><ContractCard c={c} /></div>}</Section>
          {rq && <Section title={tr("Eligibility (BR-REN-001)")}>
            {rq.eligibility.failing.length > 0 ? <RuleList items={rq.eligibility.failing.map((f) => ({ ...f, ok: false }))} /> : <p className="text-sm text-success">{tr("All eligibility rules are met.")}</p>}
            {rq.eligibility.approval_required.length > 0 && <Alert tone="warning" className="mt-3" title={rq.approved_exception ? "Approved exception on file" : "Approval required"}>
              <RuleList items={rq.eligibility.approval_required} />
              {!rq.approved_exception && <Button size="sm" variant="outline" className="mt-2" onClick={() => setAskApproval(true)}>{tr("Request manager approval")}</Button>}</Alert>}
          </Section>}
          {c && rq?.items && rq.items.length > 0 && !result && <ReappraisalSection contractId={c.id} items={rq.items} required={!!rq.eligibility.reappraisal_required}
            canAppraise={can("item.create")} onSaved={() => setTick((t) => t + 1)} />}
          {rq?.amount && <Section title={tr("Renewal quote")}>
            <DL cols={3} items={[...Object.entries(rq.required ?? {}).map(([k, v]) => [`${k.toLowerCase()} due`, <Money key={k} value={v} currency={cur} />] as [string, React.ReactNode]),
              ...(rq.renewal_fees ?? []).map((f) => [`Renewal fee ${f.fee_code}`, <Money key={f.fee_code} value={f.amount} currency={cur} />] as [string, React.ReactNode]),
              ["Principal reduction", <Money key="r" value={rq.principal_reduction} currency={cur} />], ["Capitalised interest", <Money key="ci" value={rq.capitalised_interest} currency={cur} />],
              ["Amount required", <Money key="a" value={rq.amount} currency={cur} className="font-semibold" />], ...(method === "CASH" ? [["Cash payable", <Money key="cp" value={rq.cash_payable} currency={cur} className="font-semibold" />] as [string, React.ReactNode]] : []),
              ["New principal", <Money key="np" value={rq.new_principal} currency={cur} />], ["Previous maturity", rq.previous_maturity], ["New term", `${rq.new_start_date} → ${rq.new_maturity_date}`], ["New grace end", rq.new_grace_end_date]]} />
            <ul className="mt-3 list-disc space-y-0.5 pl-5 text-xs text-muted-foreground">{rq.explanation?.map((e, i) => <li key={i}>{e}</li>)}</ul>
          </Section>}
        </div>
        <div className="space-y-4 xl:col-span-2">
          {rq?.amount && !result && <Section title={tr("Options and payment")}>
            <div className="space-y-3">
              {rq.principal_reduction_allowed && <Field label={tr("Optional principal reduction")} hint={tr("Allowed by the renewal rule")}><MoneyInput value={reduction} onChange={setReduction} currency={cur} /></Field>}
              {rq.capitalisation_available ? <Label className="flex items-center gap-2"><Checkbox checked={capitalise} onCheckedChange={(v) => setCapitalise(!!v)} /> {tr("Capitalise unpaid interest (M5)")}</Label>
                : <p className="text-xs text-muted-foreground">{tr("Capitalisation of unpaid interest is not permitted (BR-INT-004).")}</p>}
              <MethodPicker method={method} setMethod={setMethod} reference={reference} setReference={setReference} session={session} currency={cur} />
              <Button className="w-full" disabled={!can("renewal.record") || blocked || (method === "CASH" && !session)} onClick={() => setConfirm(true)}>{tr("Review renewal")}</Button>
              {!can("renewal.record") && <p className="text-xs text-muted-foreground">{tr("Quotes only — your role cannot post renewals.")}</p>}
            </div>
          </Section>}
          {result && <Section title={tr("Renewal posted")}><div className="mb-2 flex items-center gap-2 text-success"><CheckCircle2 /> <b>{tr("Ticket")} {result.ticket_number}</b></div>
            <DL cols={1} items={[["Previous maturity", result.previous_maturity], ["New maturity", result.new_maturity_date], ["Principal", <Money key="p" value={result.new_principal} currency={cur} />], ["Receipt", result.receipt_number]]} />
            <div className="mt-3 flex gap-2"><Button variant="outline" onClick={async () => {
              const d = await api.get<{ items: { id: string }[] }>("/documents", { entity_id: result.renewal_id, page_size: 1 });
              if (d.items[0]) openFile(`/documents/${d.items[0].id}/pdf`); else toast.info(tr("The renewal agreement is being generated; try again shortly."));
            }}>{tr("Renewal agreement")}</Button><Button asChild variant="ghost"><Link href={`/contracts/${c!.id}`}>{tr("Open contract")}</Link></Button></div></Section>}
        </div>
      </div>
      {c && rq?.amount && <ConfirmDialog open={confirm} onOpenChange={setConfirm} title={tr("Confirm renewal")} amount={<Money value={payable} currency={cur} />}
        lines={[["Contract", c.contract_number], ["New maturity", rq.new_maturity_date], ["New principal", <Money key="p" value={rq.new_principal} currency={cur} />], ["Method", method]]}
        effect={tr("Posts charges to today, the renewal fee and any principal reduction, creates terms version and a renewal record, and issues the updated ticket with a renewal suffix.")}
        onConfirm={async () => {
          try {
            const r = await api.post<typeof result>(`/contracts/${c.id}/renewals`, { amount: payable, method, reference: reference || null,
              cashier_session_id: method === "CASH" ? session?.id : null, principal_reduction: reduction || "0", capitalise }, key.current);
            setResult(r); key.current = newKey(); toast.success(tr("Renewal posted"));
          } catch (e) { if (e instanceof ApiError && e.code === "APPROVAL_REQUIRED") { toast.warning(tr("Approval request created — a manager must approve first.")); return; } throw e; }
        }} />}
      <ReasonDialog open={askApproval} onOpenChange={setAskApproval} title={tr("Request renewal approval")} onSubmit={async (reason) => { await api.post(`/contracts/${c!.id}/renewal-exception-requests`, { reason }); toast.success(tr("Approval requested")); }} />
    </>
  );
}

export default function Renewals() { return <Suspense><Renew /></Suspense>; }
