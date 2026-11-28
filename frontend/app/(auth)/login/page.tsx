"use client";
import { Suspense, useState } from "react";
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

const schema = z.object({ username: z.string().min(1, "Enter your username"), password: z.string().min(1, "Enter your password") });

function LoginForm() {
  const { refresh } = useSession();
  const router = useRouter();
  const next = useSearchParams().get("next") || "/";
  const [error, setError] = useState<string | null>(null);
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) });
  const onSubmit = handleSubmit(async (v) => {
    setError(null);
    try {
      const me = await api.post<{ must_change_password: boolean }>("/auth/login", v);
      await refresh();
      router.replace(me.must_change_password ? "/account/password" : next.startsWith("/") ? next : "/");
    } catch (e) { setError(errorMessage(e)); }
  });
  return (
    <form onSubmit={onSubmit} className="space-y-4" noValidate>
      {error && <Alert tone="danger">{error}</Alert>}
      <Field label="Username" error={errors.username?.message}><Input className="h-10" autoComplete="username" autoFocus aria-invalid={!!errors.username} {...register("username")} /></Field>
      <Field label="Password" error={errors.password?.message}><Input className="h-10" type="password" autoComplete="current-password" aria-invalid={!!errors.password} {...register("password")} /></Field>
      <Button className="h-10 w-full" disabled={isSubmitting}>{isSubmitting ? <Loader2 className="animate-spin" /> : <LockKeyhole />} Sign in</Button>
    </form>
  );
}

const FEATURES = [
  { icon: Calculator, title: "Exact, explainable calculations", text: "Every quote, receipt and report comes from one decimal engine." },
  { icon: Vault, title: "Item-level custody", text: "Intake, movements, counts and controlled release." },
  { icon: ShieldCheck, title: "Segregation of duties", text: "Approvals by a second person; an immutable audit trail." },
  { icon: ScrollText, title: "Contracts, tickets and receipts", text: "Numbered PDF documents for every posting." },
];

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
          <div><p className="font-semibold tracking-tight">PSMS</p><p className="text-xs text-white/60">Pawn Shop Management System</p></div>
        </div>
        <div className="relative mt-auto max-w-lg">
          <h2 className="text-3xl leading-tight font-semibold tracking-tight">Run the counter, the vault and the books from one place.</h2>
          <ul className="mt-8 grid gap-5">{FEATURES.map((f) => (
            <li key={f.title} className="flex gap-3"><span className="grid size-9 shrink-0 place-items-center rounded-lg bg-white/10 ring-1 ring-white/15"><f.icon className="size-4" /></span>
              <span><span className="block text-sm font-medium">{f.title}</span><span className="block text-sm text-white/65">{f.text}</span></span></li>))}</ul>
        </div>
        <p className="relative mt-12 text-xs text-white/45">Based on PSMS-SRS-001 v0.9 · business policies pending owner approval</p>
      </aside>
      <main className="flex items-center justify-center p-6 sm:p-12">
        <div className="w-full max-w-sm">
          <div className="mb-8 lg:hidden"><p className="text-lg font-semibold">PSMS</p><p className="text-sm text-muted-foreground">Pawn Shop Management System</p></div>
          <h1 className="text-2xl font-semibold tracking-tight">Welcome back</h1>
          <p className="mt-1 mb-7 text-sm text-muted-foreground">Sign in with your staff account to continue.</p>
          <Suspense><LoginForm /></Suspense>
          <p className="mt-8 border-t pt-4 text-xs text-muted-foreground">Authorised staff only. Sign-in activity, failed attempts and lockouts are audited.</p>
        </div>
      </main>
    </div>
  );
}
