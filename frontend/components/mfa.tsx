"use client";
/** Two-step sign-in pieces (FR-AUTH-010): authenticator setup key and one-time recovery codes. */
import { t as tr } from "@/lib/i18n";
import { useState } from "react";
import { Copy, Download, KeyRound } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Alert, Input } from "@/components/ui/primitives";
import { Field } from "@/components/common";

export interface MfaSetup { secret: string; otpauth_uri: string; qr_svg?: string | null }

export function SetupKey({ setup }: { setup: MfaSetup }) {
  return (
    <div className="space-y-2 text-sm">
      {setup.qr_svg && <div className="flex flex-col items-center gap-1 py-1">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={setup.qr_svg} alt={tr("QR code for your authenticator app")} className="size-44 rounded-md border bg-white p-1" />
        <p className="text-xs text-muted-foreground">{tr("Scan this code with your authenticator app, or type the key below.")}</p></div>}
      <p>{tr("In your authenticator app (Google Authenticator, Microsoft Authenticator, Authy, 1Password…) choose")} <b>{tr("Add account → Enter a setup key")}</b>{tr(", type this key and choose")} <b>{tr("time-based")}</b>:</p>
      <div className="flex items-center gap-2 rounded-md border bg-muted/50 px-3 py-2">
        <KeyRound className="size-4 shrink-0 text-muted-foreground" />
        <code className="flex-1 font-mono text-sm tracking-wider break-all select-all">{setup.secret}</code>
        <Button type="button" size="sm" variant="ghost" aria-label={tr("Copy setup key")} onClick={() => { navigator.clipboard?.writeText(setup.secret.replace(/ /g, "")); toast.success(tr("Setup key copied")); }}><Copy /></Button>
      </div>
      <p className="text-xs text-muted-foreground">{tr("On a phone with the app installed you can also")} <a className="text-primary underline" href={setup.otpauth_uri}>{tr("open the setup link")}</a>{tr(". Never share this key.")}</p>
    </div>
  );
}

export function CodeInput({ value, onChange, autoFocus }: { value: string; onChange: (v: string) => void; autoFocus?: boolean }) {
  return <Field label={tr("6-digit code")}><Input className="h-10 text-center font-mono text-lg tracking-[0.4em]" inputMode="numeric" autoComplete="one-time-code" maxLength={6} autoFocus={autoFocus}
    value={value} onChange={(e) => onChange(e.target.value.replace(/\D/g, "").slice(0, 6))} /></Field>;
}

export function RecoveryCodes({ codes, onDone, doneLabel = "I have saved these codes" }: { codes: string[]; onDone: () => void; doneLabel?: string }) {
  const [saved, setSaved] = useState(false);
  const text = `PSMS recovery codes — each works once\n\n${codes.join("\n")}\n`;
  return (
    <div className="space-y-3">
      <Alert tone="warning" title={tr("Save your recovery codes now")}>{tr("If you lose your phone, each code lets you sign in once. They are shown only this time and are stored only as hashes.")}</Alert>
      <ol className="grid grid-cols-2 gap-1.5 rounded-md border bg-muted/40 p-3 font-mono text-sm">{codes.map((c) => <li key={c} className="select-all">{c}</li>)}</ol>
      <div className="flex gap-2">
        <Button type="button" variant="outline" size="sm" onClick={() => { navigator.clipboard?.writeText(text); setSaved(true); toast.success(tr("Codes copied")); }}><Copy /> {tr("Copy")}</Button>
        <Button type="button" variant="outline" size="sm" onClick={() => { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], { type: "text/plain" })); a.download = "psms-recovery-codes.txt"; a.click(); setSaved(true); }}><Download /> {tr("Download")}</Button>
      </div>
      <Button type="button" className="w-full" disabled={!saved} onClick={onDone}>{tr(doneLabel)}</Button>
    </div>
  );
}
