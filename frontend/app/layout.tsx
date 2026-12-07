import type { Metadata } from "next";
import { connection } from "next/server";

import { ConfigNotice } from "./components/ConfigNotice";
import { Sidebar } from "./components/Sidebar";
import { missingBackendConfig } from "./lib/backend-config";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "Operations Console", template: "%s · Operations Console" },
  description: "Ticket operations with a guard-railed multi-agent pipeline",
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  // Read configuration at request time, not once at build time.
  await connection();
  const missing = missingBackendConfig();
  return (
    <html lang="en">
      <body className="flex min-h-screen bg-slate-50 text-slate-900 antialiased">
        <Sidebar />
        <main className="min-w-0 flex-1 px-8 py-8">
          <div className="mx-auto max-w-6xl">
            {missing.length > 0 ? <ConfigNotice missing={missing} /> : children}
          </div>
        </main>
      </body>
    </html>
  );
}
