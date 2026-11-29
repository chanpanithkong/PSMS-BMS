"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { useState } from "react";
import { Pencil } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Dialog, DialogContent, Input, Textarea } from "@/components/ui/primitives";
import { DL, ErrorState, Field, PageHeader, Section, StatusBadge, useApi } from "@/components/common";

interface Branch { id: string; code: string; name_en: string; name_km: string | null; address: string | null; phone: string | null; timezone: string; default_currency: string; is_active: boolean; can_edit: boolean }
type Form = { name_en: string; name_km: string; address: string; phone: string; reason: string };

export default function BranchProfile() {
  const { runtime } = useSession();
  const { data: b, error, reload } = useApi<Branch>("/branch-profile");
  const [form, setForm] = useState<Form | null>(null);
  const [busy, setBusy] = useState(false);
  if (error) return <ErrorState error={error} retry={reload} />;
  if (!b) return null;
  const save = async () => {
    setBusy(true);
    try { await api.put("/branch-profile", { ...form, name_km: form!.name_km || null, address: form!.address || null, phone: form!.phone || null }); toast.success(tr("Branch profile saved")); setForm(null); reload(); }
    catch (e) { toast.error(errorMessage(e)); } finally { setBusy(false); }
  };
  return (
    <>
      <PageHeader title={tr("Branch profile")} crumbs={[{ label: "Settings" }, { label: "Branch profile" }]}
        description={tr("Shop name, address and phone printed on pawn contracts, tickets and receipts. Changes apply to documents generated afterwards, including reprints; files already issued are never altered. Every change is audited with a reason.")}
        actions={b.can_edit && <Button onClick={() => setForm({ name_en: b.name_en, name_km: b.name_km ?? "", address: b.address ?? "", phone: b.phone ?? "", reason: "" })}><Pencil /> {tr("Edit profile")}</Button>} />
      <div className="grid gap-4 xl:grid-cols-3">
        <Section title={b.name_en} className="xl:col-span-2" actions={<StatusBadge status={b.is_active ? "ACTIVE" : "INACTIVE"} />}>
          <DL cols={2} items={[["Branch code", b.code], ["Name (English)", b.name_en], ["Name (Khmer)", b.name_km ? <span key="k" lang="km">{b.name_km}</span> : "—"],
            ["Phone", b.phone ?? "—"], ["Address", b.address ?? "—"], ["Default currency", b.default_currency]]} />
        </Section>
        <Section title={tr("Business date")}>
          <DL cols={1} items={[["Time zone", runtime?.timezone ?? b.timezone], ["Business date now", runtime?.business_date ?? "—"]]} />
          <p className="mt-3 text-xs text-muted-foreground">{tr("The time zone and the optional business-date cut-off are technical settings:")} <Link className="text-primary underline" href="/settings/policies">{tr("Policies → Technical")}</Link>. With a cut-off, postings at or after that time count for the next business date.</p>
        </Section>
      </div>
      {!b.can_edit && <Alert tone="info" className="mt-4">{tr("Only the business owner or the technical administrator can change the branch profile.")}</Alert>}
      <Dialog open={!!form} onOpenChange={(o) => !o && !busy && setForm(null)}><DialogContent title={tr("Edit branch profile")}>
        {form && <div className="grid gap-3 sm:grid-cols-2">
          <Field label={tr("Name (English)")} required><Input value={form.name_en} onChange={(e) => setForm({ ...form, name_en: e.target.value })} /></Field>
          <Field label={tr("Name (Khmer)")}><Input lang="km" value={form.name_km} onChange={(e) => setForm({ ...form, name_km: e.target.value })} /></Field>
          <Field label={tr("Phone")} hint={tr("Digits, spaces, + ( ) -")}><Input inputMode="tel" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} /></Field>
          <div className="sm:col-span-2"><Field label={tr("Address")}><Textarea value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} /></Field></div>
          <div className="sm:col-span-2"><Field label={tr("Reason for the change")} required><Input value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} /></Field></div>
        </div>}
        <div className="flex justify-end gap-2"><Button variant="outline" disabled={busy} onClick={() => setForm(null)}>{tr("Cancel")}</Button>
          <Button disabled={busy || !form || form.name_en.trim().length < 2 || form.reason.trim().length < 3} onClick={save}>{tr("Save")}</Button></div>
      </DialogContent></Dialog>
    </>
  );
}
