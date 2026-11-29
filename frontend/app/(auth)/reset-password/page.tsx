"use client";
/** FR-AUTH-004: choose a new password from an emailed single-use link; every other session is signed out. */
import { Suspense, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { KeyRound, Loader2 } from "lucide-react";
import { t as tr } from "@/lib/i18n";
import { api, errorMessage, fieldErrors } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Alert, Input } from "@/components/ui/primitives";
import { Field } from "@/components/common";
import { AuthCard } from "@/components/auth-card";

function ResetForm() {
  const token = useSearchParams().get("token") ?? "";
  const [pw, setPw] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fields, setFields] = useState<Record<string, string>>({});
  if (!token) return <Alert tone="danger" title={tr("This reset link is incomplete")}><Link href="/forgot-password" className="underline">{tr("Ask for a new link")}</Link></Alert>;
  if (done) return <Alert tone="success" title={tr("Password changed")}>{tr("You can now sign in with your new password. You were signed out on every other device.")} <Link href="/login" className="underline">{tr("Sign in")}</Link></Alert>;
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setError(null); setFields({});
    try { await api.post("/auth/password-reset/confirm", { token, new_password: pw }); setDone(true); }
    catch (err) { setError(errorMessage(err)); setFields(fieldErrors(err)); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      {error && <Alert tone="danger">{error}{/expired|invalid|already used/i.test(error) || /ផុតកំណត់/.test(error) ? <> <Link href="/forgot-password" className="underline">{tr("Ask for a new link")}</Link></> : null}</Alert>}
      <Field label={tr("New password")} error={fields.new_password} hint={tr("Minimum 12 characters; common passwords are rejected.")}>
        <Input className="h-10" type="password" autoComplete="new-password" autoFocus value={pw} onChange={(e) => setPw(e.target.value)} /></Field>
      <Field label={tr("Confirm new password")} error={confirm && confirm !== pw ? tr("The passwords do not match") : undefined}>
        <Input className="h-10" type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} /></Field>
      <Button className="h-10 w-full" disabled={busy || !pw || pw !== confirm}>{busy ? <Loader2 className="animate-spin" /> : <KeyRound />} {tr("Set new password")}</Button>
    </form>
  );
}

export default function ResetPassword() {
  return <AuthCard title="Choose a new password" description="The link works once and expires shortly after it was sent."><Suspense><ResetForm /></Suspense></AuthCard>;
}
