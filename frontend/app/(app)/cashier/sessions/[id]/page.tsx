"use client";
import { use, useState } from "react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { ErrorState, PageHeader, ReasonDialog, useApi } from "@/components/common";
import { PendingOpening, SessionView, type SessionDetail } from "@/components/session-view";

export default function SessionPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { can } = useSession();
  const { data: s, error, reload } = useApi<SessionDetail>(`/cashier-sessions/${id}`);
  const [reopen, setReopen] = useState(false);
  if (error) return <ErrorState error={error} retry={reload} />;
  if (!s) return null;
  return (
    <>
      <PageHeader title={`Session ${s.session_number}`} crumbs={[{ label: "Cashier" }, { label: "Session history", href: "/cashier/sessions" }, { label: s.session_number }]}
        actions={s.status === "CLOSED" && can("cash.session.reopen.request") && <Button variant="outline" onClick={() => setReopen(true)}>Request reopening</Button>} />
      <PendingOpening s={s} reload={reload} />
      <SessionView s={s} />
      <ReasonDialog open={reopen} onOpenChange={setReopen} title="Request session reopening" description="Closed sessions are never edited; reopening requires owner approval (BR-CSH-004)."
        onSubmit={async (reason) => { await api.post(`/cashier-sessions/${id}/reopen`, { reason }); toast.success("Reopening requested"); }} />
    </>
  );
}
