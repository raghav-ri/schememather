"use client";

import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { useRouter } from "@/i18n/routing";
import { getConsentAccepted, setConsentAccepted } from "@/lib/api";

export default function LandingPage() {
  const t = useTranslations("landing");
  const router = useRouter();
  const [consented, setConsented] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    setConsented(getConsentAccepted());
  }, []);

  function proceed(target: "/profile" | "/profile?mode=freetext") {
    if (!consented) {
      setError(t("consentRequired"));
      return;
    }
    setConsentAccepted();
    router.push(target);
  }

  return (
    <div className="space-y-8">
      <section className="bg-white border border-slate-200 rounded-2xl p-6 sm:p-10 shadow-sm">
        <h1 className="text-3xl sm:text-4xl font-extrabold text-slate-900 tracking-tight">
          {t("heroTitle")}
        </h1>
        <p className="mt-4 text-lg text-slate-700 max-w-3xl leading-relaxed">
          {t("heroDesc")}
        </p>

        <div className="mt-6 flex flex-wrap gap-3">
          <span className="px-3 py-1.5 rounded-full bg-brand-50 text-brand-700 text-sm font-semibold border border-brand-100">
            {t("trustBadge1")}
          </span>
          <span className="px-3 py-1.5 rounded-full bg-emerald-50 text-emerald-900 text-sm font-semibold border border-emerald-200">
            {t("trustBadge2")}
          </span>
          <span className="px-3 py-1.5 rounded-full bg-amber-50 text-amber-900 text-sm font-semibold border border-amber-200">
            {t("trustBadge3")}
          </span>
        </div>

        {/* DPDP Act 2023 Explicit Consent Card */}
        <div className="mt-8 bg-slate-50 border border-slate-300 rounded-xl p-5">
          <h2 className="text-base font-bold text-slate-900">{t("consentTitle")}</h2>
          <p className="mt-1 text-sm text-slate-700">{t("consentBody")}</p>
          <label className="mt-4 flex items-start gap-3 cursor-pointer min-h-[44px]">
            <input
              type="checkbox"
              checked={consented}
              onChange={(e) => {
                setConsented(e.target.checked);
                if (e.target.checked) {
                  setError("");
                  setConsentAccepted();
                }
              }}
              className="mt-1 h-5 w-5 rounded border-slate-400 text-brand-700"
            />
            <span className="text-sm font-semibold text-slate-900">
              {t("consentAccept")}
            </span>
          </label>
          {error && (
            <p role="alert" className="mt-2 text-sm font-semibold text-rose-700">
              {error}
            </p>
          )}
        </div>

        <div className="mt-6 flex flex-col sm:flex-row gap-4">
          <button
            type="button"
            onClick={() => proceed("/profile")}
            className="min-h-[48px] px-6 py-3 rounded-xl bg-brand-700 text-white font-bold text-base hover:bg-brand-600"
          >
            {t("startGuided")}
          </button>
          <button
            type="button"
            onClick={() => proceed("/profile?mode=freetext")}
            className="min-h-[48px] px-6 py-3 rounded-xl bg-white text-brand-700 border-2 border-brand-700 font-bold text-base hover:bg-brand-50"
          >
            {t("startFreeText")}
          </button>
        </div>
      </section>
    </div>
  );
}
