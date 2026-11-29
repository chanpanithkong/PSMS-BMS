"use client";
/** FR-AUTH-004: ask for a single-use reset link by email. The answer is the same whether or not the account exists. */
import { useEffect, useState } from "react";
import { Loader2, Mail } from "lucide-react";
import { t as tr } from "@/lib/i18n";
import { api, errorMessage } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Alert, Input } from "@/components/ui/primitives";
import { Field } from "@/components/common";
import { AuthCard } from "@/components/auth-card";

export default function ForgotPassword() {
  const [available, setAvailable] = useState<{ available: boolean; link_minutes: number } | null>(null);
  const [identifier, setIdentifier] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.get<{ available: boolean; link_minutes: number }>("/auth/password-reset").then(setAvailable).catch(() => setAvailable({ available: false, link_minutes: 30 })); }, []);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setError(null);
    try { await api.post("/auth/password-reset/request", { identifier: identifier.trim() }); setDone(true); }
    catch (err) { setError(errorMessage(err)); } finally { setBusy(false); }
  };
  return (
    <AuthCard title="Forgot your password?" description="Enter your username or the email address on your staff account. We will email you a link to choose a new password.">
      {available && !available.available ? <Alert tone="info" title={tr("Self-service reset is not available")}>{tr("Ask your system administrator to give you a temporary password.")}</Alert>
        : done ? <Alert tone="success" title={tr("Check your email")}>{tr("If the account has an email address, a reset link is on its way. It works once and expires in {n} minutes.", { n: available?.link_minutes ?? 30 })}</Alert>
        : <form onSubmit={submit} className="space-y-4" noValidate>
          {error && <Alert tone="danger">{error}</Alert>}
          <Field label={tr("Username or email")}><Input className="h-10" autoFocus autoComplete="username" value={identifier} onChange={(e) => setIdentifier(e.target.value)} /></Field>
          <Button className="h-10 w-full" disabled={busy || !identifier.trim() || !available}>{busy ? <Loader2 className="animate-spin" /> : <Mail />} {tr("Send reset link")}</Button>
        </form>}
    </AuthCard>
  );
}
