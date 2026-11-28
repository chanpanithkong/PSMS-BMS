"use client";
import Link from "next/link";
import { use, useState } from "react";
import { Banknote, FileText, HandCoins, PackageOpen, Printer, RefreshCw, XCircle } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage, newKey, openFile } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Badge, Input, NativeSelect, TBody, TD, TH, THead, TR, Table, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/primitives";
import { ConfirmDialog, DL, ErrorState, Field, Money, PageHeader, QuoteBreakdown, ReasonDialog, RuleList, Section, StatusBadge, useApi, type Quote } from "@/components/common";
import { MethodPicker, useMySession } from "@/components/counter";
import { ContractAmendments } from "@/components/contract-amendments";

interface Detail {
  id: string; draft_number: string; contract_number: string | null; ticket_number: string | null; status: string; condition: string | null; currency: string; principal: string;
  customer: { id: string; full_name_en: string; customer_number: string }; product: { code: string; version: number; name: string; is_illustrative: boolean };
  maturity_date: string | null; grace_end_date: string | null; renewal_count: number; ltv: string | null; approval_request_id: string | null;
  approval_reasons: { rule_id: string; message: string }[]; quote: Quote | null; created_by: string; approved_by: string | null; activated_by: string | null;
  items: { id: string; item_number: string; description: string; status: string; assessed_value_at_pledge: string; currency: string; location: { code: string } | null }[];
  terms: { id: string; version_no: number; reason: string; effective_from: string; principal_at_start: string; start_date: string; maturity_date: string; grace_end_date: string; interest_method: string; rate: string; rate_unit: string; product_code: string; product_version: number; is_current: boolean; params: Record<string, unknown> }[];
  disbursement: { method: string | null; reference: string | null; net_disbursed: string | null };
  preview?: { net_disbursement: string; maturity_date: string; payoff_at_maturity: string; blocking: { rule_id: string; message: string }[];
    activation_requirements?: { rule_id: string; message: string }[]; error?: string };
}
interface Ledger { charges: { id: string; component: string; amount: string; business_date: string; period_from: string | null; period_to: string | null; fee_code: string | null; source_type: string; status: string; terms_version: number }[];
  payments: { id: string; receipt_number: string; payment_type: string; amount: string; method: string; business_date: string; status: string; allocations: { component: string; amount: string; status: string }[] }[]; balances: Record<string, string> }
interface Doc { id: string; document_number: string; doc_type: string; generated_at: string; is_reprint: boolean; generated_by: string }
interface Ev { at: string; action: string; user: string | null; details: Record<string, unknown> | null; reason: string | null; amount: string | null }

export default function ContractDetail({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { can } = useSession();
  const { data: c, error, reload } = useApi<Detail>(`/contracts/${id}`);
  const { data: ledger, reload: reloadLedger } = useApi<Ledger>(c?.contract_number ? `/contracts/${id}/ledger` : null);
  const { data: docs, reload: reloadDocs } = useApi<{ items: Doc[] }>(`/documents`, { contract_id: id, page_size: 100 });
  const { data: timeline } = useApi<Ev[]>(`/contracts/${id}/timeline`);
  const session = useMySession();
  const [method, setMethod] = useState("CASH");
  const [reference, setReference] = useState("");
  const [disburse, setDisburse] = useState(false);
  const [cancelOpen, setCancelOpen] = useState(false);
  const [waiverOpen, setWaiverOpen] = useState(false);
  const [waiver, setWaiver] = useState({ fee_code: "", amount: "" });
  const [asOf, setAsOf] = useState("");
  const [quote, setQuote] = useState<Quote | null>(null);
  if (error) return <ErrorState error={error} retry={reload} />;
  if (!c) return null;
  const all = () => { reload(); reloadLedger(); reloadDocs(); };
  const fees = (c.terms.find((t) => t.is_current)?.params.fees as { fee_code: string; waivable: boolean }[] | undefined)?.filter((f) => f.waivable) ?? [];
  const activeLike = ["ACTIVE", "FORFEITURE_REVIEW"].includes(c.status);

  return (
    <>
      <PageHeader title={c.contract_number ?? c.draft_number} crumbs={[{ label: "Contracts", href: "/contracts" }, { label: c.contract_number ?? c.draft_number }]}
        description={`${c.customer.full_name_en} · ${c.product.name} (${c.product.code} v${c.product.version})${c.ticket_number ? " · ticket " + c.ticket_number : ""}`}
        actions={<>
          <StatusBadge status={c.status} className="text-sm" /><StatusBadge status={c.condition} className="text-sm" />
          {c.status === "DRAFT" && can("contract.create") && <Button size="sm" onClick={async () => { try { await api.post(`/contracts/${id}/submit`, {}); toast.success("Submitted"); reload(); } catch (e) { toast.error(errorMessage(e)); } }}>Submit</Button>}
          {c.status === "APPROVED" && can("loan.disburse") && <Button size="sm" onClick={() => setDisburse(true)}><Banknote /> Disburse</Button>}
          {activeLike && can("payment.record") && <Button asChild size="sm"><Link href={`/payments/take?contract=${id}`}><HandCoins /> Take payment</Link></Button>}
          {activeLike && <Button asChild size="sm" variant="outline"><Link href={`/renewals?contract=${id}`}><RefreshCw /> Renew</Link></Button>}
          {activeLike && can("payment.record") && <Button asChild size="sm" variant="outline"><Link href={`/redemption?contract=${id}`}><PackageOpen /> Redeem</Link></Button>}
          {c.status === "REDEMPTION_PAID" && can("item.release") && <Button asChild size="sm"><Link href={`/redemption/release?contract=${id}`}>Release items</Link></Button>}
          {c.contract_number && <Button size="sm" variant="outline" onClick={async () => { try { const d = await api.post<Doc>(`/contracts/${id}/statement`); await openFile(`/documents/${d.id}/pdf`); reloadDocs(); } catch (e) { toast.error(errorMessage(e)); } }}><FileText /> Statement</Button>}
          {["DRAFT", "PENDING_APPROVAL", "APPROVED"].includes(c.status) && can("contract.cancel") && <Button size="sm" variant="ghost" onClick={() => setCancelOpen(true)}><XCircle /> Cancel</Button>}
        </>} />
      {c.product.is_illustrative && <Alert tone="warning" className="mb-4">Illustrative product — terms are not approved for operational use.</Alert>}
      {c.status === "PENDING_APPROVAL" && <Alert tone="warning" className="mb-4" title="Awaiting loan approval">
        <RuleList items={c.approval_reasons} />{c.approval_request_id && <Link className="mt-2 inline-block text-primary underline" href={`/approvals/${c.approval_request_id}`}>Open approval request</Link>}</Alert>}
      {c.preview?.activation_requirements?.length ? <Alert tone="warning" className="mb-4" title="Required before disbursement"><RuleList items={c.preview.activation_requirements.map((b) => ({ ...b, ok: false }))} /></Alert> : null}
      {c.preview?.blocking?.length ? <Alert tone="danger" className="mb-4" title="Blocking rules"><RuleList items={c.preview.blocking.map((b) => ({ ...b, ok: false }))} /></Alert> : null}
      <div className="grid gap-4 xl:grid-cols-3">
        <Section title="Summary" className="xl:col-span-2">
          <DL cols={3} items={[["Customer", <Link key="c" className="text-primary hover:underline" href={`/customers/${c.customer.id}`}>{c.customer.full_name_en}</Link>],
            ["Principal (original)", <Money key="p" value={c.principal} currency={c.currency} />], ["LTV", c.ltv ? `${(Number(c.ltv) * 100).toFixed(2)}%` : "—"],
            ["Maturity", c.maturity_date], ["Grace ends", c.grace_end_date], ["Renewals", c.renewal_count],
            ["Created by", c.created_by], ["Approved by", c.approved_by ?? (c.status === "APPROVED" ? "Within limits" : "—")], ["Disbursed by", c.activated_by],
            ["Disbursement", c.disbursement.method ? `${c.disbursement.method}${c.disbursement.reference ? " · " + c.disbursement.reference : ""}` : "—"],
            ["Net disbursed", <Money key="n" value={c.disbursement.net_disbursed ?? c.preview?.net_disbursement} currency={c.currency} />]]} />
        </Section>
        <Section title="Payoff quote" actions={c.quote && <div className="flex gap-1.5"><Input type="date" className="h-8 w-36" value={asOf} onChange={(e) => setAsOf(e.target.value)} aria-label="Quote as of" />
          <Button size="sm" variant="outline" disabled={!asOf} onClick={async () => { try { setQuote(await api.get<Quote>(`/contracts/${id}/quote`, { as_of: asOf })); } catch (e) { toast.error(errorMessage(e)); } }}>Quote</Button></div>}>
          {(quote ?? c.quote) ? <QuoteBreakdown q={(quote ?? c.quote)!} /> : <p className="text-sm text-muted-foreground">{c.preview && !c.preview.error ? <>Projected payoff at maturity {c.preview.maturity_date}: <Money value={c.preview.payoff_at_maturity} currency={c.currency} /></> : "No quote for this status."}</p>}
          {activeLike && fees.length > 0 && can("fee.waive.request") && <Button size="sm" variant="link" className="mt-2 px-0" onClick={() => { setWaiver({ fee_code: fees[0].fee_code, amount: "" }); setWaiverOpen(true); }}>Request fee waiver</Button>}
        </Section>
      </div>
      <Tabs defaultValue="items" className="mt-5">
        <TabsList><TabsTrigger value="items">Items</TabsTrigger><TabsTrigger value="terms">Terms versions ({c.terms.length})</TabsTrigger>
          <TabsTrigger value="amendments">Amendments</TabsTrigger><TabsTrigger value="ledger">Ledger</TabsTrigger><TabsTrigger value="documents">Documents ({docs?.items.length ?? 0})</TabsTrigger><TabsTrigger value="timeline">Timeline</TabsTrigger></TabsList>
        <TabsContent value="items"><Section title="Pledged items"><Table><THead><TR><TH>Item</TH><TH>Description</TH><TH>Status</TH><TH>Location</TH><TH className="text-right">Value at pledge</TH></TR></THead>
          <TBody>{c.items.map((i) => <TR key={i.id}><TD><Link className="text-primary hover:underline" href={`/items/${i.id}`}>{i.item_number}</Link></TD><TD>{i.description}</TD><TD><StatusBadge status={i.status} /></TD><TD>{i.location?.code ?? "—"}</TD><TD className="text-right"><Money value={i.assessed_value_at_pledge} currency={i.currency} /></TD></TR>)}</TBody></Table></Section></TabsContent>
        <TabsContent value="terms"><Section title="Term versions" description="Insert-only; previous versions are read-only (BR-CTR-003).">
          <Table><THead><TR><TH>Version</TH><TH>Reason</TH><TH>Start</TH><TH>Maturity</TH><TH>Grace end</TH><TH>Method / rate</TH><TH>Product</TH><TH className="text-right">Principal at start</TH></TR></THead>
            <TBody>{c.terms.map((t) => <TR key={t.id}><TD>v{t.version_no} {t.is_current && <Badge tone="primary">Current</Badge>}</TD><TD>{t.reason}</TD><TD>{t.start_date}</TD><TD>{t.maturity_date}</TD><TD>{t.grace_end_date}</TD>
              <TD>{t.interest_method} · {t.rate} {t.rate_unit}</TD><TD>{t.product_code} v{t.product_version}</TD><TD className="text-right"><Money value={t.principal_at_start} currency={c.currency} /></TD></TR>)}</TBody></Table>
        </Section></TabsContent>
        <TabsContent value="amendments">{(() => { const cur = c.terms.find((t) => t.is_current) ?? c.terms[c.terms.length - 1];
          return <ContractAmendments contractId={id} status={c.status} currentRate={`${cur.rate} ${cur.rate_unit}`} currentGrace={Number(cur.params.grace_days ?? 0)}
            interestMethod={cur.interest_method} items={c.items} onChanged={all} />; })()}</TabsContent>
        <TabsContent value="ledger"><div className="grid gap-4 xl:grid-cols-3">
          <Section title="Charges (debit ledger)" className="xl:col-span-2"><Table><THead><TR><TH>Date</TH><TH>Component</TH><TH>Period</TH><TH>Source</TH><TH>Status</TH><TH className="text-right">Amount</TH></TR></THead>
            <TBody>{ledger?.charges.map((x) => <TR key={x.id} className={x.status === "REVERSED" ? "text-muted-foreground line-through" : ""}><TD>{x.business_date}</TD><TD>{x.component}{x.fee_code ? ` · ${x.fee_code}` : ""}</TD>
              <TD className="text-xs">{x.period_from ? `${x.period_from} → ${x.period_to}` : "—"}</TD><TD>{x.source_type}</TD><TD><StatusBadge status={x.status} /></TD><TD className="text-right"><Money value={x.amount} currency={c.currency} /></TD></TR>)}</TBody></Table></Section>
          <Section title="Balances (ledger-derived)"><Table><TBody>{ledger && Object.entries(ledger.balances).map(([k, v]) => <TR key={k}><TD>{k}</TD><TD className="text-right"><Money value={v} currency={c.currency} /></TD></TR>)}</TBody></Table></Section>
          <Section title="Payments and allocations" className="xl:col-span-3"><Table><THead><TR><TH>Receipt</TH><TH>Date</TH><TH>Type</TH><TH>Method</TH><TH>Allocation</TH><TH>Status</TH><TH className="text-right">Amount</TH></TR></THead>
            <TBody>{ledger?.payments.map((p) => <TR key={p.id}><TD><Link className="text-primary hover:underline" href={`/payments/${p.id}`}>{p.receipt_number}</Link></TD><TD>{p.business_date}</TD><TD>{p.payment_type}</TD><TD>{p.method}</TD>
              <TD className="text-xs">{p.allocations.map((a) => `${a.component} ${a.amount}`).join(" · ")}</TD><TD><StatusBadge status={p.status} /></TD><TD className="text-right"><Money value={p.amount} currency={c.currency} /></TD></TR>)}</TBody></Table></Section>
        </div></TabsContent>
        <TabsContent value="documents"><Section title="Issued documents" description="Original PDFs are immutable; reprints are marked COPY and audited."
          actions={c.contract_number && !docs?.items.some((d) => d.doc_type === "CONTRACT") && <Button size="sm" variant="outline" onClick={async () => { await api.post(`/contracts/${id}/documents/regenerate`); toast.info("Document generation queued"); }}>Queue contract & ticket</Button>}>
          <Table><THead><TR><TH>Number</TH><TH>Type</TH><TH>Generated</TH><TH>By</TH><TH /></TR></THead>
            <TBody>{docs?.items.map((d) => <TR key={d.id}><TD>{d.document_number} {d.is_reprint && <Badge>Copy</Badge>}</TD><TD>{d.doc_type}</TD><TD>{new Date(d.generated_at).toLocaleString()}</TD><TD>{d.generated_by}</TD>
              <TD className="text-right"><Button size="sm" variant="ghost" onClick={() => openFile(`/documents/${d.id}/pdf`).catch((e) => toast.error(errorMessage(e)))}><Printer /> Open</Button>
                <Button size="sm" variant="ghost" onClick={async () => { try { const r = await api.post<Doc>(`/documents/${d.id}/reprint`); await openFile(`/documents/${r.id}/pdf`); reloadDocs(); } catch (e) { toast.error(errorMessage(e)); } }}>Reprint</Button></TD></TR>)}</TBody></Table>
          {!docs?.items.length && <p className="text-sm text-muted-foreground">No documents yet. Documents are generated by the background worker shortly after posting.</p>}
        </Section></TabsContent>
        <TabsContent value="timeline"><Section title="Contract timeline">
          <ol className="relative space-y-3 border-l pl-5">{timeline?.map((e, i) => <li key={i} className="text-sm"><span className="absolute -left-1.5 mt-1.5 size-3 rounded-full border-2 border-card bg-primary" />
            <p><b>{e.action}</b> <span className="text-muted-foreground">by {e.user ?? "system"} · {new Date(e.at).toLocaleString()}</span></p>
            {e.reason && <p className="text-xs text-muted-foreground">Reason: {e.reason}</p>}{e.amount && <p className="text-xs">Amount {e.amount}</p>}</li>)}</ol>
        </Section></TabsContent>
      </Tabs>

      <ConfirmDialog open={disburse} onOpenChange={setDisburse} title={`Disburse ${c.draft_number}`} confirmLabel="Disburse loan"
        amount={<Money value={c.preview?.net_disbursement} currency={c.currency} />}
        lines={[["Customer", c.customer.full_name_en], ["Principal", <Money key="p" value={c.principal} currency={c.currency} />], ["Maturity", c.preview?.maturity_date],
          ["Method", <div key="m" className="pt-1"><MethodPicker method={method} setMethod={setMethod} reference={reference} setReference={setReference} session={session} currency={c.currency} /></div>]]}
        effect="Posts the principal and origination fees, records the cash movement, activates the contract with numbers assigned, and moves items to custody pending intake."
        onConfirm={async () => {
          const r = await api.post<{ contract: { contract_number: string } }>(`/contracts/${id}/activate`, { method, cashier_session_id: method === "CASH" ? session?.id : null, reference: reference || null }, newKey());
          toast.success(`Contract ${r.contract.contract_number} activated`); all();
        }} />
      <ReasonDialog open={cancelOpen} onOpenChange={setCancelOpen} title="Cancel contract" description="Items will be returned to the customer. Numbers are never reused." submitLabel="Cancel contract"
        onSubmit={async (reason) => { await api.post(`/contracts/${id}/cancel`, { reason }); toast.success("Contract cancelled"); reload(); }} />
      <ConfirmDialog open={waiverOpen} onOpenChange={setWaiverOpen} title="Request fee waiver" confirmLabel="Send for approval" requireReason="Reason"
        lines={[["Fee", <NativeSelect key="f" value={waiver.fee_code} onChange={(e) => setWaiver({ ...waiver, fee_code: e.target.value })}>{fees.map((f) => <option key={f.fee_code}>{f.fee_code}</option>)}</NativeSelect>],
          ["Amount", <Field key="a" label=""><Input value={waiver.amount} onChange={(e) => setWaiver({ ...waiver, amount: e.target.value })} /></Field>]]}
        effect="A manager or owner must approve. The waiver is posted as a credit against the fee."
        onConfirm={async (reason) => { await api.post(`/contracts/${id}/fee-waivers`, { ...waiver, reason }); toast.success("Waiver request sent"); }} />
    </>
  );
}
