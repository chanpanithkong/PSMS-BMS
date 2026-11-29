"use client";
import { t as tr } from "@/lib/i18n";
import { useState } from "react";
import { NativeSelect } from "@/components/ui/primitives";
import { PageHeader } from "@/components/common";
import { CollectionsTable } from "@/components/collections";

export default function Maturing() {
  const [days, setDays] = useState(7);
  return (
    <>
      <PageHeader title={tr("Maturing contracts")} crumbs={[{ label: "Collections" }, { label: "Maturing" }]}
        description={tr("Active contracts maturing within the selected window, with payoff, contacts and notices (FR-MAT-001, RPT-07).")}
        actions={<NativeSelect className="w-40" value={days} onChange={(e) => setDays(Number.parseInt(e.target.value, 10))} aria-label={tr("Window")}>
          {[0, 3, 7, 14, 30].map((d) => <option key={d} value={d}>{d === 0 ? tr("Today") : tr("Next {n} days", { n: d })}</option>)}</NativeSelect>} />
      <CollectionsTable path="/collections/maturing" query={{ days }} />
    </>
  );
}
