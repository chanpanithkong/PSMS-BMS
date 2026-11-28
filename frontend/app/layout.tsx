import type { Metadata } from "next";
import { Toaster } from "sonner";
import { SessionProvider } from "@/lib/session";
import "./globals.css";

export const metadata: Metadata = { title: "PSMS — Pawn Shop Management", description: "Pawn Shop Management System" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body>
        <SessionProvider>{children}</SessionProvider>
        <Toaster richColors position="top-right" closeButton />
      </body>
    </html>
  );
}
