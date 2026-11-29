"use client";
import { t as tr } from "@/lib/i18n";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Checkbox, Input, Label } from "@/components/ui/primitives";
import { PageHeader } from "@/components/common";
import { CollectionsTable } from "@/components/collections";

export default function Overdue() {
  const [f, setF] = useState({ min: "", max: "", grace: false });
  const [q, setQ] = useState<Record<string, string | boolean | undefined>>({});
  return (
    <>
      <PageHeader title={tr("Overdue contracts")} crumbs={[{ label: "Collections" }, { label: "Overdue" }]}
        description={tr("Days overdue = business date − grace end (FR-MAT-005). Forfeiture is never automatic; it requires notices, a waiting period and owner approval.")} />
      <form className="mb-3 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); setQ({ min_days: f.min || undefined, max_days: f.max || undefined, include_grace: f.grace || undefined }); }}>
        <Input className="w-32" inputMode="numeric" placeholder={tr("Min days")} value={f.min} onChange={(e) => setF({ ...f, min: e.target.value })} aria-label={tr("Minimum days overdue")} />
        <Input className="w-32" inputMode="numeric" placeholder={tr("Max days")} value={f.max} onChange={(e) => setF({ ...f, max: e.target.value })} aria-label={tr("Maximum days overdue")} />
        <Label className="flex items-center gap-2 px-2"><Checkbox checked={f.grace} onCheckedChange={(v) => setF({ ...f, grace: !!v })} /> {tr("Include contracts in grace")}</Label>
        <Button variant="secondary">{tr("Apply")}</Button>
      </form>
      <CollectionsTable path="/collections/overdue" query={q} overdue />
    </>
  );
}
