"use client";

import { useLocale, useTranslations } from "next-intl";
import { usePathname, useRouter } from "@/i18n/routing";

const LOCALES = [
  { code: "en", label: "English" },
  { code: "hi", label: "हिन्दी" },
  { code: "pa", label: "ਪੰਜਾਬੀ" },
] as const;

export function LanguageSwitcher() {
  const locale = useLocale();
  const router = useRouter();
  const pathname = usePathname();
  const t = useTranslations("app");

  return (
    <div className="flex items-center gap-1" role="group" aria-label={t("language")}>
      {LOCALES.map((loc) => {
        const active = locale === loc.code;
        return (
          <button
            key={loc.code}
            type="button"
            onClick={() => router.replace(pathname, { locale: loc.code })}
            aria-pressed={active}
            className={`min-h-[44px] px-3 py-2 rounded-lg text-sm font-medium border transition ${
              active
                ? "bg-brand-700 text-white border-brand-700"
                : "bg-white text-slate-800 border-slate-300 hover:bg-slate-100"
            }`}
          >
            {loc.label}
          </button>
        );
      })}
    </div>
  );
}
