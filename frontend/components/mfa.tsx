"use client";
/** Two-step sign-in pieces (FR-AUTH-010): authenticator setup key and one-time recovery codes. */
import { useState } from "react";
import { Copy, Download, KeyRound } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Alert, Input } from "@/components/ui/primitives";
import { Field } from "@/components/common";

export interface MfaSetup { secret: string; otpauth_uri: string }

export function SetupKey({ setup }: { setup: MfaSetup }) {
  return (
    <div className="space-y-2 text-sm">
      <p>In your authenticator app (Google Authenticator, Microsoft Authenticator, Authy, 1Password…) choose <b>Add account → Enter a setup key</b>, type this key and choose <b>time-based</b>:</p>
      <div className="flex items-center gap-2 rounded-md border bg-muted/50 px-3 py-2">
        <KeyRound className="size-4 shrink-0 text-muted-foreground" />
        <code className="flex-1 font-mono text-sm tracking-wider break-all select-all">{setup.secret}</code>
        <Button type="button" size="sm" variant="ghost" aria-label="Copy setup key" onClick={() => { navigator.clipboard?.writeText(setup.secret.replace(/ /g, "")); toast.success("Setup key copied"); }}><Copy /></Button>
      </div>
      <p className="text-xs text-muted-foreground">On a phone with the app installed you can also <a className="text-primary underline" href={setup.otpauth_uri}>open the setup link</a>. Never share this key.</p>
    </div>
  );
}

export function CodeInput({ value, onChange, autoFocus }: { value: string; onChange: (v: string) => void; autoFocus?: boolean }) {
  return <Field label="6-digit code"><Input className="h-10 text-center font-mono text-lg tracking-[0.4em]" inputMode="numeric" autoComplete="one-time-code" maxLength={6} autoFocus={autoFocus}
    value={value} onChange={(e) => onChange(e.target.value.replace(/\D/g, "").slice(0, 6))} /></Field>;
}

export function RecoveryCodes({ codes, onDone, doneLabel = "I have saved these codes" }: { codes: string[]; onDone: () => void; doneLabel?: string }) {
  const [saved, setSaved] = useState(false);
  const text = `PSMS recovery codes — each works once\n\n${codes.join("\n")}\n`;
  return (
    <div className="space-y-3">
      <Alert tone="warning" title="Save your recovery codes now">If you lose your phone, each code lets you sign in once. They are shown only this time and are stored only as hashes.</Alert>
      <ol className="grid grid-cols-2 gap-1.5 rounded-md border bg-muted/40 p-3 font-mono text-sm">{codes.map((c) => <li key={c} className="select-all">{c}</li>)}</ol>
      <div className="flex gap-2">
        <Button type="button" variant="outline" size="sm" onClick={() => { navigator.clipboard?.writeText(text); setSaved(true); toast.success("Codes copied"); }}><Copy /> Copy</Button>
        <Button type="button" variant="outline" size="sm" onClick={() => { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], { type: "text/plain" })); a.download = "psms-recovery-codes.txt"; a.click(); setSaved(true); }}><Download /> Download</Button>
      </div>
      <Button type="button" className="w-full" disabled={!saved} onClick={onDone}>{doneLabel}</Button>
    </div>
  );
}
