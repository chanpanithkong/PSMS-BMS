"use client";
/** My profile: the signed-in user's own name, email and language; username, roles and branch are set by the administrator. */
import { useState } from "react";
import Link from "next/link";
import { KeyRound, Mail, MonitorSmartphone, Save, ShieldCheck, UserRound } from "lucide-react";
import { toast } from "sonner";
import { localName, t as tr } from "@/lib/i18n";
import { api, errorMessage, fieldErrors } from "@/lib/api";
import { ROLE_LABEL } from "@/lib/nav";
import { useSession } from "@/lib/session";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge, Card, Input } from "@/components/ui/primitives";
import { DL, Field, PageHeader, Section } from "@/components/common";

export default function Profile() {
  const { me, refresh, lang, setLang } = useSession();
  const [f, setF] = useState({ display_name: me?.display_name ?? "", email: me?.email ?? "" });
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  if (!me) return null;
  const dirty = f.display_name.trim() !== me.display_name || (f.email.trim() || "") !== (me.email ?? "");
  const initials = me.display_name.split(/\s+/).map((p) => p[0]).join("").slice(0, 2).toUpperCase();
  const save = async () => {
    setBusy(true); setErrors({});
    try { await api.patch("/auth/me", { display_name: f.display_name.trim(), email: f.email.trim() }); await refresh(); toast.success(tr("Profile saved")); }
    catch (e) { setErrors(fieldErrors(e)); toast.error(errorMessage(e)); } finally { setBusy(false); }
  };
  return (
    <>
      <PageHeader title={tr("My profile")} icon={UserRound} description={tr("Your name and email as shown to colleagues and on records you create. Your username, roles and branch are managed by the system administrator.")} />
      <div className="grid gap-4 xl:grid-cols-3">
        <Card className="flex flex-col items-center gap-3 p-6 text-center">
          <span className="grid size-20 place-items-center rounded-full bg-gradient-to-br from-primary to-primary/70 text-2xl font-semibold text-primary-foreground">{initials}</span>
          <div><p className="text-lg font-semibold">{me.display_name}</p><p className="text-sm text-muted-foreground">@{me.username}</p></div>
          <div className="flex flex-wrap justify-center gap-1.5">{me.roles.map((r) => <Badge key={r} tone="primary"><ShieldCheck className="size-3" />{tr(ROLE_LABEL[r] ?? r)}</Badge>)}</div>
          <DL cols={1} items={[["Branch", `${localName(me.branch.name, me.branch.name_km)} (${me.branch.code})`], ["Business date", me.business_date]]} />
        </Card>
        <Section title={tr("Personal details")} className="xl:col-span-2">
          <div className="grid max-w-xl gap-4">
            <Field label={tr("Display name")} error={errors.display_name} required><Input value={f.display_name} onChange={(e) => setF({ ...f, display_name: e.target.value })} /></Field>
            <Field label={tr("Email")} error={errors.email} hint={tr("Used to send you password-reset links. Leave empty if you have none.")}>
              <div className="relative"><Mail className="absolute top-2.5 left-3 size-4 text-muted-foreground" /><Input className="pl-9" type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></div></Field>
            <Field label={tr("Interface language")}>
              <div className="flex gap-2">{(["en", "km"] as const).map((l) => (
                <button key={l} type="button" aria-pressed={lang === l} onClick={() => setLang(l)}
                  className={cn("h-9 cursor-pointer rounded-lg border px-4 text-sm font-medium transition-colors", lang === l ? "border-primary bg-primary/10 text-primary" : "text-muted-foreground hover:bg-accent")}>
                  {l === "en" ? "English" : <span lang="km">ខ្មែរ</span>}</button>))}</div></Field>
            <div><Button disabled={busy || !dirty || f.display_name.trim().length < 2} onClick={save}><Save /> {tr("Save changes")}</Button></div>
          </div>
        </Section>
        <Section title={tr("Security")} className="xl:col-span-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <Link href="/account/password" className="flex items-center gap-3 rounded-lg border p-4 hover:bg-accent/50"><KeyRound className="size-5 text-primary" />
              <span><span className="block font-medium">{tr("Change password")}</span><span className="block text-xs text-muted-foreground">{tr("Signs you out on your other devices.")}</span></span></Link>
            <Link href="/sessions" className="flex items-center gap-3 rounded-lg border p-4 hover:bg-accent/50"><MonitorSmartphone className="size-5 text-primary" />
              <span><span className="block font-medium">{tr("Sign-in security")}</span><span className="block text-xs text-muted-foreground">{tr("Two-step sign-in and the devices you are signed in on.")}</span></span></Link>
          </div>
        </Section>
      </div>
    </>
  );
}
