"use client";
import { t as tr } from "@/lib/i18n";
import { useState } from "react";
import { NativeSelect } from "@/components/ui/primitives";
import { Button } from "@/components/ui/button";
import { DataTable, PageHeader, useApi } from "@/components/common";
import { itemCols, type ItemRow } from "@/components/columns";

export default function Custody() {
  const { data: locs } = useApi<{ id: string; code: string; name: string; item_count: number }[]>("/storage-locations");
  const [loc, setLoc] = useState("");
  const [status, setStatus] = useState("IN_CUSTODY,RELEASE_PENDING,FORFEITED,DISPOSAL_APPROVED,DAMAGED,MISSING");
  const [q, setQ] = useState<Record<string, string | undefined>>({ status });
  return (
    <>
      <PageHeader title={tr("Items in custody")} crumbs={[{ label: "Inventory" }, { label: "Item custody" }]} description={tr("Every in-custody item has exactly one current location (BR-ITM-005). Totals match RPT-09.")} />
      <div className="mb-3 flex flex-wrap gap-2">{locs?.map((l) => <button key={l.id} onClick={() => { setLoc(l.id); setQ({ status, location_id: l.id }); }}
        className={`cursor-pointer rounded-lg border px-3 py-2 text-left text-sm ${loc === l.id ? "border-primary bg-primary/5" : ""}`}><b>{l.code}</b> · {l.name}<span className="block text-xs text-muted-foreground">{tr("{n} item(s)", { n: l.item_count })}</span></button>)}
        {loc && <Button variant="ghost" onClick={() => { setLoc(""); setQ({ status }); }}>{tr("All locations")}</Button>}</div>
      <DataTable<ItemRow> path="/items" query={q} columns={itemCols} rowHref={(r) => `/items/${r.id}`}
        toolbar={<NativeSelect className="w-72" value={status} onChange={(e) => { setStatus(e.target.value); setQ({ ...q, status: e.target.value }); }} aria-label={tr("Status")}>
          <option value="IN_CUSTODY,RELEASE_PENDING,FORFEITED,DISPOSAL_APPROVED,DAMAGED,MISSING">{tr("All held items")}</option>
          {["IN_CUSTODY", "RELEASE_PENDING", "FORFEITED", "DISPOSAL_APPROVED", "DAMAGED", "MISSING"].map((s) => <option key={s}>{s}</option>)}</NativeSelect>} />
    </>
  );
}
