"use client";
import { t as tr } from "@/lib/i18n";
import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Calculator, Loader2, LockKeyhole, ScrollText, ShieldCheck, Vault } from "lucide-react";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Input } from "@/components/ui/primitives";
import { Field } from "@/components/common";
import { CodeInput, type MfaSetup, RecoveryCodes, SetupKey } from "@/components/mfa";

const schema = z.object({ username: z.string().min(1, "Enter your username"), password: z.string().min(1, "Enter your password") });

function LoginForm() {
  const { refresh } = useSession();
  const router = useRouter();
  const next = useSearchParams().get("next") || "/";
  const [error, setError] = useState<string | null>(null);
  const [step, setStep] = useState<{ kind: "verify" | "enrol"; challenge: string; setup?: MfaSetup } | null>(null);
  const [code, setCode] = useState("");
  const [useRecovery, setUseRecovery] = useState(false);
  const [busy, setBusy] = useState(false);
  const [codes, setCodes] = useState<{ list: string[]; mustChange: boolean } | null>(null);
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) });
  const [resetAvailable, setResetAvailable] = useState(false);
  useEffect(() => { api.get<{ available: boolean }>("/auth/password-reset").then((r) => setResetAvailable(r.available)).catch(() => undefined); }, []);
  const finish = async (mustChange: boolean) => { await refresh(); router.replace(mustChange ? "/account/password" : next.startsWith("/") ? next : "/"); };
  const onSubmit = handleSubmit(async (v) => {
    setError(null);
    try {
      const r = await api.post<{ must_change_password?: boolean; mfa_required?: boolean; mfa_enrolment_required?: boolean; challenge?: string; setup?: MfaSetup }>("/auth/login", v);
      if (r.mfa_required || r.mfa_enrolment_required) { setCode(""); setUseRecovery(false); setStep({ kind: r.mfa_required ? "verify" : "enrol", challenge: r.challenge!, setup: r.setup }); return; }
      await finish(!!r.must_change_password);
    } catch (e) { setError(errorMessage(e)); }
  });
  const second = async (ev: React.FormEvent) => {
    ev.preventDefault();
    if (!step) return;
    setBusy(true); setError(null);
    try {
      const r = await api.post<{ must_change_password: boolean; recovery_codes?: string[] }>("/auth/login/mfa", { challenge: step.challenge, ...(useRecovery ? { recovery_code: code } : { code }) });
      if (r.recovery_codes) setCodes({ list: r.recovery_codes, mustChange: r.must_change_password }); else await finish(r.must_change_password);
    } catch (e) { setError(errorMessage(e)); setCode(""); } finally { setBusy(false); }
  };
  if (codes) return <RecoveryCodes codes={codes.list} onDone={() => finish(codes.mustChange)} doneLabel={tr("Saved — continue")} />;
  if (step) return (
    <form onSubmit={second} className="space-y-4" noValidate>
      {error && <Alert tone="danger">{error}</Alert>}
      {step.kind === "enrol" && step.setup ? <><Alert tone="info" title={tr("Two-step sign-in is required for your role")}>{tr("Set up an authenticator app now, then enter the code it shows.")}</Alert><SetupKey setup={step.setup} /></>
        : <p className="text-sm text-muted-foreground">{useRecovery ? tr("Enter one of your recovery codes. Each code works once.") : tr("Enter the 6-digit code from your authenticator app.")}</p>}
      {useRecovery ? <Field label={tr("Recovery code")}><Input className="h-10 font-mono uppercase" autoFocus value={code} onChange={(e) => setCode(e.target.value)} placeholder="XXXX-XXXX-XXXX" /></Field>
        : <CodeInput value={code} onChange={setCode} autoFocus />}
      <Button className="h-10 w-full" disabled={busy || (useRecovery ? code.trim().length < 12 : code.length !== 6)}>{busy ? <Loader2 className="animate-spin" /> : <ShieldCheck />} {step.kind === "enrol" ? tr("Turn on and sign in") : tr("Verify")}</Button>
      <div className="flex justify-between text-xs">
        <button type="button" className="cursor-pointer text-muted-foreground hover:text-foreground" onClick={() => { setStep(null); setError(null); }}>{tr("← Back")}</button>
        {step.kind === "verify" && <button type="button" className="cursor-pointer text-primary hover:underline" onClick={() => { setUseRecovery(!useRecovery); setCode(""); }}>{useRecovery ? tr("Use authenticator code") : tr("Use a recovery code")}</button>}
      </div>
    </form>
  );
  return (
    <form onSubmit={onSubmit} className="space-y-4" noValidate>
      {error && <Alert tone="danger">{error}</Alert>}
      <Field label={tr("Username")} error={errors.username?.message}><Input className="h-10" autoComplete="username" autoFocus aria-invalid={!!errors.username} {...register("username")} /></Field>
      <Field label={tr("Password")} error={errors.password?.message}><Input className="h-10" type="password" autoComplete="current-password" aria-invalid={!!errors.password} {...register("password")} /></Field>
      <Button className="h-10 w-full" disabled={isSubmitting}>{isSubmitting ? <Loader2 className="animate-spin" /> : <LockKeyhole />} {tr("Sign in")}</Button>
      {resetAvailable && <p className="text-center text-xs"><Link href="/forgot-password" className="text-primary hover:underline">{tr("Forgot password?")}</Link></p>}
    </form>
  );
}

const FEATURES = [
  { icon: Calculator, title: "Exact, explainable calculations", text: "Every quote, receipt and report comes from one decimal engine." },
  { icon: Vault, title: "Item-level custody", text: "Intake, movements, counts and controlled release." },
  { icon: ShieldCheck, title: "Segregation of duties", text: "Approvals by a second person; an immutable audit trail." },
  { icon: ScrollText, title: "Contracts, tickets and receipts", text: "Numbered PDF documents for every posting." },
];

function LanguageToggle() {
  const { lang, setLang } = useSession();
  return <div className="mb-6 flex justify-end gap-1 text-xs">
    {(["en", "km"] as const).map((l) => <button key={l} type="button" onClick={() => setLang(l)} aria-pressed={lang === l}
      className={`cursor-pointer rounded-full border px-3 py-1 ${lang === l ? "border-primary bg-primary/10 text-primary" : "text-muted-foreground hover:text-foreground"}`}>{l === "en" ? "English" : "ខ្មែរ"}</button>)}</div>;
}

export default function LoginPage() {
  return (
    <div className="grid min-h-screen bg-background lg:grid-cols-[1.1fr_1fr]">
      <aside className="relative hidden overflow-hidden bg-[linear-gradient(150deg,oklch(0.3_0.06_175),oklch(0.22_0.045_195))] p-12 text-white lg:flex lg:flex-col">
        <div aria-hidden className="absolute -top-24 -left-24 size-96 rounded-full bg-[oklch(0.6_0.12_165)] opacity-25 blur-3xl" />
        <div aria-hidden className="absolute -right-20 bottom-0 size-80 rounded-full bg-[oklch(0.75_0.13_80)] opacity-20 blur-3xl" />
        <div aria-hidden className="absolute inset-0 bg-[radial-gradient(circle_at_1px_1px,rgb(255_255_255/0.06)_1px,transparent_0)] [background-size:22px_22px]" />
        <div className="relative flex items-center gap-3">
          <span className="relative grid size-10 place-items-center rounded-xl bg-white/12 ring-1 ring-white/20 backdrop-blur">
            <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden><path d="M12 2 3 7v2h18V7z" /><path d="M5 10v8M9.5 10v8M14.5 10v8M19 10v8M3 21h18" /></svg>
            <span className="absolute -right-0.5 -bottom-0.5 size-3 rounded-full border-2 border-[oklch(0.28_0.055_180)] bg-[oklch(0.78_0.13_80)]" />
          </span>
          <div><p className="font-semibold tracking-tight">PSMS</p><p className="text-xs text-white/60">{tr("Pawn Shop Management System")}</p></div>
        </div>
        <div className="relative mt-auto max-w-lg">
          <h2 className="text-3xl leading-tight font-semibold tracking-tight">{tr("Run the counter, the vault and the books from one place.")}</h2>
          <ul className="mt-8 grid gap-5">{FEATURES.map((f) => (
            <li key={f.title} className="flex gap-3"><span className="grid size-9 shrink-0 place-items-center rounded-lg bg-white/10 ring-1 ring-white/15"><f.icon className="size-4" /></span>
              <span><span className="block text-sm font-medium">{tr(f.title)}</span><span className="block text-sm text-white/65">{tr(f.text)}</span></span></li>))}</ul>
        </div>
        <p className="relative mt-12 text-xs text-white/45">{tr("Based on PSMS-SRS-001 v0.9 · business policies pending owner approval")}</p>
      </aside>
      <main className="flex items-center justify-center p-6 sm:p-12">
        <div className="w-full max-w-sm">
          <LanguageToggle />
          <div className="mb-8 lg:hidden"><p className="text-lg font-semibold">PSMS</p><p className="text-sm text-muted-foreground">{tr("Pawn Shop Management System")}</p></div>
          <h1 className="text-2xl font-semibold tracking-tight">{tr("Welcome back")}</h1>
          <p className="mt-1 mb-7 text-sm text-muted-foreground">{tr("Sign in with your staff account to continue.")}</p>
          <Suspense><LoginForm /></Suspense>
          <p className="mt-8 border-t pt-4 text-xs text-muted-foreground">{tr("Authorised staff only. Sign-in activity, failed attempts and lockouts are audited.")}</p>
        </div>
      </main>
    </div>
  );
}
