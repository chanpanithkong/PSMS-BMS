"use client";
import { t as tr } from "@/lib/i18n";
import Link from "next/link";
import { Plus } from "lucide-react";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Badge, Card, TBody, TD, TH, THead, TR, Table } from "@/components/ui/primitives";
import { EmptyState, ErrorState, PageHeader, StatusBadge, useApi } from "@/components/common";

interface P { id: string; code: string; version: number; name: string; status: string; currency: string; interest_method: string; rate: string; rate_unit: string; term_length: number; term_unit: string; is_illustrative: boolean; legal_review_reference: string | null; effective_from: string | null }

export default function Products() {
  const { can } = useSession();
  const { data, error, reload } = useApi<P[]>("/loan-products");
  return (
    <>
      <PageHeader title={tr("Loan products")} crumbs={[{ label: "Settings" }, { label: "Loan products" }]}
        description={tr("Versioned policy configuration. A product is used only after owner approval; changing a product creates a new version and never alters existing contracts (FR-CALC-013).")}
        actions={can("policy.manage") && <Button asChild><Link href="/settings/products/new"><Plus /> {tr("New product")}</Link></Button>} />
      {error && <ErrorState error={error} retry={reload} />}
      <Card>{!data?.length ? <EmptyState title={tr("No loan products")} description={tr("No product has been defined. Products require explicit, approved calculation parameters — none are assumed.")} /> :
        <Table><THead><TR><TH>{tr("Product")}</TH><TH>{tr("Version")}</TH><TH>{tr("Status")}</TH><TH>{tr("Method / rate")}</TH><TH>{tr("Term")}</TH><TH>{tr("Currency")}</TH><TH>{tr("Legal review")}</TH><TH>{tr("Effective")}</TH></TR></THead>
          <TBody>{data.map((p) => <TR key={p.id}><TD><Link className="font-medium text-primary hover:underline" href={`/settings/products/${p.id}`}>{p.code}</Link>
            <span className="block text-xs text-muted-foreground">{p.name}</span>{p.is_illustrative && <Badge tone="warning">{tr("Illustrative")}</Badge>}</TD><TD>v{p.version}</TD><TD><StatusBadge status={p.status} /></TD>
            <TD>{p.interest_method} · {p.rate} {p.rate_unit.toLowerCase().replace("_", " ")}</TD><TD>{p.term_length} {p.term_unit.toLowerCase()}</TD><TD>{p.currency}</TD>
            <TD>{p.legal_review_reference ?? <span className="text-muted-foreground">{tr("Not recorded")}</span>}</TD><TD>{p.effective_from ?? "—"}</TD></TR>)}</TBody></Table>}</Card>
    </>
  );
}
