"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { use, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Card, Checkbox, Input, Label, NativeSelect, Textarea } from "@/components/ui/primitives";
import { Field, PageHeader, ReasonDialog, Section, StatusBadge, useApi } from "@/components/common";

const METHOD_UNIT: Record<string, string> = { M1: "PER_YEAR", M2: "PER_MONTH", M3: "PER_PERIOD", M4: "PER_TERM" };
const BASES: Record<string, string[]> = { M1: ["ACT_365F", "ACT_360", "ACT_ACT"], M2: ["DIV_30", "ACTUAL_MONTH"] };
const SRS_ALLOCATION = ["FEE", "OVERDUE", "INTEREST", "PRINCIPAL"];

interface Fee { fee_code: string; name: string; trigger: string; calc_type: string; value: string; min_amount: string | null; max_amount: string | null; deduct_from_disbursement: boolean; waivable: boolean; tiers: unknown[] }
type Prod = Record<string, unknown> & { id?: string; status?: string; version?: number; approval_request_id?: string | null; fees: Fee[] };

const EMPTY: Prod = {
  code: "", name: "", description: "", currency: "", interest_method: "", rate: "", rate_unit: "", day_count_basis: "", period_type: "", period_days: null,
  min_charge_days: "", term_length: "", term_unit: "", maturity_adjustment: "", grace_days: "", interest_accrual_end: "", flat_post_maturity: "",
  overdue_rule: { type: "" }, early_redemption_rule: "", renewal_rule: { required_components: [], new_term_basis: "", max_renewals: "", principal_reduction_allowed: false, capitalisation: false, post_grace_requires_approval: true, terms_source: "CURRENT_TERMS" },
  allocation_order: [], rounding_mode: "", cash_rounding_unit: "", min_principal: "", max_principal: "", max_ltv: "", partial_payment_allowed: "", min_partial_payment: "",
  charges_only_payment_allowed: "", overpayment_credit_allowed: "", legal_review_reference: "", fees: [],
};

function Sel({ value, onChange, options, placeholder = "Choose… (no default)", disabled }: { value: unknown; onChange: (v: string) => void; options: string[]; placeholder?: string; disabled?: boolean }) {
  return <NativeSelect disabled={disabled} value={String(value ?? "")} onChange={(e) => onChange(e.target.value)}><option value="">{placeholder}</option>{options.map((o) => <option key={o} value={o}>{o.replace(/_/g, " ")}</option>)}</NativeSelect>;
}

export default function ProductEditor({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const isNew = id === "new";
  const router = useRouter();
  const { can, runtime } = useSession();
  const { data } = useApi<Prod>(isNew ? null : `/loan-products/${id}`);
  const [p, setP] = useState<Prod>(EMPTY);
  const [submitOpen, setSubmitOpen] = useState(false);
  useEffect(() => { if (data) setP({ ...EMPTY, ...data, fees: data.fees ?? [] }); }, [data]);
  const editable = can("policy.manage") && (isNew || ["DRAFT", "REJECTED"].includes(String(p.status)));
  const set = (k: string, v: unknown) => setP((s) => ({ ...s, [k]: v }));
  const od = p.overdue_rule as Record<string, unknown>;
  const rr = p.renewal_rule as Record<string, unknown>;
  const m = String(p.interest_method);
  const yes = (v: unknown) => (v === "" || v === undefined || v === null ? "" : v === true || v === "true" ? "true" : "false");

  const payload = () => {
    const n = (v: unknown) => (v === "" || v === undefined ? null : v);
    const b = (v: unknown) => v === true || v === "true";
    return {
      ...(isNew ? { code: p.code } : {}), name: p.name, description: n(p.description), currency: p.currency, interest_method: m, rate: p.rate, rate_unit: METHOD_UNIT[m] ?? "",
      day_count_basis: n(p.day_count_basis), period_type: m === "M3" ? n(p.period_type) : null, period_days: m === "M3" && p.period_type === "DAYS" ? Number.parseInt(String(p.period_days), 10) : null,
      min_charge_days: Number.parseInt(String(p.min_charge_days), 10), term_length: Number.parseInt(String(p.term_length), 10), term_unit: p.term_unit, maturity_adjustment: p.maturity_adjustment,
      grace_days: Number.parseInt(String(p.grace_days), 10), interest_accrual_end: p.interest_accrual_end, flat_post_maturity: m === "M4" ? n(p.flat_post_maturity) : null,
      overdue_rule: { type: od.type, rate: n(od.rate), amount: n(od.amount), period_days: od.period_days ? Number.parseInt(String(od.period_days), 10) : null, cap: n(od.cap) },
      early_redemption_rule: p.early_redemption_rule,
      renewal_rule: { ...rr, max_renewals: Number.parseInt(String(rr.max_renewals), 10) },
      allocation_order: p.allocation_order, rounding_mode: p.rounding_mode, cash_rounding_unit: n(p.cash_rounding_unit), min_principal: p.min_principal, max_principal: p.max_principal,
      max_ltv: p.max_ltv, partial_payment_allowed: b(p.partial_payment_allowed), min_partial_payment: n(p.min_partial_payment), charges_only_payment_allowed: b(p.charges_only_payment_allowed),
      overpayment_credit_allowed: b(p.overpayment_credit_allowed), legal_review_reference: n(p.legal_review_reference),
      fees: p.fees.map((f) => ({ ...f, value: f.value || "0", min_amount: f.min_amount || null, max_amount: f.max_amount || null })),
    };
  };
  const save = async () => {
    try {
      const r = isNew ? await api.post<Prod>("/loan-products", payload()) : await api.put<Prod>(`/loan-products/${id}`, payload());
      toast.success(tr("Draft saved")); if (isNew) router.replace(`/settings/products/${r.id}`); else setP({ ...EMPTY, ...r });
    } catch (e) { toast.error(errorMessage(e)); }
  };
  const missing = ["name", "currency", "interest_method", "rate", "min_charge_days", "term_length", "term_unit", "maturity_adjustment", "grace_days", "interest_accrual_end",
    "early_redemption_rule", "rounding_mode", "min_principal", "max_principal", "max_ltv", "partial_payment_allowed", "charges_only_payment_allowed", "overpayment_credit_allowed"]
    .filter((k) => p[k] === "" || p[k] === undefined);

  return (
    <>
      <PageHeader title={isNew ? "New loan product" : `${p.code} v${p.version}`} crumbs={[{ label: "Settings" }, { label: "Loan products", href: "/settings/products" }, { label: isNew ? "New" : String(p.code) }]}
        description={tr("Every calculation parameter must be chosen explicitly; nothing is pre-set (CN-09). Values must be confirmed by the business owner, accountant and legal adviser before approval.")}
        actions={<>{p.status && <StatusBadge status={String(p.status)} className="text-sm" />}
          {editable && <Button variant="outline" onClick={save}>{tr("Save draft")}</Button>}
          {!isNew && editable && <Button onClick={() => setSubmitOpen(true)}>{tr("Submit for owner approval")}</Button>}
          {!isNew && p.status === "ACTIVE" && can("policy.manage") && <Button variant="outline" onClick={async () => { try { const r = await api.post<Prod>(`/loan-products/${id}/new-version`); router.push(`/settings/products/${r.id}`); } catch (e) { toast.error(errorMessage(e)); } }}>{tr("Create new version")}</Button>}
          {p.approval_request_id && <Button asChild variant="ghost"><Link href={`/approvals/${p.approval_request_id}`}>{tr("Approval")}</Link></Button>}</>} />
      {editable && missing.length > 0 && <Alert tone="warning" className="mb-4">Unset parameters: {missing.join(", ").replace(/_/g, " ")}.</Alert>}
      <div className="grid gap-4 xl:grid-cols-2">
        <Section title={tr("Identity")}>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label={tr("Code")} required><Input disabled={!isNew} value={String(p.code)} onChange={(e) => set("code", e.target.value.toUpperCase())} /></Field>
            <Field label={tr("Name")} required><Input disabled={!editable} value={String(p.name)} onChange={(e) => set("name", e.target.value)} /></Field>
            <Field label={tr("Currency")} required><Sel disabled={!editable} value={p.currency} onChange={(v) => set("currency", v)} options={runtime?.currencies.length ? runtime.currencies : ["USD", "KHR"]} /></Field>
            <Field label={tr("Legal review reference")} hint={tr("Free text supplied by the legal adviser")}><Input disabled={!editable} value={String(p.legal_review_reference ?? "")} onChange={(e) => set("legal_review_reference", e.target.value)} /></Field>
            <div className="sm:col-span-2"><Field label={tr("Description")}><Textarea disabled={!editable} rows={2} value={String(p.description ?? "")} onChange={(e) => set("description", e.target.value)} /></Field></div>
          </div>
        </Section>
        <Section title={tr("Interest (SRS §4.5.2)")}>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label={tr("Method")} required hint="M1 annual daily · M2 monthly pro-rata · M3 per started period · M4 flat per term"><Sel disabled={!editable} value={m} onChange={(v) => setP({ ...p, interest_method: v, day_count_basis: "", early_redemption_rule: "" })} options={["M1", "M2", "M3", "M4"]} /></Field>
            <Field label={`Rate (fraction, ${METHOD_UNIT[m]?.toLowerCase().replace("_", " ") ?? "unit set by method"})`} required hint="e.g. 0.03 = 3 %"><Input disabled={!editable} inputMode="decimal" value={String(p.rate)} onChange={(e) => set("rate", e.target.value)} /></Field>
            {BASES[m] && <Field label={tr("Day-count basis")} required><Sel disabled={!editable} value={p.day_count_basis} onChange={(v) => set("day_count_basis", v)} options={BASES[m]} /></Field>}
            {m === "M3" && <><Field label={tr("Period type")} required><Sel disabled={!editable} value={p.period_type} onChange={(v) => set("period_type", v)} options={["DAYS", "CALENDAR_MONTH"]} /></Field>
              {p.period_type === "DAYS" && <Field label={tr("Period days")} required><Input disabled={!editable} inputMode="numeric" value={String(p.period_days ?? "")} onChange={(e) => set("period_days", e.target.value)} /></Field>}</>}
            {m === "M4" && <Field label={tr("Flat charge after maturity")} required hint="Not specified by the SRS — business decision"><Sel disabled={!editable} value={p.flat_post_maturity} onChange={(v) => set("flat_post_maturity", v)} options={["NONE", "PER_STARTED_TERM"]} /></Field>}
            <Field label={tr("Minimum charge (days)")} required><Input disabled={!editable} inputMode="numeric" value={String(p.min_charge_days)} onChange={(e) => set("min_charge_days", e.target.value)} /></Field>
            <Field label={tr("Interest accrual end")} required hint="OQ-09"><Sel disabled={!editable} value={p.interest_accrual_end} onChange={(v) => set("interest_accrual_end", v)} options={["NONE", "MATURITY", "GRACE_END"]} /></Field>
            <Field label={tr("Early redemption rule")} required hint="OQ-11"><Sel disabled={!editable} value={p.early_redemption_rule} onChange={(v) => set("early_redemption_rule", v)} options={m === "M4" ? ["PRO_RATA_FLAT", "FULL_TERM_FLAT"] : ["INTEREST_TO_DATE"]} /></Field>
            <Field label={tr("Rounding mode")} required hint="Posted charges rounded once to the currency minor unit"><Sel disabled={!editable} value={p.rounding_mode} onChange={(v) => set("rounding_mode", v)} options={["HALF_UP", "HALF_EVEN", "DOWN"]} /></Field>
            <Field label={tr("Cash rounding unit (optional)")} hint={tr("e.g. 100 for KHR")}><Input disabled={!editable} inputMode="decimal" value={String(p.cash_rounding_unit ?? "")} onChange={(e) => set("cash_rounding_unit", e.target.value)} /></Field>
          </div>
        </Section>
        <Section title={tr("Term, limits and payments")}>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label={tr("Term length")} required><Input disabled={!editable} inputMode="numeric" value={String(p.term_length)} onChange={(e) => set("term_length", e.target.value)} /></Field>
            <Field label={tr("Term unit")} required><Sel disabled={!editable} value={p.term_unit} onChange={(v) => set("term_unit", v)} options={["DAYS", "MONTHS"]} /></Field>
            <Field label={tr("Maturity adjustment")} required><Sel disabled={!editable} value={p.maturity_adjustment} onChange={(v) => set("maturity_adjustment", v)} options={["NONE", "FOLLOWING_BUSINESS_DAY"]} /></Field>
            <Field label={tr("Grace days")} required hint="OQ-09"><Input disabled={!editable} inputMode="numeric" value={String(p.grace_days)} onChange={(e) => set("grace_days", e.target.value)} /></Field>
            <Field label={tr("Minimum principal")} required><Input disabled={!editable} inputMode="decimal" value={String(p.min_principal)} onChange={(e) => set("min_principal", e.target.value)} /></Field>
            <Field label={tr("Maximum principal")} required><Input disabled={!editable} inputMode="decimal" value={String(p.max_principal)} onChange={(e) => set("max_principal", e.target.value)} /></Field>
            <Field label={tr("Maximum LTV (fraction)")} required hint="e.g. 0.70"><Input disabled={!editable} inputMode="decimal" value={String(p.max_ltv)} onChange={(e) => set("max_ltv", e.target.value)} /></Field>
            <Field label={tr("Partial payments allowed")} required><Sel disabled={!editable} value={yes(p.partial_payment_allowed)} onChange={(v) => set("partial_payment_allowed", v)} options={["true", "false"]} /></Field>
            <Field label={tr("Minimum partial payment (optional)")}><Input disabled={!editable} inputMode="decimal" value={String(p.min_partial_payment ?? "")} onChange={(e) => set("min_partial_payment", e.target.value)} /></Field>
            <Field label={tr("Payments below charges due allowed")} required><Sel disabled={!editable} value={yes(p.charges_only_payment_allowed)} onChange={(v) => set("charges_only_payment_allowed", v)} options={["true", "false"]} /></Field>
            <Field label={tr("Overpayment held as customer credit")} required hint="BR-PAY-004"><Sel disabled={!editable} value={yes(p.overpayment_credit_allowed)} onChange={(v) => set("overpayment_credit_allowed", v)} options={["true", "false"]} /></Field>
          </div>
          <div className="mt-4"><p className="mb-1 text-sm font-medium">{tr("Payment allocation order")} <span className="text-destructive">*</span></p>
            <p className="mb-2 text-xs text-muted-foreground">{tr("Click components in order (OQ-10). The SRS proposed default is FEE → OVERDUE → INTEREST → PRINCIPAL — not approved.")}</p>
            <div className="flex flex-wrap gap-2">{SRS_ALLOCATION.map((c) => { const idx = (p.allocation_order as string[]).indexOf(c);
              return <Button key={c} type="button" size="sm" variant={idx >= 0 ? "default" : "outline"} disabled={!editable}
                onClick={() => set("allocation_order", idx >= 0 ? (p.allocation_order as string[]).filter((x) => x !== c) : [...(p.allocation_order as string[]), c])}>{idx >= 0 ? `${idx + 1}. ` : ""}{c}</Button>; })}
              {editable && <Button type="button" size="sm" variant="ghost" onClick={() => set("allocation_order", SRS_ALLOCATION)}>{tr("Use SRS proposed order")}</Button>}</div></div>
        </Section>
        <Section title={tr("Overdue rule (FR-CALC-004)")}>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label={tr("Type")} required><Sel disabled={!editable} value={od.type} onChange={(v) => set("overdue_rule", { type: v })} options={["NONE", "DAILY_PERCENT_PRINCIPAL", "FIXED_PER_PERIOD"]} /></Field>
            {od.type === "DAILY_PERCENT_PRINCIPAL" && <Field label={tr("Daily rate (fraction)")} required><Input disabled={!editable} value={String(od.rate ?? "")} onChange={(e) => set("overdue_rule", { ...od, rate: e.target.value })} /></Field>}
            {od.type === "FIXED_PER_PERIOD" && <><Field label={tr("Amount per period")} required><Input disabled={!editable} value={String(od.amount ?? "")} onChange={(e) => set("overdue_rule", { ...od, amount: e.target.value })} /></Field>
              <Field label={tr("Period days")} required><Input disabled={!editable} value={String(od.period_days ?? "")} onChange={(e) => set("overdue_rule", { ...od, period_days: e.target.value })} /></Field></>}
            {!!od.type && od.type !== "NONE" && <Field label={tr("Cap (optional)")}><Input disabled={!editable} value={String(od.cap ?? "")} onChange={(e) => set("overdue_rule", { ...od, cap: e.target.value })} /></Field>}
          </div>
          <p className="mt-2 text-xs text-muted-foreground">{tr("Overdue charges never accrue during the grace period (BR-OVD-001).")}</p>
        </Section>
        <Section title={tr("Renewal rule (OQ-12)")}>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="sm:col-span-2"><p className="mb-1 text-sm font-medium">{tr("Components that must be paid")}</p><div className="flex gap-4">{["INTEREST", "FEE", "OVERDUE"].map((c) =>
              <Label key={c} className="flex items-center gap-2 font-normal"><Checkbox disabled={!editable} checked={(rr.required_components as string[]).includes(c)}
                onCheckedChange={(v) => set("renewal_rule", { ...rr, required_components: v ? [...(rr.required_components as string[]), c] : (rr.required_components as string[]).filter((x) => x !== c) })} />{c}</Label>)}</div></div>
            <Field label={tr("New term starts from")} required><Sel disabled={!editable} value={rr.new_term_basis} onChange={(v) => set("renewal_rule", { ...rr, new_term_basis: v })} options={["RENEWAL_DATE", "PREVIOUS_MATURITY"]} /></Field>
            <Field label={tr("Maximum renewals")} required><Input disabled={!editable} inputMode="numeric" value={String(rr.max_renewals ?? "")} onChange={(e) => set("renewal_rule", { ...rr, max_renewals: e.target.value })} /></Field>
            <Field label={tr("Terms for the new period")}><Sel disabled={!editable} value={rr.terms_source} onChange={(v) => set("renewal_rule", { ...rr, terms_source: v })} options={["CURRENT_TERMS", "LATEST_PRODUCT_VERSION"]} /></Field>
            <div className="space-y-2 pt-6">
              <Label className="flex items-center gap-2 font-normal"><Checkbox disabled={!editable} checked={!!rr.principal_reduction_allowed} onCheckedChange={(v) => set("renewal_rule", { ...rr, principal_reduction_allowed: !!v })} /> {tr("Principal reduction allowed")}</Label>
              <Label className="flex items-center gap-2 font-normal"><Checkbox disabled={!editable} checked={!!rr.post_grace_requires_approval} onCheckedChange={(v) => set("renewal_rule", { ...rr, post_grace_requires_approval: !!v })} /> {tr("Renewal after grace requires approval")}</Label>
              <Label className="flex items-center gap-2 font-normal"><Checkbox disabled={!editable} checked={!!rr.capitalisation} onCheckedChange={(v) => set("renewal_rule", { ...rr, capitalisation: !!v })} /> {tr("Capitalisation of unpaid interest (M5)")}</Label>
            </div>
          </div>
          {!!rr.capitalisation && <Alert tone="warning" className="mt-3">{tr("M5 can only be approved when the global policy capitalisation_permitted is approved as true (BR-INT-004).")}</Alert>}
        </Section>
      </div>
      <Section title={tr("Fees (FR-CALC-003)")} className="mt-4" description={tr("No fee is charged unless defined here. STORAGE_PERIOD fees are not supported in this release.")}
        actions={editable && <Button size="sm" variant="outline" onClick={() => set("fees", [...p.fees, { fee_code: "", name: "", trigger: "ORIGINATION", calc_type: "FIXED", value: "", min_amount: null, max_amount: null, deduct_from_disbursement: false, waivable: false, tiers: [] }])}><Plus /> {tr("Add fee")}</Button>}>
        {p.fees.length === 0 ? <p className="text-sm text-muted-foreground">{tr("No fees.")}</p> : <div className="space-y-2">{p.fees.map((f, i) => {
          const up = (k: keyof Fee, v: unknown) => set("fees", p.fees.map((x, j) => (j === i ? { ...x, [k]: v } : x)));
          return <Card key={i} className="grid gap-2 p-3 sm:grid-cols-8">
            <Input disabled={!editable} placeholder={tr("Code")} value={f.fee_code} onChange={(e) => up("fee_code", e.target.value.toUpperCase())} aria-label={tr("Fee code")} />
            <Input disabled={!editable} placeholder={tr("Name")} value={f.name} onChange={(e) => up("name", e.target.value)} className="sm:col-span-2" aria-label={tr("Fee name")} />
            <Sel disabled={!editable} value={f.trigger} onChange={(v) => up("trigger", v)} options={["ORIGINATION", "RENEWAL", "LOST_TICKET", "REPRINT", "OTHER"]} />
            <Sel disabled={!editable} value={f.calc_type} onChange={(v) => up("calc_type", v)} options={["FIXED", "PERCENT_PRINCIPAL"]} />
            <Input disabled={!editable} placeholder={f.calc_type === "FIXED" ? "Amount" : "Rate"} value={f.value} onChange={(e) => up("value", e.target.value)} aria-label={tr("Fee value")} />
            <div className="flex flex-col gap-1 text-xs"><label className="flex items-center gap-1"><input type="checkbox" disabled={!editable || f.trigger !== "ORIGINATION"} checked={f.deduct_from_disbursement} onChange={(e) => up("deduct_from_disbursement", e.target.checked)} /> {tr("Deduct")}</label>
              <label className="flex items-center gap-1"><input type="checkbox" disabled={!editable} checked={f.waivable} onChange={(e) => up("waivable", e.target.checked)} /> {tr("Waivable")}</label></div>
            {editable && <Button size="icon" variant="ghost" onClick={() => set("fees", p.fees.filter((_, j) => j !== i))} aria-label={tr("Remove fee")}><Trash2 /></Button>}
          </Card>; })}</div>}
      </Section>
      <ReasonDialog open={submitOpen} onOpenChange={setSubmitOpen} title={tr("Submit product for approval")} description={tr("A different user with policy.approve (business owner) must approve. Validation checks enabled methods, currencies and maximum rates.")}
        submitLabel="Submit" onSubmit={async (reason) => { await save(); await api.post(`/loan-products/${id}/submit`, { reason }); toast.success(tr("Submitted for owner approval")); router.refresh(); location.reload(); }} />
    </>
  );
}
