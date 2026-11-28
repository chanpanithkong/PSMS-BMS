"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { useState } from "react";
import { Plus } from "lucide-react";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Input, NativeSelect } from "@/components/ui/primitives";
import { DataTable, PageHeader, useApi } from "@/components/common";
import { itemCols, type ItemRow } from "@/components/columns";



export default function Items() {
  const { can } = useSession();
  const { data: cats } = useApi<{ id: string; name_en: string }[]>("/item-categories");
  const [q, setQ] = useState("");
  const [f, setF] = useState({ status: "", category_id: "" });
  const [query, setQuery] = useState({});
  return (
    <>
      <PageHeader title={tr("Pawn items")} crumbs={[{ label: "Pawn items" }]} description={tr("Registered and appraised items, their status and custody location.")}
        actions={can("item.create") && <Button asChild><Link href="/items/new"><Plus /> {tr("Register item")}</Link></Button>} />
      <DataTable<ItemRow> path="/items" query={query} columns={itemCols} rowHref={(r) => `/items/${r.id}`}
        toolbar={<form className="flex w-full flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); setQuery({ q: q || undefined, status: f.status || undefined, category_id: f.category_id || undefined }); }}>
          <Input className="max-w-xs" placeholder={tr("Item number, serial, description")} value={q} onChange={(e) => setQ(e.target.value)} aria-label={tr("Search items")} />
          <NativeSelect className="w-44" value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })} aria-label={tr("Status")}><option value="">{tr("All statuses")}</option>
            {["DRAFT", "IN_CUSTODY", "RELEASE_PENDING", "RELEASED", "FORFEITED", "DISPOSAL_APPROVED", "DISPOSED", "MISSING", "DAMAGED", "RETURNED"].map((s) => <option key={s}>{s}</option>)}</NativeSelect>
          <NativeSelect className="w-44" value={f.category_id} onChange={(e) => setF({ ...f, category_id: e.target.value })} aria-label={tr("Category")}><option value="">{tr("All categories")}</option>
            {cats?.map((c) => <option key={c.id} value={c.id}>{c.name_en}</option>)}</NativeSelect>
          <Button type="submit" variant="secondary">{tr("Filter")}</Button></form>} />
    </>
  );
}
