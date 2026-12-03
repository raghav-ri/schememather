"use client";

import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { Link, usePathname, useRouter } from "@/i18n/routing";
import { AuthUser, getStoredAuth, setStoredAuth } from "@/lib/api";
import { LanguageSwitcher } from "./LanguageSwitcher";

export function Navbar() {
  const t = useTranslations("nav");
  const tApp = useTranslations("app");
  const pathname = usePathname();
  const router = useRouter();
  const [user, setUser] = useState<AuthUser | null>(null);
  const [lowBandwidth, setLowBandwidth] = useState(false);

  useEffect(() => {
    setUser(getStoredAuth()?.user ?? null);
    const savedBw = window.localStorage.getItem("schemematch_low_bw") === "1";
    setLowBandwidth(savedBw);
    document.body.classList.toggle("low-bandwidth", savedBw);
  }, [pathname]);

  function toggleLowBandwidth() {
    const next = !lowBandwidth;
    setLowBandwidth(next);
    window.localStorage.setItem("schemematch_low_bw", next ? "1" : "0");
    document.body.classList.toggle("low-bandwidth", next);
  }

  function handleLogout() {
    setStoredAuth(null);
    setUser(null);
    router.push("/");
  }

  const navLinks = [
    { href: "/", label: t("home") },
    { href: "/profile", label: t("profile") },
    { href: "/results", label: t("results") },
    { href: "/compare", label: t("compare") },
    { href: "/saved", label: t("saved") },
    { href: "/chat", label: t("chat") },
    ...(user?.role === "helper" || user?.role === "admin"
      ? [{ href: "/helper", label: t("helper") }]
      : []),
    ...(user?.role === "admin" ? [{ href: "/admin", label: t("admin") }] : []),
  ];

  return (
    <header className="bg-white border-b border-slate-200 sticky top-0 z-40">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 bg-brand-700 text-white px-4 py-2 rounded-md z-50"
      >
        {tApp("skipToContent")}
      </a>
      <div className="max-w-7xl mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Link href="/" className="text-xl font-bold text-brand-700 tracking-tight">
            {tApp("title")}
          </Link>
        </div>

        <nav aria-label="Main navigation" className="flex flex-wrap items-center gap-1.5">
          {navLinks.map((item) => {
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={`min-h-[44px] inline-flex items-center px-3 py-2 rounded-lg text-sm font-medium ${
                  active
                    ? "bg-brand-50 text-brand-700 border border-brand-600"
                    : "text-slate-700 hover:bg-slate-100"
                }`}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={toggleLowBandwidth}
            aria-pressed={lowBandwidth}
            className={`min-h-[44px] px-3 py-2 rounded-lg text-xs font-semibold border ${
              lowBandwidth
                ? "bg-amber-100 text-amber-900 border-amber-600"
                : "bg-slate-50 text-slate-700 border-slate-300"
            }`}
          >
            {tApp("lowBandwidth")}
          </button>

          <LanguageSwitcher />

          {user ? (
            <button
              type="button"
              onClick={handleLogout}
              className="min-h-[44px] px-3 py-2 rounded-lg text-sm font-medium bg-slate-100 text-slate-800 hover:bg-slate-200"
            >
              {t("logout")} ({user.full_name.split(" ")[0]})
            </button>
          ) : (
            <Link
              href="/auth"
              className="min-h-[44px] inline-flex items-center px-4 py-2 rounded-lg text-sm font-semibold bg-brand-700 text-white hover:bg-brand-600"
            >
              {t("auth")}
            </Link>
          )}
        </div>
      </div>
    </header>
  );
}
