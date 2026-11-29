import type { Metadata } from "next";
import { Inter } from "next/font/google";
import localFont from "next/font/local";
import { AppToaster } from "@/components/app-toaster";
import { SessionProvider } from "@/lib/session";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter", display: "swap" });
// FR-DOC-010: Khmer script in Khmer OS Battambang (Battambang by Danh Hong, SIL Open Font License; Khmer subset).
// Battambang's glyphs are small for their font size, so Khmer characters are drawn 12 % larger (size-adjust) and only
// Khmer code points use this face — Latin text in Khmer mode stays in Inter.
const khmer = localFont({
  src: [{ path: "./fonts/battambang-khmer-400.woff2", weight: "400" }, { path: "./fonts/battambang-khmer-700.woff2", weight: "700" }],
  variable: "--font-khmer", display: "swap", fallback: ["Khmer OS Battambang", "Battambang", "sans-serif"],
  declarations: [{ prop: "size-adjust", value: "112%" }, { prop: "unicode-range", value: "U+1780-17FF, U+19E0-19FF, U+200B-200D, U+25CC" }],
});

export const metadata: Metadata = { title: { default: "PSMS — Pawn Shop Management", template: "%s · PSMS" }, description: "Pawn Shop Management System" };

// Applies the saved theme/accent before first paint to avoid a flash.
const themeScript = `try{var t=localStorage.getItem("psms.theme");if(t)document.documentElement.dataset.theme=t;var a=localStorage.getItem("psms.accent");if(a)document.documentElement.dataset.accent=a;var x=localStorage.getItem("psms.text");if(x&&x!=="md")document.documentElement.dataset.text=x}catch(e){}`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${inter.variable} ${khmer.variable}`} suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{ __html: themeScript }} /></head>
      <body>
        <SessionProvider>{children}</SessionProvider>
        <AppToaster />
      </body>
    </html>
  );
}
