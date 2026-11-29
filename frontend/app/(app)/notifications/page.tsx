"use client";
import { t as tr, ts } from "@/lib/i18n";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";
import { api, errorMessage, type Page } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge, Card, Tabs, TabsList, TabsTrigger } from "@/components/ui/primitives";
import { EmptyState, ErrorState, PageHeader, useApi } from "@/components/common";

interface N { id: string; type: string; title: string; body: string; link: string | null; severity: string; created_at: string; read_at: string | null; archived_at: string | null }

export default function Notifications() {
  const [status, setStatus] = useState("active");
  const { data, error, reload } = useApi<Page<N>>("/notifications", { status, page_size: 100 });
  const mark = async (action: string, ids?: string[]) => {
    try { await api.post("/notifications/mark", { action, ids, all: !ids }); reload(); } catch (e) { toast.error(errorMessage(e)); }
  };
  return (
    <>
      <PageHeader title={tr("Notification center")} crumbs={[{ label: "Notifications" }]} description={tr("In-app notifications for approvals, maturity, overdue contracts, cash differences and inventory incidents.")}
        actions={<Button size="sm" variant="outline" onClick={() => mark("read")}>{tr("Mark all read")}</Button>} />
      <Tabs value={status} onValueChange={setStatus}><TabsList>
        <TabsTrigger value="active">{tr("All")}</TabsTrigger><TabsTrigger value="unread">{tr("Unread")} {data?.unread ? `(${data.unread})` : ""}</TabsTrigger><TabsTrigger value="archived">{tr("Archived")}</TabsTrigger>
      </TabsList></Tabs>
      {error && <ErrorState error={error} retry={reload} />}
      <Card className="mt-3">
        {data?.items.length === 0 && <EmptyState title={tr("No notifications")} />}
        <ul className="divide-y">{data?.items.map((n) => (
          <li key={n.id} className={cn("flex items-start gap-3 px-5 py-3", !n.read_at && "bg-primary/5")}>
            <Badge tone={n.severity === "CRITICAL" ? "danger" : n.severity === "WARNING" ? "warning" : "info"} className="mt-0.5">{n.type.replace(/_/g, " ").toLowerCase()}</Badge>
            <div className="min-w-0 flex-1">
              {n.link ? <Link href={n.link} onClick={() => mark("read", [n.id])} className="font-medium hover:underline">{ts(n.title)}</Link> : <p className="font-medium">{ts(n.title)}</p>}
              {n.body && <p className="truncate text-xs text-muted-foreground">{ts(n.body)}</p>}
              <p className="text-[11px] text-muted-foreground">{new Date(n.created_at).toLocaleString()}</p>
            </div>
            <div className="flex gap-1">
              <Button size="sm" variant="ghost" onClick={() => mark(n.read_at ? "unread" : "read", [n.id])}>{n.read_at ? tr("Unread") : tr("Read")}</Button>
              {!n.archived_at && <Button size="sm" variant="ghost" onClick={() => mark("archive", [n.id])}>{tr("Archive")}</Button>}
            </div>
          </li>))}</ul>
      </Card>
    </>
  );
}
