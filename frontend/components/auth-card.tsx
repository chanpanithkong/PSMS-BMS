"use client";
/** Small centred card for the signed-out account pages (forgot / reset password), with the language switch. */
import Link from "next/link";
import { t as tr } from "@/lib/i18n";
import { useSession } from "@/lib/session";

export function AuthCard({ title, description, children }: { title: string; description?: string; children: React.ReactNode }) {
  const { lang, setLang } = useSession();
  return (
    <main className="flex min-h-screen items-center justify-center bg-background p-6">
      <div className="w-full max-w-sm">
        <div className="mb-6 flex items-center justify-between text-xs">
          <Link href="/login" className="font-semibold text-foreground">PSMS</Link>
          <div className="flex gap-1">
            {(["en", "km"] as const).map((l) => <button key={l} type="button" onClick={() => setLang(l)} aria-pressed={lang === l}
              className={`cursor-pointer rounded-full border px-3 py-1 ${lang === l ? "border-primary bg-primary/10 text-primary" : "text-muted-foreground hover:text-foreground"}`}>{l === "en" ? "English" : "ខ្មែរ"}</button>)}
          </div>
        </div>
        <h1 className="text-2xl font-semibold tracking-tight">{tr(title)}</h1>
        {description && <p className="mt-1 mb-6 text-sm text-muted-foreground">{tr(description)}</p>}
        {children}
        <p className="mt-8 border-t pt-4 text-xs"><Link href="/login" className="text-primary hover:underline">{tr("← Back to sign in")}</Link></p>
      </div>
    </main>
  );
}
