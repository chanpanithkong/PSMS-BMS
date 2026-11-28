"use client";
import { t as tr } from "@/lib/i18n";
import { useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { Input } from "@/components/ui/primitives";
import { Button } from "@/components/ui/button";
import { DataTable, PageHeader, StatusBadge } from "@/components/common";
import { contractCols } from "@/components/columns";
import type { ContractSummary } from "@/components/counter";

const cols: ColumnDef<ContractSummary, unknown>[] = [...contractCols.slice(0, 3), { header: "Renewals", cell: ({ row }) => row.original.renewal_count },
  { header: "Status", cell: ({ row }) => <StatusBadge status={row.original.status} /> }, { header: "Current maturity", cell: ({ row }) => row.original.maturity_date ?? "—" }];

export default function RenewalHistory() {
  const [q, setQ] = useState("");
  const [query, setQuery] = useState<Record<string, string | undefined>>({ status: "ACTIVE,REDEMPTION_PAID,REDEEMED,FORFEITURE_REVIEW,FORFEITED" });
  return (
    <>
      <PageHeader title={tr("Renewal history")} crumbs={[{ label: "Renewals" }, { label: "History" }]} description={tr("Open a contract to see every renewal with previous and new maturity, amounts and approvals (FR-REN-006).")} />
      <DataTable<ContractSummary> path="/contracts" query={query} columns={cols} rowHref={(r) => `/contracts/${r.id}`}
        toolbar={<form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); setQuery({ ...query, q: q || undefined }); }}>
          <Input placeholder={tr("Contract, ticket or customer")} value={q} onChange={(e) => setQ(e.target.value)} /><Button variant="secondary">{tr("Search")}</Button></form>} />
    </>
  );
}
