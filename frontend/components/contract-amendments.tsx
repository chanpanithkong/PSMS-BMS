"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { useState } from "react";
import { FilePen } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Input, NativeSelect, TBody, TD, TH, THead, TR, Table } from "@/components/ui/primitives";
import { ConfirmDialog, EmptyState, Field, Section, StatusBadge, useApi } from "@/components/common";

/** FR-CTR-011: approved amendments of an Active contract. Nothing changes until the amendment is approved. */
interface Amendment {
  id: string; type: string; status: string; before: Record<string, unknown>; after: Record<string, unknown>;
  effective_from: string; reason: string; requested_by: string; requested_at: string; approval_request_id: string;
  request_number: string; decided_at: string | null; decision_note: string | null; new_terms_version: number | null;
}

const TYPES = [
  { id: "RATE_CHANGE", label: "Interest rate change" },
  { id: "GRACE_CHANGE", label: "Grace period change" },
  { id: "ITEM_CORRECTION", label: "Item description correction" },
] as const;
type Kind = (typeof TYPES)[number]["id"];
const ITEM_FIELDS = [["description", "Description"], ["brand", "Brand"], ["model", "Model"], ["serial_number", "Serial number"], ["identifying_marks", "Identifying marks"]] as const;

function describe(a: Amendment): string {
  if (a.type === "RATE_CHANGE") return `Rate ${a.before.rate} → ${a.after.rate}`;
  if (a.type === "GRACE_CHANGE") return `Grace ${a.before.grace_days} → ${a.after.grace_days} days (ends ${a.after.grace_end_date})`;
  const fields = Object.keys(a.after).filter((k) => !["item_id", "item_number"].includes(k));
  return `${a.after.item_number}: ${fields.map((f) => `${f.replace("_", " ")} "${a.before[f] ?? "—"}" → "${a.after[f] ?? "—"}"`).join("; ")}`;
}

export function ContractAmendments({ contractId, status, currentRate, currentGrace, interestMethod, items, onChanged }: {
  contractId: string; status: string; currentRate: string; currentGrace: number; interestMethod: string;
  items: { id: string; item_number: string; description: string }[]; onChanged: () => void;
}) {
  const { can, me } = useSession();
  const { data, reload } = useApi<Amendment[]>(`/contracts/${contractId}/amendments`);
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState<Kind>("RATE_CHANGE");
  const [rate, setRate] = useState("");
  const [grace, setGrace] = useState("");
  const [effective, setEffective] = useState("");
  const [itemId, setItemId] = useState("");
  const [fields, setFields] = useState<Record<string, string>>({});
  const canRequest = status === "ACTIVE" && can("contract.amend.request");
  const proRata = ["M1", "M2"].includes(interestMethod);
  const item = items.find((i) => i.id === itemId);

  const start = () => {
    setKind(proRata ? "RATE_CHANGE" : "ITEM_CORRECTION"); setRate(""); setGrace(""); setEffective(me?.business_date ?? "");
    setItemId(items[0]?.id ?? ""); setFields(items[0] ? { description: items[0].description } : {}); setOpen(true);
  };
  const changes = (): Record<string, unknown> =>
    kind === "RATE_CHANGE" ? { rate } : kind === "GRACE_CHANGE" ? { grace_days: Number(grace) } : { item_id: itemId, ...fields };

  const typeLines: [string, React.ReactNode][] = [["Amendment", (
    <NativeSelect key="k" aria-label={tr("Amendment type")} value={kind} onChange={(e) => setKind(e.target.value as Kind)}>
      {TYPES.map((t) => <option key={t.id} value={t.id} disabled={t.id !== "ITEM_CORRECTION" && !proRata}>{t.label}</option>)}
    </NativeSelect>)]];
  const detailLines: [string, React.ReactNode][] = kind === "RATE_CHANGE"
    ? [["Current rate", currentRate], ["New rate", <Field key="r" label="" hint={tr("Decimal per rate unit, e.g. 0.025 = 2.5%")}><Input aria-label={tr("New rate")} inputMode="decimal" value={rate} onChange={(e) => setRate(e.target.value)} /></Field>]]
    : kind === "GRACE_CHANGE"
      ? [["Current grace", `${currentGrace} days`], ["New grace (days)", <Input key="g" aria-label={tr("New grace days")} inputMode="numeric" value={grace} onChange={(e) => setGrace(e.target.value)} />]]
      : [["Item", <NativeSelect key="i" aria-label={tr("Item")} value={itemId} onChange={(e) => { const it = items.find((x) => x.id === e.target.value); setItemId(e.target.value); setFields(it ? { description: it.description } : {}); }}>
          {items.map((i) => <option key={i.id} value={i.id}>{i.item_number}</option>)}</NativeSelect>],
        ...ITEM_FIELDS.map(([f, l]): [string, React.ReactNode] => [l, <Input key={f} aria-label={l} value={fields[f] ?? ""}
          placeholder={f === "description" ? item?.description : "Leave blank to keep"} onChange={(e) => setFields({ ...fields, [f]: e.target.value })} />])];
  const effectiveLine: [string, React.ReactNode][] = kind === "ITEM_CORRECTION" ? [] : [["Effective from",
    <Input key="e" type="date" aria-label={tr("Effective from")} value={effective} max={me?.business_date} onChange={(e) => setEffective(e.target.value)} />]];
  const ready = kind === "RATE_CHANGE" ? /^\d*\.?\d+$/.test(rate) : kind === "GRACE_CHANGE" ? /^\d+$/.test(grace) : Object.values(fields).some((v) => v.trim());

  return (
    <Section title={tr("Amendments")} description={tr("Approved changes to an Active contract. Rate and grace changes create a new term version; nothing is edited in place (FR-CTR-011).")}
      actions={canRequest && <Button size="sm" variant="outline" onClick={start}><FilePen /> {tr("Request amendment")}</Button>}>
      {!data || data.length === 0 ? <EmptyState title={tr("No amendments")} description={tr("Requested amendments and their approval decisions appear here.")} /> : (
        <Table><THead><TR><TH>{tr("Requested")}</TH><TH>{tr("Change")}</TH><TH>{tr("Effective")}</TH><TH>{tr("Reason")}</TH><TH>{tr("Status")}</TH><TH>{tr("Terms")}</TH><TH>{tr("Request")}</TH></TR></THead>
          <TBody>{data.map((a) => <TR key={a.id}>
            <TD>{a.requested_at.slice(0, 10)}<span className="block text-xs text-muted-foreground">{a.requested_by}</span></TD>
            <TD className="max-w-md">{describe(a)}</TD><TD>{a.type === "ITEM_CORRECTION" ? "—" : a.effective_from}</TD>
            <TD className="max-w-xs">{a.reason}{a.decision_note && <span className="block text-xs text-muted-foreground">{tr("Decision:")} {a.decision_note}</span>}</TD>
            <TD><StatusBadge status={a.status} /></TD><TD>{a.new_terms_version ? `v${a.new_terms_version}` : "—"}</TD>
            <TD><Link className="text-primary hover:underline" href={`/approvals/${a.approval_request_id}`}>{a.request_number}</Link></TD></TR>)}</TBody></Table>
      )}
      <ConfirmDialog open={open} onOpenChange={setOpen} title={tr("Request contract amendment")} confirmLabel={tr("Send for approval")} requireReason="Reason"
        lines={[...typeLines, ...detailLines, ...effectiveLine]}
        effect={<>{proRata ? null : <Alert tone="warning" className="mb-2">{tr("Rate and grace changes are available for M1 and M2 contracts only; this one uses")} {interestMethod}.</Alert>}
          {tr("The owner must approve. Changes that raise the customer's cost are refused unless policy permits them.")}</>}
        onConfirm={async (reason) => {
          if (!ready) throw new Error("Enter the change before sending it for approval");
          await api.post(`/contracts/${contractId}/amendments`, { type: kind, changes: changes(), effective_from: kind === "ITEM_CORRECTION" ? me?.business_date : effective, reason });
          toast.success(tr("Amendment sent for approval")); reload(); onChanged();
        }} />
    </Section>
  );
}
