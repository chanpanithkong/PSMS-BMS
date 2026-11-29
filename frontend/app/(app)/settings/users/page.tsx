"use client";
import { t as tr, ts } from "@/lib/i18n";
import { useState } from "react";
import type { ColumnDef } from "@tanstack/react-table";
import { Plus } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Badge, Checkbox, Dialog, DialogContent, Input, Label, Textarea } from "@/components/ui/primitives";
import { DataTable, Field, PageHeader, StatusBadge, useApi } from "@/components/common";

interface U { id: string; username: string; display_name: string; email: string | null; status: string; roles: string[]; locked: boolean; last_login_at: string | null; must_change_password: boolean; mfa_enabled: boolean; row_version: number }
interface Role { id: string; code: string; name: string }

export default function Users() {
  const { can, me } = useSession();
  const { data: roles } = useApi<Role[]>("/roles");
  const [tick, setTick] = useState(0);
  const [edit, setEdit] = useState<(Partial<U> & { temporary_password?: string; reason?: string }) | null>(null);
  const [action, setAction] = useState<{ u: U; kind: "status" | "reset" | "unlock" | "mfa" } | null>(null);
  const [reason, setReason] = useState("");
  const [pw, setPw] = useState("");
  const refresh = () => setTick((t) => t + 1);
  const cols: ColumnDef<U, unknown>[] = [
    { header: "Username", accessorKey: "username" }, { header: "Name", accessorKey: "display_name" },
    { header: "Roles", cell: ({ row }) => <span className="flex flex-wrap gap-1">{row.original.roles.map((r) => <Badge key={r} tone="outline">{r}</Badge>)}</span> },
    { header: "Status", cell: ({ row }) => <span className="flex gap-1"><StatusBadge status={row.original.status} />{row.original.locked && <StatusBadge status="LOCKED" />}{row.original.must_change_password && <Badge tone="warning">{tr("Temp password")}</Badge>}{row.original.mfa_enabled && <Badge tone="success">2-step</Badge>}</span> },
    { header: "Last sign-in", cell: ({ row }) => row.original.last_login_at ? new Date(row.original.last_login_at).toLocaleString() : "—" },
    { header: "", id: "a", cell: ({ row }) => can("user.manage") && row.original.id !== me?.id && <div className="flex gap-1">
      <Button size="sm" variant="ghost" onClick={() => setEdit({ ...row.original })}>{tr("Edit")}</Button>
      <Button size="sm" variant="ghost" onClick={() => { setReason(""); setAction({ u: row.original, kind: "status" }); }}>{row.original.status === "ACTIVE" ? "Deactivate" : "Activate"}</Button>
      <Button size="sm" variant="ghost" onClick={() => { setReason(""); setPw(""); setAction({ u: row.original, kind: "reset" }); }}>{tr("Reset password")}</Button>
      {row.original.locked && <Button size="sm" variant="ghost" onClick={() => { setReason(""); setAction({ u: row.original, kind: "unlock" }); }}>{tr("Unlock")}</Button>}
      {row.original.mfa_enabled && <Button size="sm" variant="ghost" onClick={() => { setReason(""); setAction({ u: row.original, kind: "mfa" }); }}>{tr("Reset 2-step")}</Button>}</div> },
  ];
  const save = async () => {
    try {
      if (edit?.id) await api.patch(`/users/${edit.id}`, { display_name: edit.display_name, email: edit.email || null, roles: edit.roles, reason: edit.reason || null, row_version: edit.row_version });
      else await api.post("/users", { username: edit!.username, display_name: edit!.display_name, email: edit!.email || null, roles: edit!.roles ?? [], temporary_password: edit!.temporary_password, reason: edit!.reason || null });
      toast.success(tr("User saved")); setEdit(null); refresh();
    } catch (e) { toast.error(errorMessage(e)); }
  };
  const doAction = async () => {
    if (!action) return;
    try {
      if (action.kind === "status") await api.post(`/users/${action.u.id}/status`, { status: action.u.status === "ACTIVE" ? "INACTIVE" : "ACTIVE", reason });
      if (action.kind === "reset") await api.post(`/users/${action.u.id}/reset-password`, { temporary_password: pw, reason });
      if (action.kind === "unlock") await api.post(`/users/${action.u.id}/unlock`, { reason });
      if (action.kind === "mfa") await api.post(`/users/${action.u.id}/mfa/reset`, { reason });
      toast.success(tr("Done")); setAction(null); refresh();
    } catch (e) { toast.error(errorMessage(e)); }
  };
  return (
    <>
      <PageHeader title={tr("Users")} crumbs={[{ label: "Settings" }, { label: "Users" }]} description={tr("Accounts are never deleted. Deactivation revokes sessions immediately. You cannot change your own roles; at least one active SYSADMIN must remain (BR-AUT-001).")}
        actions={can("user.manage") && <Button onClick={() => setEdit({ roles: [] })}><Plus /> {tr("New user")}</Button>} />
      <DataTable<U> path="/users" columns={cols} refreshKey={tick} />
      <Dialog open={!!edit} onOpenChange={(o) => !o && setEdit(null)}><DialogContent wide title={edit?.id ? `Edit ${edit.username}` : "New user"} description={tr("Granting roles with sensitive permissions requires a reason and notifies the business owner.")}>
        <div className="grid gap-3 sm:grid-cols-2">
          {!edit?.id && <Field label={tr("Username")} required><Input value={edit?.username ?? ""} onChange={(e) => setEdit({ ...edit, username: e.target.value })} /></Field>}
          <Field label={tr("Display name")} required><Input value={edit?.display_name ?? ""} onChange={(e) => setEdit({ ...edit, display_name: e.target.value })} /></Field>
          <Field label={tr("Email")}><Input type="email" value={edit?.email ?? ""} onChange={(e) => setEdit({ ...edit, email: e.target.value })} /></Field>
          {!edit?.id && <Field label={tr("Temporary password")} required hint="The user must change it at first sign-in. Minimum 12 characters."><Input type="password" autoComplete="new-password" value={edit?.temporary_password ?? ""} onChange={(e) => setEdit({ ...edit, temporary_password: e.target.value })} /></Field>}
        </div>
        <div><p className="mb-2 text-sm font-medium">{tr("Roles")}</p><div className="grid gap-2 sm:grid-cols-2">{roles?.map((r) => <Label key={r.id} className="flex items-center gap-2 font-normal">
          <Checkbox checked={edit?.roles?.includes(r.code) ?? false} onCheckedChange={(v) => setEdit({ ...edit, roles: v ? [...(edit?.roles ?? []), r.code] : (edit?.roles ?? []).filter((x) => x !== r.code) })} />
          <span><b className="font-medium">{r.code}</b> <span className="text-muted-foreground">{ts(r.name)}</span></span></Label>)}</div></div>
        <Field label={tr("Reason")} hint="Required for role changes and sensitive grants"><Textarea rows={2} value={edit?.reason ?? ""} onChange={(e) => setEdit({ ...edit, reason: e.target.value })} /></Field>
        <div className="flex justify-end"><Button onClick={save}>{tr("Save")}</Button></div>
      </DialogContent></Dialog>
      <Dialog open={!!action} onOpenChange={(o) => !o && setAction(null)}><DialogContent title={action ? `${{ status: action.u.status === "ACTIVE" ? "Deactivate" : "Activate", reset: "Reset password for", unlock: "Unlock", mfa: "Reset two-step sign-in for" }[action.kind]} ${action.u.username}` : ""}>
        {action?.kind === "reset" && <><Alert tone="info">{tr("All of the user&apos;s sessions are revoked; they must change the temporary password at next sign-in.")}</Alert>
          <Field label={tr("Temporary password")} required><Input type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} /></Field></>}
        {action?.kind === "mfa" && <Alert tone="info">{tr("Use when the user has lost their authenticator. Two-step sign-in is cleared and all of their sessions end; if their role requires it they set it up again at next sign-in.")}</Alert>}
        <Field label={tr("Reason")} required><Input value={reason} onChange={(e) => setReason(e.target.value)} /></Field>
        <div className="flex justify-end"><Button disabled={reason.length < 3 || (action?.kind === "reset" && pw.length < 12)} onClick={doAction}>{tr("Confirm")}</Button></div>
      </DialogContent></Dialog>
    </>
  );
}
