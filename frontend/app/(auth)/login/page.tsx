"use client";
import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Loader2, LockKeyhole } from "lucide-react";
import { api, errorMessage } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Card, Input } from "@/components/ui/primitives";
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
      <Field label="Username" error={errors.username?.message} htmlFor="username">
        <Input id="username" autoComplete="username" autoFocus aria-invalid={!!errors.username} {...register("username")} /></Field>
      <Field label="Password" error={errors.password?.message} htmlFor="password">
        <Input id="password" type="password" autoComplete="current-password" aria-invalid={!!errors.password} {...register("password")} /></Field>
      <Button className="w-full" disabled={isSubmitting}>{isSubmitting && <Loader2 className="animate-spin" />} Sign in</Button>
    </form>
  );
}

export default function LoginPage() {
  return (
    <div className="grid min-h-screen place-items-center bg-[radial-gradient(ellipse_at_top,var(--accent),var(--background))] p-4">
      <Card className="w-full max-w-sm p-7 shadow-md">
        <div className="mb-6 flex items-center gap-3">
          <div className="grid size-10 place-items-center rounded-lg bg-primary text-primary-foreground"><LockKeyhole className="size-5" /></div>
          <div><h1 className="text-lg font-semibold">Pawn Shop Management</h1><p className="text-xs text-muted-foreground">Staff sign-in</p></div>
        </div>
        <Suspense><LoginForm /></Suspense>
        <p className="mt-6 text-center text-[11px] text-muted-foreground">Authorised staff only. Sign-in activity is audited.</p>
      </Card>
    </div>
  );
}
