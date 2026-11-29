"use client";
import { t as tr, ts } from "@/lib/i18n";
import { useMemo, useState } from "react";
import { Plus } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge, Card, Checkbox, Dialog, DialogContent, Input, NativeSelect, Textarea } from "@/components/ui/primitives";
import { ErrorState, Field, PageHeader, Section, useApi } from "@/components/common";

interface Role { id: string; code: string; name: string; description: string | null; is_system: boolean; permissions: { code: string; max_amount: string | null }[]; user_count: number }
interface Perm { id: string; code: string; module: string; description: string; is_sensitive: boolean }

export default function Roles() {
  const { can, me } = useSession();
  const { data: roles, error, reload } = useApi<Role[]>("/roles");
  const { data: perms } = useApi<Perm[]>("/permissions");
  const [sel, setSel] = useState<string | null>(null);
  const [draft, setDraft] = useState<Record<string, string | null> | null>(null);
  const [reason, setReason] = useState("");
  const [create, setCreate] = useState<{ code: string; name: string; copy_from: string; reason: string } | null>(null);
  const role = roles?.find((r) => r.id === sel) ?? roles?.[0];
  const modules = useMemo(() => Array.from(new Set(perms?.map((p) => p.module) ?? [])), [perms]);
  const editable = can("role.manage") && role && !me?.roles.includes(role.code);
  const current: Record<string, string | null> = draft ?? Object.fromEntries(role?.permissions.map((p) => [p.code, p.max_amount]) ?? []);
  if (error) return <ErrorState error={error} retry={reload} />;
  return (
    <>
      <PageHeader title={tr("Roles and permissions")} crumbs={[{ label: "Settings" }, { label: "Roles & permissions" }]}
        description={tr("Default assignments follow SRS Appendix A and are proposals pending business-owner confirmation (OQ-16). Amount bands limit approvals by value.")}
        actions={can("role.manage") && <Button onClick={() => setCreate({ code: "", name: "", copy_from: "", reason: "" })}><Plus /> {tr("New role")}</Button>} />
      <div className="grid gap-4 xl:grid-cols-4">
        <Card className="h-fit p-2"><ul>{roles?.map((r) => <li key={r.id}><button onClick={() => { setSel(r.id); setDraft(null); }}
          className={cn("w-full cursor-pointer rounded-md px-3 py-2 text-left text-sm hover:bg-accent", role?.id === r.id && "bg-accent font-medium")}>{r.code}
          <span className="block text-xs text-muted-foreground">{ts(r.name)} · {tr("{n} user(s)", { n: r.user_count })}</span></button></li>)}</ul></Card>
        {role && perms && <Section title={`${role.code} — ${ts(role.name)}`} className="xl:col-span-3" description={editable ? "Changes require a reason; reducing permissions revokes holders' sessions." : me?.roles.includes(role.code) ? "You cannot change a role you hold (BR-AUT-001)." : "Read only."}
          actions={editable && draft && <div className="flex items-center gap-2"><Input className="w-64" placeholder={tr("Reason for change")} value={reason} onChange={(e) => setReason(e.target.value)} />
            <Button disabled={reason.length < 3} onClick={async () => {
              try { await api.put(`/roles/${role.id}/permissions`, { permissions: Object.entries(draft).map(([code, max_amount]) => ({ code, max_amount })), reason }); toast.success(tr("Permissions updated")); setDraft(null); setReason(""); reload(); }
              catch (e) { toast.error(errorMessage(e)); } }}>{tr("Save")}</Button></div>}>
          <div className="space-y-4">{modules.map((m) => <div key={m}><p className="mb-1.5 text-xs font-semibold tracking-wide text-muted-foreground uppercase">{m}</p>
            <div className="grid gap-1.5 md:grid-cols-2">{perms.filter((p) => p.module === m).map((p) => {
              const on = p.code in current;
              return <div key={p.code} className="flex items-center gap-2 rounded-md border px-2.5 py-1.5 text-sm">
                <Checkbox disabled={!editable} checked={on} onCheckedChange={(v) => { const d = { ...current }; if (v) d[p.code] = null; else delete d[p.code]; setDraft(d); }} aria-label={p.code} />
                <span className="min-w-0 flex-1"><span className="font-mono text-xs">{p.code}</span>{p.is_sensitive && <Badge tone="warning" className="ml-1">{tr("Sensitive")}</Badge>}
                  <span className="block truncate text-xs text-muted-foreground">{ts(p.description)}</span></span>
                {on && p.code.endsWith(".approve") && <Input disabled={!editable} className="h-7 w-24 text-right text-xs" placeholder={tr("No limit")} value={current[p.code] ?? ""} aria-label={tr("Amount band")}
                  onChange={(e) => setDraft({ ...current, [p.code]: e.target.value.replace(/[^\d.]/g, "") || null })} />}
              </div>; })}</div></div>)}</div>
        </Section>}
      </div>
      <Dialog open={!!create} onOpenChange={(o) => !o && setCreate(null)}><DialogContent title={tr("New role")} description={tr("Optionally copy permissions from a template role.")}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label={tr("Code")} required><Input value={create?.code ?? ""} onChange={(e) => setCreate({ ...create!, code: e.target.value.toUpperCase() })} /></Field>
          <Field label={tr("Name")} required><Input value={create?.name ?? ""} onChange={(e) => setCreate({ ...create!, name: e.target.value })} /></Field>
          <Field label={tr("Copy from")}><NativeSelect value={create?.copy_from ?? ""} onChange={(e) => setCreate({ ...create!, copy_from: e.target.value })}><option value="">{tr("None")}</option>{roles?.map((r) => <option key={r.id} value={r.code}>{r.code}</option>)}</NativeSelect></Field>
        </div>
        <Field label={tr("Reason")} required><Textarea value={create?.reason ?? ""} onChange={(e) => setCreate({ ...create!, reason: e.target.value })} /></Field>
        <div className="flex justify-end"><Button onClick={async () => { try { await api.post("/roles", { code: create!.code, name: create!.name, copy_from: create!.copy_from || null, reason: create!.reason }); setCreate(null); reload(); } catch (e) { toast.error(errorMessage(e)); } }}>{tr("Create")}</Button></div>
      </DialogContent></Dialog>
    </>
  );
}
