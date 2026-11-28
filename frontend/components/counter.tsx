"use client";
/** Counter helpers: contract lookup by scan/entry, open cashier session hook, payment method picker. */
import { t as tr } from "@/lib/i18n";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ScanLine } from "lucide-react";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Input, NativeSelect } from "@/components/ui/primitives";
import { Field, Money, StatusBadge, type Quote } from "@/components/common";

export interface ContractSummary {
  id: string; draft_number: string; contract_number: string | null; ticket_number: string | null; status: string; condition: string | null;
  currency: string; principal: string; customer: { id: string; customer_number: string; full_name_en: string; status: string };
  product: { id: string; code: string; version: number; name: string; is_illustrative: boolean };
  maturity_date: string | null; grace_end_date: string | null; days_to_maturity: number | null; days_overdue: number;
  renewal_count: number; quote?: Quote | null; terms_version?: number; start_date?: string | null; approval_request_id: string | null;
}

export function ContractLookup({ onFound, initialId }: { onFound: (c: ContractSummary | null) => void; initialId?: string | null }) {
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => { ref.current?.focus(); }, []);
  useEffect(() => {
    if (!initialId) return;
    api.get<ContractSummary>(`/contracts/${initialId}`).then(onFound).catch((e) => setError(errorMessage(e)));
  }, [initialId]); // eslint-disable-line react-hooks/exhaustive-deps
  const find = async () => {
    if (code.trim().length < 2) return;
    setBusy(true); setError(null);
    try { onFound(await api.get<ContractSummary>("/contracts/lookup", { code: code.trim() })); }
    catch (e) { setError(errorMessage(e)); onFound(null); } finally { setBusy(false); }
  };
  return (
    <div className="space-y-2">
      <div className="flex gap-2">
        <div className="relative flex-1"><ScanLine className="pointer-events-none absolute top-2.5 left-3 size-4 text-muted-foreground" />
          <Input ref={ref} className="pl-9" placeholder={tr("Scan or enter ticket / contract number")} value={code} aria-label={tr("Ticket or contract number")}
            onChange={(e) => setCode(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); find(); } }} /></div>
        <Button onClick={find} disabled={busy}>{tr("Find")}</Button>
      </div>
      {error && <Alert tone="danger">{error}</Alert>}
    </div>
  );
}

export function ContractCard({ c }: { c: ContractSummary }) {
  return (
    <div className="flex flex-wrap items-center gap-x-6 gap-y-2 rounded-lg border bg-muted/30 px-4 py-3 text-sm">
      <div><p className="text-xs text-muted-foreground">{tr("Contract")}</p><Link className="font-semibold text-primary hover:underline" href={`/contracts/${c.id}`}>{c.contract_number ?? c.draft_number}</Link></div>
      <div><p className="text-xs text-muted-foreground">{tr("Ticket")}</p><p className="font-medium">{c.ticket_number ?? "—"}</p></div>
      <div><p className="text-xs text-muted-foreground">{tr("Customer")}</p><Link className="font-medium hover:underline" href={`/customers/${c.customer.id}`}>{c.customer.full_name_en}</Link></div>
      <div><p className="text-xs text-muted-foreground">{tr("Principal")}</p><Money value={c.principal} currency={c.currency} className="font-medium" /></div>
      <div><p className="text-xs text-muted-foreground">{tr("Maturity")}</p><p className="font-medium">{c.maturity_date ?? "—"}</p></div>
      <div className="flex gap-1.5"><StatusBadge status={c.status} /><StatusBadge status={c.condition} /></div>
    </div>
  );
}

export interface CashSession { id: string; session_number: string; status: string; currency: string; summary: { expected?: string } }

export function useMySession() {
  const { can } = useSession();
  const [session, setSession] = useState<CashSession | null | undefined>(undefined);
  useEffect(() => {
    if (!can("cash.session.open")) { setSession(null); return; }
    api.get<CashSession | null>("/cashier-sessions/current").then(setSession).catch(() => setSession(null));
  }, [can]);
  return session;
}

export function MethodPicker({ method, setMethod, reference, setReference, session, currency }: {
  method: string; setMethod: (m: string) => void; reference: string; setReference: (r: string) => void;
  session: CashSession | null | undefined; currency: string;
}) {
  const { runtime } = useSession();
  const methods = runtime?.payment_methods ?? ["CASH"];
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label={tr("Payment method")} required>
        <NativeSelect value={method} onChange={(e) => setMethod(e.target.value)}>{methods.map((m) => <option key={m} value={m}>{m.replace(/_/g, " ")}</option>)}</NativeSelect>
      </Field>
      {method === "CASH" ? (
        <div className="text-sm">
          <p className="mb-1.5 font-medium">{tr("Cashier session")}</p>
          {session ? <p className="text-muted-foreground">{session.session_number} · {session.status.toLowerCase()}{session.currency !== currency && <span className="text-destructive"> {tr("· currency")} {session.currency} ≠ {currency}</span>}</p>
            : <Alert tone="warning">{tr("No open cashier session.")} <Link className="font-medium underline" href="/cashier">{tr("Open a session")}</Link> {tr("to take cash.")}</Alert>}
        </div>
      ) : (
        <Field label={tr("Reference")} required hint={tr("Required for non-cash payments")}><Input value={reference} onChange={(e) => setReference(e.target.value)} /></Field>
      )}
    </div>
  );
}
