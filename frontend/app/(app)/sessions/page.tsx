"use client";
import { t as tr } from "@/lib/i18n";
import { useState } from "react";
import { LogOut, MonitorSmartphone, ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Badge, Card, Dialog, DialogContent, Input, TBody, TD, TH, THead, TR, Table } from "@/components/ui/primitives";
import { EmptyState, ErrorState, Field, PageHeader, ReasonDialog, Section, useApi } from "@/components/common";
import { CodeInput, type MfaSetup, RecoveryCodes, SetupKey } from "@/components/mfa";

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
  if (!rows.length) return <EmptyState title={tr("No other active sessions")} />;
  return <Table><THead><TR>{showUser && <TH>{tr("User")}</TH>}<TH>{tr("Device")}</TH><TH>{tr("IP address")}</TH><TH>{tr("Signed in")}</TH><TH>{tr("Last active")}</TH><TH>{tr("Expires")}</TH><TH /></TR></THead>
    <TBody>{rows.map((s) => <TR key={s.id}>
      {showUser && <TD><span className="font-medium">{s.user?.name}</span> <span className="text-xs text-muted-foreground">{s.user?.username}</span></TD>}
      <TD title={s.user_agent ?? ""}>{device(s.user_agent)} {s.is_current && <Badge tone="success" className="ml-1">{tr("This device")}</Badge>}</TD>
      <TD className="tabular">{s.ip ?? "—"}</TD><TD>{when(s.created_at)}</TD><TD>{when(s.last_seen_at)}</TD><TD>{when(s.expires_at)}</TD>
      <TD className="space-x-1 text-right whitespace-nowrap">{!s.is_current && <Button size="sm" variant="outline" onClick={() => onRevoke(s)}><LogOut /> {tr("End session")}</Button>}
        {onRevokeUser && s.user && <Button size="sm" variant="ghost" onClick={() => onRevokeUser(s)}>{tr("Sign out everywhere")}</Button>}</TD></TR>)}</TBody></Table>;
}

interface MfaStatus { enabled: boolean; enabled_at: string | null; required: boolean; recovery_codes_left: number }

/** FR-AUTH-010: turn two-step sign-in on or off and replace recovery codes. */
function TwoStep() {
  const { data: st, reload } = useApi<MfaStatus>("/auth/mfa");
  const [mode, setMode] = useState<"setup" | "codes" | "disable" | null>(null);
  const [setup, setSetup] = useState<MfaSetup | null>(null);
  const [code, setCode] = useState("");
  const [pw, setPw] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);
  if (!st) return null;
  const close = () => { setMode(null); setSetup(null); setCode(""); setPw(""); setCodes(null); reload(); };
  const run = async (fn: () => Promise<void>) => { setBusy(true); try { await fn(); } catch (e) { toast.error(errorMessage(e)); setCode(""); } finally { setBusy(false); } };
  const confirm = () => run(async () => {
    if (mode === "setup") { setCodes((await api.post<{ recovery_codes: string[] }>("/auth/mfa/enable", { code })).recovery_codes); toast.success(tr("Two-step sign-in is on; your other sessions were signed out")); }
    else if (mode === "codes") setCodes((await api.post<{ recovery_codes: string[] }>("/auth/mfa/recovery-codes", { code })).recovery_codes);
    else { await api.post("/auth/mfa/disable", { password: pw, code }); toast.success(tr("Two-step sign-in is off")); close(); }
  });
  return (
    <Section title={tr("Two-step sign-in")} description={tr("An authenticator code is asked for after your password.")} actions={<ShieldCheck className="size-4 text-muted-foreground" />}>
      {st.enabled ? <div className="flex flex-wrap items-center gap-3 text-sm">
        <Badge tone="success">{tr("On")}</Badge><span className="text-muted-foreground">since {st.enabled_at && new Date(st.enabled_at).toLocaleDateString()} · {st.recovery_codes_left} {tr("recovery codes left")}</span>
        {st.required && <Badge tone="outline">{tr("Required for your role")}</Badge>}
        <span className="ml-auto flex gap-2"><Button size="sm" variant="outline" onClick={() => setMode("codes")}>{tr("New recovery codes")}</Button>
          {!st.required && <Button size="sm" variant="ghost" onClick={() => setMode("disable")}>{tr("Turn off")}</Button>}</span></div>
        : <div className="flex flex-wrap items-center gap-3 text-sm"><Badge tone="outline">{tr("Off")}</Badge><span className="text-muted-foreground">{tr("Recommended for owners, managers, accountants and administrators.")}</span>
          <Button size="sm" className="ml-auto" disabled={busy} onClick={() => run(async () => { setSetup(await api.post<MfaSetup>("/auth/mfa/setup")); setMode("setup"); })}>{tr("Turn on")}</Button></div>}
      <Dialog open={!!mode} onOpenChange={(o) => !o && !busy && close()}><DialogContent title={mode === "setup" ? "Turn on two-step sign-in" : mode === "codes" ? "New recovery codes" : "Turn off two-step sign-in"}>
        {codes ? <RecoveryCodes codes={codes} onDone={close} /> : <div className="space-y-3">
          {mode === "setup" && setup && <SetupKey setup={setup} />}
          {mode === "codes" && <Alert tone="info">{tr("Your old recovery codes stop working.")}</Alert>}
          {mode === "disable" && <Field label={tr("Password")}><Input type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} /></Field>}
          <CodeInput value={code} onChange={setCode} autoFocus={mode !== "disable"} />
          <div className="flex justify-end"><Button disabled={busy || code.length !== 6 || (mode === "disable" && !pw)} onClick={confirm}>{mode === "disable" ? "Turn off" : "Confirm"}</Button></div></div>}
      </DialogContent></Dialog>
    </Section>
  );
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
      else { const r = await api.post<{ revoked: number }>(`/users/${target.s.user!.id}/sessions/revoke`, { reason }); toast.success(tr("{n} session(s) ended", { n: r.revoked })); reload(); return; }
      toast.success(tr("Session ended")); reload();
    } catch (e) { toast.error(errorMessage(e)); throw e; }
  };
  return (
    <>
      <PageHeader title={tr("Sign-in security")} crumbs={[{ label: "Account" }, { label: "Sign-in security" }]}
        description={tr("Sessions end after 15 minutes without activity or 10 hours after sign-in. Ending a session signs that browser out immediately; it is recorded in the audit log.")} />
      <TwoStep />
      <Section title={tr("Your sessions")} description={tr("If you see a device you do not recognise, end it and change your password.")}>
        <Card className="overflow-hidden"><SessionsTable rows={mine.data ?? []} onRevoke={(s) => setTarget({ kind: "mine", s })} /></Card>
      </Section>
      {admin && <Section title={tr("All users")} description={tr("Every live session of users in your branch. Use “Sign out everywhere” for a lost device or a suspected compromise.")} actions={<MonitorSmartphone className="size-4 text-muted-foreground" />}>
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
