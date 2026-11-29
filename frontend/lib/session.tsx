"use client";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { type Lang, setCurrentLang } from "@/lib/i18n";

export interface Me {
  id: string; username: string; display_name: string; email: string | null; roles: string[]; permissions: string[];
  must_change_password: boolean; preferred_language: Lang;
  branch: { id: string; code: string; name: string; name_km?: string | null; default_currency: string };
  business_date: string; session_idle_minutes: number;
}

export interface Runtime {
  payment_methods: string[]; currencies: string[]; id_types: string[]; required_customer_fields: string[];
  blind_count: boolean; representative_allowed: boolean; max_items_per_contract: number; disposal_methods: string[];
  forfeiture_enabled: boolean; business_date: string; timezone: string; customer_photo_permitted: boolean;
}

interface Ctx {
  me: Me | null; runtime: Runtime | null; loading: boolean; lang: Lang; setLang: (l: Lang) => void;
  can: (...perms: string[]) => boolean; refresh: () => Promise<void>; logout: () => Promise<void>;
}

const SessionContext = createContext<Ctx | null>(null);

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [runtime, setRuntime] = useState<Runtime | null>(null);
  const [loading, setLoading] = useState(true);
  // Before sign-in the language comes from this browser; after sign-in from the user's saved preference.
  const [lang, setLangState] = useState<Lang>("en");
  useEffect(() => {
    let saved: string | null = null;
    try { saved = localStorage.getItem("psms.lang"); } catch { /* private mode */ }
    if (saved === "km") queueMicrotask(() => setLangState("km"));   // after hydration, so server and client agree
  }, []);
  const router = useRouter();
  const path = usePathname();

  const refresh = useCallback(async () => {
    try {
      const m = await api.get<Me>("/auth/me");
      setMe(m);
      if (m.preferred_language) { setLangState(m.preferred_language); try { localStorage.setItem("psms.lang", m.preferred_language); } catch { /* */ } }
      if (!m.must_change_password) setRuntime(await api.get<Runtime>("/settings/public/runtime"));
    } catch {
      setMe(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { refresh(); }, [refresh]);

  useEffect(() => {
    const onUnauth = () => { setMe(null); if (!/^\/(login|forgot-password|reset-password)/.test(path)) router.replace(`/login?next=${encodeURIComponent(path)}`); };
    const onPw = () => router.replace("/account/password");
    window.addEventListener("psms:unauthenticated", onUnauth);
    window.addEventListener("psms:password-change", onPw);
    return () => { window.removeEventListener("psms:unauthenticated", onUnauth); window.removeEventListener("psms:password-change", onPw); };
  }, [path, router]);

  const can = useCallback((...perms: string[]) => !!me && perms.some((p) => me.permissions.includes(p)), [me]);
  const logout = useCallback(async () => {
    try { await api.post("/auth/logout"); } finally { setMe(null); router.replace("/login"); }
  }, [router]);
  const setLang = useCallback((l: Lang) => {
    setLangState(l);
    try { localStorage.setItem("psms.lang", l); } catch { /* private mode */ }
    if (me) api.put<Me>("/auth/me/language", { language: l }).then(setMe).catch(() => undefined);
  }, [me]);
  setCurrentLang(lang);                     // t() reads the current language during this render

  // Remount the tree on a language change so every t() call re-renders in the new language.
  return <SessionContext.Provider value={{ me, runtime, loading, lang, setLang, can, refresh, logout }}><LangScope key={lang}>{children}</LangScope></SessionContext.Provider>;
}

export function useSession(): Ctx {
  const c = useContext(SessionContext);
  if (!c) throw new Error("useSession outside SessionProvider");
  return c;
}

function LangScope({ children }: { children: React.ReactNode }) { return <>{children}</>; }
