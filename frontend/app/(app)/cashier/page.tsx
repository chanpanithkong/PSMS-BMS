"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Lock, Unlock } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage, newKey } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Checkbox, Label, NativeSelect, Textarea } from "@/components/ui/primitives";
import { ConfirmDialog, ErrorState, Field, Money, MoneyInput, PageHeader, Section, useApi } from "@/components/common";
import { DenominationGrid, denominationTotal } from "@/components/denominations";
import { PendingOpening, SessionView, type SessionDetail } from "@/components/session-view";

interface Drawer { id: string; code: string; name: string; currency: string; is_active: boolean; session: { id: string } | null }

export default function MySession() {
  const { me, runtime, can } = useSession();
  const { data: s, error, reload, loading } = useApi<SessionDetail | null>("/cashier-sessions/current");
  const { data: drawers } = useApi<Drawer[]>("/cash-drawers");
  const [open, setOpen] = useState({ drawer_id: "", amount: "", source: "VAULT_TRANSFER", note: "" });
  const [useDenoms, setUseDenoms] = useState(false);
  const [denoms, setDenoms] = useState<Record<string, string>>({});
  const [closeOpen, setCloseOpen] = useState(false);
  const [counted, setCounted] = useState("");
  const [explanation, setExplanation] = useState("");
  const key = useRef(newKey());
  const drawer = drawers?.find((d) => d.id === open.drawer_id);
  useEffect(() => { if (useDenoms) { const t = denominationTotal(denoms); if (closeOpen) setCounted(t); else setOpen((o) => ({ ...o, amount: t })); } }, [denoms, useDenoms, closeOpen]);
  if (error) return <ErrorState error={error} retry={reload} />;
  const counts = () => useDenoms ? Object.fromEntries(Object.entries(denoms).filter(([, n]) => n && n !== "0").map(([d, n]) => [d, Number.parseInt(n, 10)])) : null;

  return (
    <>
      <PageHeader title={tr("My cashier session")} crumbs={[{ label: "Cashier" }, { label: "My session" }]}
        description={tr("One open session per cashier and per drawer. Cash transactions require your open session (BR-CSH-001). Closed sessions cannot be edited.")}
        actions={s && !["PENDING_APPROVAL", "PENDING_OPENING"].includes(s.status) && <><Button asChild variant="outline"><Link href="/cashier/transfers">{tr("Cash transfer")}</Link></Button>
          <Button onClick={() => { setCounted(""); setDenoms({}); setExplanation(""); key.current = newKey(); setCloseOpen(true); }}><Lock /> {tr("Close session")}</Button></>} />
      {!loading && !s && can("cash.session.open") && <Section title={tr("Open a session")} description={`Cashier ${me?.display_name} · business date ${me?.business_date}`}>
        <div className="grid max-w-3xl gap-4 sm:grid-cols-3">
          <Field label={tr("Drawer")} required><NativeSelect value={open.drawer_id} onChange={(e) => setOpen({ ...open, drawer_id: e.target.value })}><option value="">{tr("Choose…")}</option>
            {drawers?.filter((d) => d.is_active).map((d) => <option key={d.id} value={d.id} disabled={!!d.session}>{d.code} · {d.name} ({d.currency}){d.session ? " — in use" : ""}</option>)}</NativeSelect></Field>
          <Field label={tr("Opening float")} required><MoneyInput value={open.amount} onChange={(v) => setOpen({ ...open, amount: v })} currency={drawer?.currency} disabled={useDenoms} /></Field>
          <Field label={tr("Source")}><NativeSelect value={open.source} onChange={(e) => setOpen({ ...open, source: e.target.value })}><option value="VAULT_TRANSFER">{tr("Vault transfer")}</option><option value="PREVIOUS_CLOSING">{tr("Previous closing")}</option><option value="OTHER">{tr("Other")}</option></NativeSelect></Field>
        </div>
        <div className="mt-4 max-w-3xl"><Field label={open.source === "OTHER" ? "Where did the float come from?" : "Note (explain any difference from the previous closing)"} required={open.source === "OTHER"}>
          <Textarea value={open.note} onChange={(e) => setOpen({ ...open, note: e.target.value })} /></Field></div>
        <p className="mt-1 text-xs text-muted-foreground">{tr("The float is compared with the drawer's previous closing count or a second user's count. A difference, or a float from another source, needs manager approval before transactions can be posted (FR-CSH-001).")}</p>
        <Label className="my-3 flex items-center gap-2"><Checkbox checked={useDenoms} onCheckedChange={(v) => setUseDenoms(!!v)} /> {tr("Count by denomination")}</Label>
        {useDenoms && drawer && <DenominationGrid currency={drawer.currency} counts={denoms} setCounts={setDenoms} />}
        {!drawers?.length && <Alert tone="warning">{tr("No cash drawers are configured. An administrator must add drawers under Settings → Cash drawers.")}</Alert>}
        <Button className="mt-4" disabled={!open.drawer_id || !open.amount || (open.source === "OTHER" && open.note.trim().length < 3)} onClick={async () => {
          try { const r = await api.post<SessionDetail>("/cashier-sessions", { drawer_id: open.drawer_id, opening_amount: open.amount, opening_source: open.source, denominations: counts(), note: open.note || null });
            if (r?.status === "OPEN") toast.success(tr("Session opened")); else toast.warning(tr("Session pending: opening float needs confirmation or approval")); reload(); }
          catch (e) { toast.error(errorMessage(e)); } }}><Unlock /> {tr("Open session")}</Button>
      </Section>}
      {s?.status === "PENDING_APPROVAL" && <Alert tone="warning" className="mb-4" title={tr("Cash difference awaiting manager approval")}>{tr("The session is frozen until a manager approves the difference, or rejects it for a recount.")}</Alert>}
      {s && <PendingOpening s={s} reload={reload} />}
      {s && <SessionView s={s} />}
      {s && <ConfirmDialog open={closeOpen} onOpenChange={setCloseOpen} title={`Close session ${s.session_number}`} confirmLabel={tr("Close and reconcile")}
        amount={<Money value={counted || "0"} currency={s.currency} />}
        lines={[["Counted cash", <div key="c" className="space-y-2"><Label className="flex items-center gap-2"><Checkbox checked={useDenoms} onCheckedChange={(v) => setUseDenoms(!!v)} /> {tr("Count by denomination")}</Label>
          {useDenoms ? <DenominationGrid currency={s.currency} counts={denoms} setCounts={setDenoms} /> : <MoneyInput value={counted} onChange={setCounted} currency={s.currency} />}</div>],
          ...(s.blind_count ? [] : [["Expected", <Money key="e" value={s.summary.expected} currency={s.currency} />] as [string, React.ReactNode]]),
          ["Explanation (required above tolerance)", <Textarea key="x" value={explanation} onChange={(e) => setExplanation(e.target.value)} />]]}
        effect={`Expected = opening + cash in − cash out. Differences beyond the approved tolerance (${runtime ? "per policy" : "—"}) require manager approval and are recorded as over/short, never by editing transactions.`}
        onConfirm={async () => { const r = await api.post<SessionDetail>(`/cashier-sessions/${s.id}/close`, { counted_amount: counted, denominations: counts(), explanation: explanation || null }, key.current);
          toast[r.status === "CLOSED" ? "success" : "warning"](r.status === "CLOSED" ? "Session closed" : "Difference sent for manager approval"); reload(); }} />}
    </>
  );
}
