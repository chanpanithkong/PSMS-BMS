"use client";
/** NFR-PRIV-004: preview and request an owner-approved retention (anonymisation) run. */
import { useState } from "react";
import Link from "next/link";
import { ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import { t as tr } from "@/lib/i18n";
import { api, ApiError, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Card, TBody, TD, TH, THead, TR, Table } from "@/components/ui/primitives";
import { ErrorState, PageHeader, ReasonDialog, Section, StatCard, useApi } from "@/components/common";

interface Preview { policy: { customer_years_after_last_activity: number; message_days: number }; customer_cutoff: string; message_cutoff: string;
  customers: number; messages: number; sample: { id: string; customer_number: string; last_activity: string }[] }

export default function Retention() {
  const { can } = useSession();
  const { data, error, reload } = useApi<Preview>("/retention/preview");
  const [ask, setAsk] = useState(false);
  const notConfigured = error instanceof ApiError && error.problem.code === "POLICY_NOT_CONFIGURED";
  return (
    <>
      <PageHeader title={tr("Data retention")} icon={ShieldCheck} crumbs={[{ label: "Administration" }, { label: "Data retention" }]}
        description={tr("Customers past the retention period are anonymised by a run the business owner approves. Contracts, ledger, payments, custody records, issued documents and the audit trail are always kept (NFR-PRIV-004).")}
        actions={can("privacy.retention.request") && data && (data.customers > 0 || data.messages > 0) && <Button onClick={() => setAsk(true)}>{tr("Request retention run")}</Button>} />
      {notConfigured ? <Alert tone="warning" title={tr("Retention policy not configured")}>{tr("Retention runs are disabled until the business owner approves the policy")} <Link className="underline" href="/settings/policies">privacy.retention</Link>.</Alert>
        : error ? <ErrorState error={error} retry={reload} /> : data && <>
          <div className="mb-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard label={tr("Customers due for anonymisation")} value={data.customers} hint={tr("No activity before {d}", { d: data.customer_cutoff })} />
            <StatCard label={tr("Messages due for clearing")} value={data.messages} hint={tr("Sent before {d}", { d: data.message_cutoff })} />
            <StatCard label={tr("Customer retention")} value={tr("{n} years", { n: data.policy.customer_years_after_last_activity })} hint={tr("after the last activity, all contracts closed")} />
            <StatCard label={tr("Message retention")} value={tr("{n} days", { n: data.policy.message_days })} />
          </div>
          <Section title={tr("Customers in this run")} description={tr("Eligibility is checked again when the owner approves; customers with open contracts or credit are never included.")}>
            {data.sample.length === 0 ? <p className="text-sm text-muted-foreground">{tr("No customer is due.")}</p>
              : <Card className="overflow-hidden"><Table><THead><TR><TH>{tr("Customer")}</TH><TH>{tr("Last activity")}</TH></TR></THead>
                <TBody>{data.sample.map((c) => <TR key={c.id}><TD><Link className="text-primary hover:underline" href={`/customers/${c.id}`}>{c.customer_number}</Link></TD><TD>{c.last_activity}</TD></TR>)}</TBody></Table></Card>}
          </Section>
        </>}
      <ReasonDialog open={ask} onOpenChange={setAsk} title={tr("Request retention run")}
        onSubmit={async (reason) => {
          try { const r = await api.post<{ request_number: string }>("/retention/runs", { reason }); toast.success(tr("Sent to the business owner for approval ({n})", { n: r.request_number })); reload(); }
          catch (e) { toast.error(errorMessage(e)); throw e; }
        }} />
    </>
  );
}
