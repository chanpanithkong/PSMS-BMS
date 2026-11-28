import type { Metadata } from "next";
import { Inter, Noto_Sans_Khmer } from "next/font/google";
import { Toaster } from "sonner";
import { SessionProvider } from "@/lib/session";
import "./globals.css";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter", display: "swap" });
// FR-DOC-010: Khmer script (customer names everywhere; the whole interface in Khmer mode)
const khmer = Noto_Sans_Khmer({ subsets: ["khmer"], weight: ["400", "500", "600", "700"], variable: "--font-khmer", display: "swap" });

export const metadata: Metadata = { title: { default: "PSMS — Pawn Shop Management", template: "%s · PSMS" }, description: "Pawn Shop Management System" };

// Applies the saved theme/accent before first paint to avoid a flash.
const themeScript = `try{var t=localStorage.getItem("psms.theme");if(t)document.documentElement.dataset.theme=t;var a=localStorage.getItem("psms.accent");if(a)document.documentElement.dataset.accent=a;var x=localStorage.getItem("psms.text");if(x&&x!=="md")document.documentElement.dataset.text=x}catch(e){}`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${inter.variable} ${khmer.variable}`} suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{ __html: themeScript }} /></head>
      <body>
        <SessionProvider>{children}</SessionProvider>
        <Toaster richColors position="top-right" closeButton />
      </body>
    </html>
  );
}
