import type { Metadata } from "next";
import { NextIntlClientProvider } from "next-intl";
import { getMessages, getTranslations } from "next-intl/server";
import { notFound } from "next/navigation";
import { routing } from "@/i18n/routing";
import { Navbar } from "@/components/Navbar";
import "../globals.css";

export const metadata: Metadata = {
  title: "AI-Driven SchemeMatch",
  description: "Explainable government scheme recommendation platform for entrepreneurs in India",
  manifest: "/manifest.json",
};

export default async function LocaleLayout({
  children,
  params,
}: {
  children: React.ReactNode;
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!routing.locales.includes(locale as "en" | "hi" | "pa")) {
    notFound();
  }

  const messages = await getMessages();
  const tApp = await getTranslations("app");

  return (
    <html lang={locale}>
      <body className="min-h-screen flex flex-col font-sans antialiased">
        <NextIntlClientProvider messages={messages}>
          <Navbar />
          <main id="main-content" className="flex-1 max-w-7xl w-full mx-auto px-4 py-6">
            {children}
          </main>
          <footer className="bg-white border-t border-slate-200 py-4 px-4 text-center text-xs text-slate-600">
            AI-Driven SchemeMatch • DPDP Act 2023 Compliant • {tApp("disclaimer")}
          </footer>
        </NextIntlClientProvider>
      </body>
    </html>
  );
}
