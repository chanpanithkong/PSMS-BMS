"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Check, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { cn, isDecimal } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Alert, Badge, Card, Input, NativeSelect } from "@/components/ui/primitives";
import { DL, Field, Money, MoneyInput, PageHeader, RuleList, Section, useApi } from "@/components/common";

interface Cust { id: string; customer_number: string; full_name_en: string; status: string }
interface Item { id: string; item_number: string; description: string; status: string; currency: string; assessed_value: string; market_value: string; valuation_ok: boolean; photo_count: number; category: { min_photos: number } }
interface Product { id: string; code: string; version: number; name: string; currency: string; interest_method: string; rate: string; rate_unit: string; term_length: number; term_unit: string; min_principal: string; max_principal: string; max_ltv: string; is_illustrative: boolean; status: string }
interface Preview {
  currency: string; start_date: string; maturity_date: string; grace_end_date: string; origination_fees: { fee_code: string; amount: string; deducted: boolean }[];
  fees_deducted: string; net_disbursement: string; interest_to_maturity: string; payoff_at_maturity: string; ltv: string | null; max_ltv: string;
  collateral_value: string; explanation: string[]; blocking: { rule_id: string; message: string }[]; approval_required: { rule_id: string; message: string }[];
}

const STEPS = ["Customer", "Items", "Product & principal", "Preview", "Review"];

function Wizard() {
  const router = useRouter();
  const sp = useSearchParams();
  const { runtime } = useSession();
  const [step, setStep] = useState(0);
  const [customer, setCustomer] = useState<Cust | null>(null);
  const [q, setQ] = useState("");
  const [results, setResults] = useState<Cust[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [productId, setProductId] = useState("");
  const [principal, setPrincipal] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [busy, setBusy] = useState(false);
  const { data: products } = useApi<Product[]>("/loan-products", { status: "ACTIVE" });
  const { data: items } = useApi<{ items: Item[] }>(customer ? "/items" : null, { customer_id: customer?.id, status: "DRAFT", page_size: 100 });
  const product = products?.find((p) => p.id === productId);
  const max = runtime?.max_items_per_contract ?? 1;

  useEffect(() => { const id = sp.get("customer"); if (id) api.get<Cust>(`/customers/${id}`).then((c) => { setCustomer(c); setStep(1); }).catch(() => undefined); }, [sp]);
  useEffect(() => {
    if (q.trim().length < 2) { setResults([]); return; }
    const h = setTimeout(() => api.get<{ items: Cust[] }>("/customers", { q: q.trim(), page_size: 8 }).then((r) => setResults(r.items)).catch(() => undefined), 250);
    return () => clearTimeout(h);
  }, [q]);

  const runPreview = async () => {
    setBusy(true);
    try { setPreview(await api.post<Preview>("/calculations/preview", { customer_id: customer!.id, item_ids: selected, loan_product_id: productId, principal })); setStep(3); }
    catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); }
  };
  const create = async (submit: boolean) => {
    setBusy(true);
    try {
      const c = await api.post<{ id: string; draft_number: string }>("/contracts", { customer_id: customer!.id, item_ids: selected, loan_product_id: productId, principal });
      if (submit) {
        const s = await api.post<{ status: string }>(`/contracts/${c.id}/submit`, {});
        toast.success(s.status === "APPROVED" ? `Contract ${c.draft_number} approved — ready for disbursement` : `Contract ${c.draft_number} sent for approval`);
      } else toast.success(tr("Draft {n} saved", { n: c.draft_number }));
      router.push(`/contracts/${c.id}`);
    } catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); }
  };

  const canNext = [!!customer, selected.length > 0 && selected.length <= max, !!product && isDecimal(principal, 4), !!preview && preview.blocking.length === 0, true][step];

  return (
    <>
      <PageHeader title={tr("New pawn contract")} crumbs={[{ label: "Contracts", href: "/contracts" }, { label: "New contract" }]}
        description={tr("All calculations are produced by the backend calculation engine. Principal and LTV limits apply (BR-ELG-002).")} />
      <ol className="mb-5 flex flex-wrap gap-2">{STEPS.map((s, i) => (
        <li key={s} className={cn("flex items-center gap-2 rounded-full border px-3 py-1 text-xs", i === step && "border-primary bg-primary/10 font-medium text-primary", i < step && "text-success")}>
          <span className="grid size-5 place-items-center rounded-full border text-[10px]">{i < step ? <Check className="size-3" /> : i + 1}</span>{tr(s)}</li>))}</ol>
      <Card className="p-5">
        {step === 0 && <div className="max-w-xl space-y-3">
          <Field label={tr("Search customer")}><Input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder={tr("Name, customer number or phone")} /></Field>
          <ul className="divide-y rounded-md border">{results.map((c) => <li key={c.id}><button className={cn("flex w-full cursor-pointer items-center justify-between px-3 py-2 text-left text-sm hover:bg-accent", customer?.id === c.id && "bg-accent")} onClick={() => setCustomer(c)}>
            <span>{c.full_name_en} · {c.customer_number}</span><Badge tone={c.status === "ACTIVE" ? "success" : "danger"}>{c.status}</Badge></button></li>)}</ul>
          {customer && <p className="text-sm">{tr("Selected:")} <b>{customer.full_name_en}</b></p>}
          <p className="text-xs text-muted-foreground">{tr("New customer?")} <Link className="text-primary underline" href="/customers/new">{tr("Register first")}</Link>.</p>
        </div>}
        {step === 1 && <div className="space-y-3">
          <p className="text-sm text-muted-foreground">{tr("Select up to")} {max} {tr("draft item(s) owned by")} {customer?.full_name_en}. <Link className="text-primary underline" href={`/items/new?customer=${customer?.id}&return=contract`}>{tr("Register another item")}</Link></p>
          {!items?.items.length && <Alert tone="warning">{tr("This customer has no available draft items.")}</Alert>}
          <div className="grid gap-2 md:grid-cols-2">{items?.items.map((i) => {
            const on = selected.includes(i.id);
            return <button key={i.id} onClick={() => setSelected(on ? selected.filter((x) => x !== i.id) : [...selected, i.id])}
              className={cn("cursor-pointer rounded-lg border p-3 text-left text-sm", on && "border-primary bg-primary/5")}>
              <div className="flex justify-between gap-2"><b>{i.item_number}</b><Money value={i.assessed_value} currency={i.currency} /></div>
              <p className="text-muted-foreground">{i.description}</p>
              <div className="mt-1 flex gap-1">{!i.valuation_ok && <Badge tone="warning">{tr("Valuation approval pending")}</Badge>}{i.photo_count < i.category.min_photos && <Badge tone="warning">{tr("Photos")} {i.photo_count}/{i.category.min_photos}</Badge>}</div>
            </button>; })}</div>
        </div>}
        {step === 2 && <div className="grid max-w-3xl gap-4 sm:grid-cols-2">
          <Field label={tr("Loan product (approved only)")} required><NativeSelect value={productId} onChange={(e) => setProductId(e.target.value)}><option value="">{tr("Choose…")}</option>
            {products?.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.code} v{p.version}){p.is_illustrative ? " — illustrative" : ""}</option>)}</NativeSelect></Field>
          <Field label={tr("Requested principal")} required hint={product ? `Between ${product.min_principal} and ${product.max_principal} ${product.currency}; max LTV ${(Number(product.max_ltv) * 100).toFixed(0)}%` : undefined}>
            <MoneyInput value={principal} onChange={setPrincipal} currency={product?.currency} /></Field>
          {product && <div className="sm:col-span-2"><DL cols={4} items={[["Method", product.interest_method], ["Rate", `${product.rate} ${product.rate_unit.toLowerCase().replace("_", " ")}`], ["Term", `${product.term_length} ${product.term_unit.toLowerCase()}`], ["Currency", product.currency]]} /></div>}
          {product?.is_illustrative && <Alert tone="warning" className="sm:col-span-2">{tr("This product is labelled ILLUSTRATIVE and has not been approved for operational use.")}</Alert>}
          {!products?.length && <Alert tone="warning" className="sm:col-span-2">{tr("No approved loan product exists. Products must be drafted and approved by the business owner (FR-CFG-001).")}</Alert>}
        </div>}
        {step >= 3 && preview && <div className="grid gap-4 lg:grid-cols-2">
          <Section title={tr("Backend calculation preview")}>
            <DL cols={2} items={[["Start date", preview.start_date], ["Maturity date", preview.maturity_date], ["Grace period ends", preview.grace_end_date], ["LTV", preview.ltv ? `${(Number(preview.ltv) * 100).toFixed(2)}% (max ${(Number(preview.max_ltv) * 100).toFixed(2)}%)` : "—"],
              ["Collateral value", <Money key="c" value={preview.collateral_value} currency={preview.currency} />], ["Fees deducted", <Money key="f" value={preview.fees_deducted} currency={preview.currency} />],
              ["Net disbursement", <Money key="n" value={preview.net_disbursement} currency={preview.currency} className="font-semibold" />], ["Interest to maturity", <Money key="i" value={preview.interest_to_maturity} currency={preview.currency} />],
              ["Payoff at maturity", <Money key="p" value={preview.payoff_at_maturity} currency={preview.currency} className="font-semibold" />]]} />
            <ul className="mt-3 list-disc space-y-1 pl-5 text-xs text-muted-foreground">{preview.explanation.map((e, i) => <li key={i}>{e}</li>)}</ul>
          </Section>
          <div className="space-y-3">
            {preview.blocking.length > 0 && <Section title={tr("Cannot proceed")}><RuleList items={preview.blocking.map((b) => ({ ...b, ok: false }))} /></Section>}
            {preview.approval_required.length > 0 && <Alert tone="warning" title={tr("Approval required")}>{tr("This contract will be sent for manager approval on submission.")}<div className="mt-2"><RuleList items={preview.approval_required} /></div></Alert>}
            {preview.blocking.length === 0 && preview.approval_required.length === 0 && <Alert tone="success" title={tr("Within approval limits")}>{tr("The contract will be approved on submission and can be disbursed by a cashier.")}</Alert>}
            {step === 4 && <Section title={tr("Review")}><DL cols={2} items={[["Customer", customer?.full_name_en], ["Items", selected.length], ["Product", product?.name], ["Principal", <Money key="p" value={principal} currency={product?.currency} />]]} /></Section>}
          </div>
        </div>}
        <div className="mt-6 flex justify-between gap-2 border-t pt-4">
          <Button variant="outline" disabled={step === 0 || busy} onClick={() => setStep(step - 1)}>{tr("Back")}</Button>
          <div className="flex gap-2">
            {step === 2 && <Button disabled={!canNext || busy} onClick={runPreview}>{busy && <Loader2 className="animate-spin" />} {tr("Calculate preview")}</Button>}
            {step < 2 && <Button disabled={!canNext} onClick={() => setStep(step + 1)}>{tr("Next")}</Button>}
            {step === 3 && <Button disabled={!canNext} onClick={() => setStep(4)}>{tr("Review")}</Button>}
            {step === 4 && <><Button variant="outline" disabled={busy} onClick={() => create(false)}>{tr("Save draft")}</Button>
              <Button disabled={busy} onClick={() => create(true)}>{busy && <Loader2 className="animate-spin" />} {tr("Create and submit")}</Button></>}
          </div>
        </div>
      </Card>
    </>
  );
}

export default function NewContract() { return <Suspense><Wizard /></Suspense>; }
