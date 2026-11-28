"use client";
import { useState } from "react";
import { LogOut, MonitorSmartphone } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Badge, Card, TBody, TD, TH, THead, TR, Table } from "@/components/ui/primitives";
import { EmptyState, ErrorState, PageHeader, ReasonDialog, Section, useApi } from "@/components/common";

interface Sess { id: string; created_at: string; last_seen_at: string; expires_at: string; ip: string | null; user_agent: string | null; is_current: boolean;
  user?: { id: string; username: string; name: string } }

/** A short, human label for a browser user-agent string. */
function device(ua: string | null): string {
  if (!ua) return "Unknown device";
  const browser = /Edg\//.test(ua) ? "Edge" : /Chrome\//.test(ua) ? "Chrome" : /Firefox\//.test(ua) ? "Firefox" : /Safari\//.test(ua) ? "Safari" : /python|testclient/i.test(ua) ? "API client" : "Browser";
  const os = /Windows/.test(ua) ? "Windows" : /Android/.test(ua) ? "Android" : /iPhone|iPad/.test(ua) ? "iOS" : /Mac OS/.test(ua) ? "macOS" : /Linux/.test(ua) ? "Linux" : "";
  return os ? `${browser} on ${os}` : browser;
}
const when = (s: string) => new Date(s).toLocaleString();

function SessionsTable({ rows, showUser, onRevoke, onRevokeUser }: { rows: Sess[]; showUser?: boolean; onRevoke: (s: Sess) => void; onRevokeUser?: (s: Sess) => void }) {
  if (!rows.length) return <EmptyState title="No other active sessions" />;
  return <Table><THead><TR>{showUser && <TH>User</TH>}<TH>Device</TH><TH>IP address</TH><TH>Signed in</TH><TH>Last active</TH><TH>Expires</TH><TH /></TR></THead>
    <TBody>{rows.map((s) => <TR key={s.id}>
      {showUser && <TD><span className="font-medium">{s.user?.name}</span> <span className="text-xs text-muted-foreground">{s.user?.username}</span></TD>}
      <TD title={s.user_agent ?? ""}>{device(s.user_agent)} {s.is_current && <Badge tone="success" className="ml-1">This device</Badge>}</TD>
      <TD className="tabular">{s.ip ?? "—"}</TD><TD>{when(s.created_at)}</TD><TD>{when(s.last_seen_at)}</TD><TD>{when(s.expires_at)}</TD>
      <TD className="space-x-1 text-right whitespace-nowrap">{!s.is_current && <Button size="sm" variant="outline" onClick={() => onRevoke(s)}><LogOut /> End session</Button>}
        {onRevokeUser && s.user && <Button size="sm" variant="ghost" onClick={() => onRevokeUser(s)}>Sign out everywhere</Button>}</TD></TR>)}</TBody></Table>;
}

export default function Sessions() {
  const { can } = useSession();
  const admin = can("user.manage");
  const mine = useApi<Sess[]>("/auth/sessions");
  const all = useApi<Sess[] | null>(admin ? "/sessions" : null);
  const [target, setTarget] = useState<{ kind: "mine" | "admin" | "user"; s: Sess } | null>(null);
  if (mine.error) return <ErrorState error={mine.error} retry={mine.reload} />;
  const reload = () => { mine.reload(); all.reload(); };
  const submit = async (reason: string) => {
    if (!target) return;
    try {
      if (target.kind === "mine") await api.post(`/auth/sessions/${target.s.id}/revoke`, { reason });
      else if (target.kind === "admin") await api.post(`/sessions/${target.s.id}/revoke`, { reason });
      else { const r = await api.post<{ revoked: number }>(`/users/${target.s.user!.id}/sessions/revoke`, { reason }); toast.success(`${r.revoked} session(s) ended`); reload(); return; }
      toast.success("Session ended"); reload();
    } catch (e) { toast.error(errorMessage(e)); throw e; }
  };
  return (
    <>
      <PageHeader title="Active sessions" crumbs={[{ label: "Account" }, { label: "Active sessions" }]}
        description="Sessions end after 15 minutes without activity or 10 hours after sign-in. Ending a session signs that browser out immediately; it is recorded in the audit log." />
      <Section title="Your sessions" description="If you see a device you do not recognise, end it and change your password.">
        <Card className="overflow-hidden"><SessionsTable rows={mine.data ?? []} onRevoke={(s) => setTarget({ kind: "mine", s })} /></Card>
      </Section>
      {admin && <Section title="All users" description="Every live session of users in your branch. Use “Sign out everywhere” for a lost device or a suspected compromise." actions={<MonitorSmartphone className="size-4 text-muted-foreground" />}>
        {all.error ? <ErrorState error={all.error} retry={all.reload} /> : <Card className="overflow-hidden"><SessionsTable rows={all.data ?? []} showUser
          onRevoke={(s) => setTarget({ kind: "admin", s })} onRevokeUser={(s) => setTarget({ kind: "user", s })} /></Card>}
      </Section>}
      <ReasonDialog open={!!target} onOpenChange={(o) => !o && setTarget(null)}
        title={target?.kind === "user" ? `Sign ${target.s.user?.name} out everywhere` : "End this session"}
        description={target?.kind === "user" ? "Every session of this user except yours ends now. They must sign in again." : "That browser is signed out immediately."}
        submitLabel={target?.kind === "user" ? "Sign out everywhere" : "End session"} onSubmit={submit} />
    </>
  );
}
