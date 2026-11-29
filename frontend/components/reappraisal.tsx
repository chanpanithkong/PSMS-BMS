"use client";
/** Re-appraisal of pledged items during renewal (FR-REN-007). Original appraisals and the principal never change. */
import { t as tr } from "@/lib/i18n";
import { useState } from "react";
import { Scale } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Badge, Dialog, DialogContent, NativeSelect, TBody, TD, TH, THead, TR, Table, Textarea } from "@/components/ui/primitives";
import { Field, Money, MoneyInput, Section } from "@/components/common";

export interface RenewalItem { item_id: string; item_number: string; description: string; pledge_value: string; currency: string;
  reappraisal: { assessed_value: string; market_value: string; condition_grade: string | null; business_date: string; valuation_basis: string } | null }
const GRADES = ["NEW", "EXCELLENT", "GOOD", "FAIR", "POOR", "DAMAGED"];

export function ReappraisalSection({ contractId, items, required, canAppraise, onSaved }: {
  contractId: string; items: RenewalItem[]; required: boolean; canAppraise: boolean; onSaved: () => void;
}) {
  const [edit, setEdit] = useState<RenewalItem | null>(null);
  const [f, setF] = useState({ condition_grade: "GOOD", condition_notes: "", market_value: "", assessed_value: "", valuation_basis: "" });
  const [busy, setBusy] = useState(false);
  const open = (it: RenewalItem) => { setF({ condition_grade: it.reappraisal?.condition_grade ?? "GOOD", condition_notes: "", market_value: "", assessed_value: "", valuation_basis: "" }); setEdit(it); };
  const save = async () => {
    if (!edit) return;
    setBusy(true);
    try { await api.post(`/contracts/${contractId}/items/${edit.item_id}/reappraisals`, { ...f, condition_notes: f.condition_notes || null }); toast.success(tr("{n} re-appraised", { n: edit.item_number })); setEdit(null); onSaved(); }
    catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); }
  };
  const over = f.market_value && f.assessed_value && Number(f.assessed_value) > Number(f.market_value);
  return (
    <Section title={tr("Pledged items")} description={required ? "Policy requires every item to be re-appraised during this term before renewal." : "Re-appraisal is optional. The original appraisal is kept; the loan amount does not change."}
      actions={required && <Badge tone="warning">{tr("Re-appraisal required")}</Badge>}>
      <Table><THead><TR><TH>{tr("Item")}</TH><TH className="text-right">{tr("Value at pledge")}</TH><TH className="text-right">{tr("Re-appraised")}</TH><TH /></TR></THead>
        <TBody>{items.map((it) => <TR key={it.item_id}>
          <TD><span className="font-medium">{it.item_number}</span> <span className="text-muted-foreground">{it.description}</span></TD>
          <TD className="text-right"><Money value={it.pledge_value} currency={it.currency} /></TD>
          <TD className="text-right">{it.reappraisal ? <span><Money value={it.reappraisal.assessed_value} currency={it.currency} /> <span className="text-xs text-muted-foreground">({it.reappraisal.business_date})</span></span>
            : <span className={required ? "text-destructive" : "text-muted-foreground"}>{required ? "Needed" : "—"}</span>}</TD>
          <TD className="text-right">{canAppraise && <Button size="sm" variant="outline" onClick={() => open(it)}><Scale /> {it.reappraisal ? "Re-appraise again" : "Re-appraise"}</Button>}</TD></TR>)}</TBody></Table>
      <Dialog open={!!edit} onOpenChange={(o) => !o && !busy && setEdit(null)}><DialogContent title={edit ? `Re-appraise ${edit.item_number}` : ""} description={tr("Recorded as a new appraisal. A lower collateral value that breaks the loan-to-value limit makes the renewal need manager approval.")}>
        {edit && <div className="grid gap-3 sm:grid-cols-2">
          <Field label={tr("Condition grade")} required><NativeSelect value={f.condition_grade} onChange={(e) => setF({ ...f, condition_grade: e.target.value })}>{GRADES.map((g) => <option key={g}>{g}</option>)}</NativeSelect></Field>
          <div />
          <Field label={tr("Estimated market value")} required><MoneyInput value={f.market_value} onChange={(v) => setF({ ...f, market_value: v })} currency={edit.currency} /></Field>
          <Field label={tr("Collateral value")} required error={over ? "Cannot exceed the market value" : undefined}><MoneyInput value={f.assessed_value} onChange={(v) => setF({ ...f, assessed_value: v })} currency={edit.currency} /></Field>
          <div className="sm:col-span-2"><Field label={tr("Valuation basis")} required hint={tr("e.g. weight × today's reference price, condition")}><Textarea rows={2} value={f.valuation_basis} onChange={(e) => setF({ ...f, valuation_basis: e.target.value })} /></Field></div>
          <div className="sm:col-span-2"><Field label={tr("Condition notes")}><Textarea rows={2} value={f.condition_notes} onChange={(e) => setF({ ...f, condition_notes: e.target.value })} /></Field></div>
          <div className="flex justify-end gap-2 sm:col-span-2"><Button variant="outline" disabled={busy} onClick={() => setEdit(null)}>{tr("Cancel")}</Button>
            <Button disabled={busy || !f.market_value || !f.assessed_value || !!over || f.valuation_basis.trim().length < 3} onClick={save}>{tr("Save re-appraisal")}</Button></div>
        </div>}
      </DialogContent></Dialog>
    </Section>
  );
}
