"use client";
import { t as tr } from "@/lib/i18n";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Loader2 } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage, fieldErrors } from "@/lib/api";
import { useSession } from "@/lib/session";
import { Button } from "@/components/ui/button";
import { Alert, Card, Input } from "@/components/ui/primitives";
import { Field } from "@/components/common";

const schema = z.object({
  current_password: z.string().min(1, "Required"),
  new_password: z.string().min(12, "At least 12 characters"),
  confirm: z.string(),
}).refine((v) => v.new_password === v.confirm, { path: ["confirm"], message: "Passwords do not match" });

export default function PasswordPage() {
  const { me, loading, refresh, logout } = useSession();
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const { register, handleSubmit, setError: setFieldError, formState: { errors, isSubmitting } } = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) });
  useEffect(() => { if (!loading && !me) router.replace("/login"); }, [loading, me, router]);
  const onSubmit = handleSubmit(async (v) => {
    setError(null);
    try {
      await api.post("/auth/password/change", { current_password: v.current_password, new_password: v.new_password });
      toast.success(tr("Password changed. Other sessions were signed out."));
      await refresh();
      router.replace("/");
    } catch (e) {
      const fe = fieldErrors(e);
      Object.entries(fe).forEach(([k, m]) => setFieldError(k as "new_password", { message: m }));
      setError(errorMessage(e));
    }
  });
  return (
    <div className="grid min-h-screen place-items-center p-4">
      <Card className="w-full max-w-md p-7">
        <h1 className="text-lg font-semibold">{tr("Change password")}</h1>
        {me?.must_change_password && <Alert tone="warning" className="mt-3" title={tr("Temporary password")}>{tr("You must set a new password before continuing.")}</Alert>}
        <form onSubmit={onSubmit} className="mt-5 space-y-4" noValidate>
          {error && <Alert tone="danger">{error}</Alert>}
          <Field label={tr("Current password")} error={errors.current_password?.message}><Input type="password" autoComplete="current-password" {...register("current_password")} /></Field>
          <Field label={tr("New password")} hint={tr("Minimum 12 characters; common passwords are rejected.")} error={errors.new_password?.message}>
            <Input type="password" autoComplete="new-password" {...register("new_password")} /></Field>
          <Field label={tr("Confirm new password")} error={errors.confirm?.message}><Input type="password" autoComplete="new-password" {...register("confirm")} /></Field>
          <div className="flex justify-between gap-2">
            <Button type="button" variant="ghost" onClick={() => (me?.must_change_password ? logout() : router.back())}>{me?.must_change_password ? "Sign out" : "Cancel"}</Button>
            <Button disabled={isSubmitting}>{isSubmitting && <Loader2 className="animate-spin" />} {tr("Change password")}</Button>
          </div>
        </form>
      </Card>
    </div>
  );
}
