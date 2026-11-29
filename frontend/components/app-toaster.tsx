"use client";
/** Toast area whose screen-reader label follows the interface language (the page language changes on <html lang>). */
import { useEffect, useState } from "react";
import { Toaster } from "sonner";
import { t } from "@/lib/i18n";

export function AppToaster() {
  const [, setLang] = useState("en");
  useEffect(() => {
    const root = document.documentElement;
    const obs = new MutationObserver(() => setLang(root.lang));
    obs.observe(root, { attributes: true, attributeFilter: ["lang"] });
    setLang(root.lang);
    return () => obs.disconnect();
  }, []);
  return <Toaster richColors position="top-right" closeButton containerAriaLabel={t("Notifications")} />;
}
