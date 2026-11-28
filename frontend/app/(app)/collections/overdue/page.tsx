"use client";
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
      <PageHeader title="Overdue contracts" crumbs={[{ label: "Collections" }, { label: "Overdue" }]}
        description="Days overdue = business date − grace end (FR-MAT-005). Forfeiture is never automatic; it requires notices, a waiting period and owner approval." />
      <form className="mb-3 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); setQ({ min_days: f.min || undefined, max_days: f.max || undefined, include_grace: f.grace || undefined }); }}>
        <Input className="w-32" inputMode="numeric" placeholder="Min days" value={f.min} onChange={(e) => setF({ ...f, min: e.target.value })} aria-label="Minimum days overdue" />
        <Input className="w-32" inputMode="numeric" placeholder="Max days" value={f.max} onChange={(e) => setF({ ...f, max: e.target.value })} aria-label="Maximum days overdue" />
        <Label className="flex items-center gap-2 px-2"><Checkbox checked={f.grace} onCheckedChange={(v) => setF({ ...f, grace: !!v })} /> Include contracts in grace</Label>
        <Button variant="secondary">Apply</Button>
      </form>
      <CollectionsTable path="/collections/overdue" query={q} overdue />
    </>
  );
}
