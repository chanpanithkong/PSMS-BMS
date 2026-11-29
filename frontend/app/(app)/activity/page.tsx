"use client";
import { t as tr, ts } from "@/lib/i18n";
import Link from "next/link";
import { Badge, Card } from "@/components/ui/primitives";
import { EmptyState, ErrorState, PageHeader, useApi } from "@/components/common";

interface Task { type: string; title: string; subtitle: string; href: string; at: string }

export default function Activity() {
  const { data, error, reload } = useApi<Task[]>("/work-queue");
  return (
    <>
      <PageHeader title={tr("Activity & tasks")} crumbs={[{ label: "Dashboard", href: "/" }, { label: "Activity" }]}
        description={tr("Work awaiting your role: approvals, disbursements, intake, releases and refund payouts.")} />
      {error && <ErrorState error={error} retry={reload} />}
      <Card>
        {data && data.length === 0 && <EmptyState title={tr("No tasks")} description={tr("Nothing is waiting for you right now.")} />}
        <ul className="divide-y">{data?.map((t, i) => (
          <li key={i}><Link href={t.href} className="flex items-center gap-3 px-5 py-3 hover:bg-muted/40">
            <Badge tone="primary" className="w-24 justify-center">{t.type}</Badge>
            <span className="min-w-0 flex-1"><span className="block font-medium">{ts(t.title)}</span><span className="block truncate text-xs text-muted-foreground">{ts(t.subtitle)}</span></span>
            <span className="text-xs text-muted-foreground">{new Date(t.at).toLocaleString()}</span></Link></li>))}</ul>
      </Card>
    </>
  );
}
