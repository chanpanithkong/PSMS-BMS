"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Plus } from "lucide-react";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Input, NativeSelect } from "@/components/ui/primitives";
import { contractCols } from "@/components/columns";
import { DataTable, PageHeader } from "@/components/common";
import type { ContractSummary } from "@/components/counter";



function List() {
  const sp = useSearchParams();
  const { can } = useSession();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState(sp.get("status") ?? "");
  const [condition, setCondition] = useState(sp.get("condition") ?? "");
  const [query, setQuery] = useState<Record<string, string | undefined>>({ status: sp.get("status") ?? undefined, condition: sp.get("condition") ?? undefined });
  return (
    <>
      <PageHeader title={tr("Contracts")} crumbs={[{ label: "Contracts" }]} description={tr("Conditions (matured, in grace, overdue) are derived from the business date, never stored.")}
        actions={can("contract.create") && <Button asChild><Link href="/contracts/new"><Plus /> {tr("New contract")}</Link></Button>} />
      <DataTable<ContractSummary> path="/contracts" query={query} columns={contractCols} rowHref={(r) => `/contracts/${r.id}`}
        toolbar={<form className="flex w-full flex-wrap gap-2" onSubmit={(e) => { e.preventDefault(); setQuery({ q: q || undefined, status: status || undefined, condition: condition || undefined }); }}>
          <Input className="max-w-xs" placeholder={tr("Contract, ticket or customer")} value={q} onChange={(e) => setQ(e.target.value)} aria-label={tr("Search")} />
          <NativeSelect className="w-48" value={status} onChange={(e) => setStatus(e.target.value)} aria-label={tr("Status")}><option value="">{tr("All statuses")}</option>
            {["DRAFT", "PENDING_APPROVAL", "APPROVED", "ACTIVE", "REDEMPTION_PAID", "REDEEMED", "FORFEITURE_REVIEW", "FORFEITED", "CANCELLED"].map((s) => <option key={s}>{s}</option>)}</NativeSelect>
          <NativeSelect className="w-40" value={condition} onChange={(e) => setCondition(e.target.value)} aria-label={tr("Condition")}><option value="">{tr("Any condition")}</option>
            {["CURRENT", "MATURED", "IN_GRACE", "OVERDUE"].map((s) => <option key={s}>{s}</option>)}</NativeSelect>
          <Button variant="secondary">{tr("Filter")}</Button></form>} />
    </>
  );
}

export default function Contracts() { return <Suspense><List /></Suspense>; }
