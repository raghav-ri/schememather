"use client";

import { useCallback, useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { Link } from "@/i18n/routing";
import { EligibilityBadge } from "@/components/EligibilityBadge";
import {
  apiFetch,
  cacheLastResults,
  getCachedLastResults,
  getCompareIds,
  getStoredAuth,
  toggleCompareId,
} from "@/lib/api";

interface RecommendationItem {
  recommendation_id: string | null;
  rank: number;
  scheme_id: string;
  scheme_code: string;
  scheme_name: string;
  ministry: string;
  level: string;
  state: string | null;
  benefit_type: string;
  benefit_amount: string;
  official_url: string;
  last_verified: string | null;
  eligibility_label: string;
  rule_score: number;
  semantic_score: number;
  need_fit_score: number;
  final_score: number;
  application_readiness_score: number;
  explanation: { why_it_fits?: string };
  disclaimer: string;
}

interface BatchResponse {
  request_id: string;
  profile_id: string;
  mode_used: string;
  degraded_notice: string | null;
  latency_ms: number;
  disclaimer: string;
  results: RecommendationItem[];
}

interface WhatIfDelta {
  scheme_id: string;
  scheme_code: string;
  scheme_name: string;
  before_label: string | null;
  after_label: string;
  changed: boolean;
}

export default function ResultsPage() {
  const t = useTranslations("results");
  const locale = useLocale();

  const [profileId, setProfileId] = useState<string>("");
  const [batch, setBatch] = useState<BatchResponse | null>(null);
  const [stateFilter, setStateFilter] = useState("");
  const [sectorFilter, setSectorFilter] = useState("");
  const [benefitFilter, setBenefitFilter] = useState("");
  const [levelFilter, setLevelFilter] = useState("");
  const [rulesOnly, setRulesOnly] = useState(false);

  const [savedIds, setSavedIds] = useState<string[]>([]);
  const [compareIds, setCompareIds] = useState<string[]>([]);
  const [readingId, setReadingId] = useState<string | null>(null);

  const [whatIfField, setWhatIfField] = useState("social_category");
  const [whatIfValue, setWhatIfValue] = useState("SC");
  const [whatIfDeltas, setWhatIfDeltas] = useState<WhatIfDelta[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const runSearch = useCallback(
    async (pid: string, modeOverride?: "hybrid" | "rules_only") => {
      if (!pid || !getStoredAuth()) return;
      setLoading(true);
      setError("");
      try {
        const res = await apiFetch<BatchResponse>(
          "/recommendations",
          {
            method: "POST",
            body: JSON.stringify({
              profile_id: pid,
              mode: modeOverride ?? (rulesOnly ? "rules_only" : "hybrid"),
              filters: {
                state: stateFilter || null,
                sector: sectorFilter || null,
                benefit_type: benefitFilter || null,
                level: levelFilter || null,
              },
            }),
          },
          true
        );
        setBatch(res);
        cacheLastResults(res);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load recommendations");
      } finally {
        setLoading(false);
      }
    },
    [benefitFilter, levelFilter, rulesOnly, sectorFilter, stateFilter]
  );

  useEffect(() => {
    setCompareIds(getCompareIds());
    const cached = getCachedLastResults<BatchResponse>();
    if (cached) setBatch(cached);

    const params = new URLSearchParams(window.location.search);
    const pid =
      params.get("profileId") ||
      window.localStorage.getItem("schemematch_active_profile_id") ||
      "";
    setProfileId(pid);
    if (pid && getStoredAuth()) {
      void runSearch(pid);
    }
  }, [runSearch]);

  async function handleSave(schemeId: string) {
    try {
      if (savedIds.includes(schemeId)) {
        await apiFetch(`/saved/${schemeId}`, { method: "DELETE" }, true);
        setSavedIds((prev) => prev.filter((id) => id !== schemeId));
      } else {
        await apiFetch("/saved", { method: "POST", body: JSON.stringify({ scheme_id: schemeId }) }, true);
        setSavedIds((prev) => [...prev, schemeId]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to save scheme");
    }
  }

  function handleReadAloud(item: RecommendationItem) {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
    if (readingId === item.scheme_id) {
      window.speechSynthesis.cancel();
      setReadingId(null);
      return;
    }
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(
      `${item.scheme_name}. Status: ${item.eligibility_label}. ${item.explanation?.why_it_fits || ""}`
    );
    utter.lang = locale === "hi" ? "hi-IN" : locale === "pa" ? "pa-IN" : "en-IN";
    utter.onend = () => setReadingId(null);
    setReadingId(item.scheme_id);
    window.speechSynthesis.speak(utter);
  }

  async function runWhatIf() {
    if (!profileId) return;
    setError("");
    try {
      const parsedVal: unknown =
        whatIfValue === "true"
          ? true
          : whatIfValue === "false"
            ? false
            : /^\d+$/.test(whatIfValue)
              ? Number(whatIfValue)
              : whatIfValue;
      const res = await apiFetch<{ deltas: WhatIfDelta[] }>(
        "/recommendations/what-if",
        {
          method: "POST",
          body: JSON.stringify({
            profile_id: profileId,
            overrides: { [whatIfField]: parsedVal },
          }),
        },
        true
      );
      setWhatIfDeltas(res.deltas.filter((d) => d.changed));
    } catch (err) {
      setError(err instanceof Error ? err.message : "What-if simulation failed");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold text-slate-900">{t("title")}</h1>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => {
              const next = !rulesOnly;
              setRulesOnly(next);
              if (profileId) void runSearch(profileId, next ? "rules_only" : "hybrid");
            }}
            className="min-h-[44px] px-4 py-2 rounded-xl border border-slate-300 bg-white text-sm font-semibold"
          >
            {rulesOnly ? t("rulesOnly") : t("hybridMode")}
          </button>
          <Link
            href="/compare"
            className="min-h-[44px] inline-flex items-center px-4 py-2 rounded-xl bg-brand-700 text-white text-sm font-bold"
          >
            {t("compare")} ({compareIds.length}/4)
          </Link>
        </div>
      </div>

      {/* Filters bar (FR16 AND logic) */}
      <section aria-label={t("filters")} className="bg-white border border-slate-200 rounded-2xl p-4 grid sm:grid-cols-5 gap-3">
        <input
          type="text"
          placeholder="State (e.g. Punjab)"
          value={stateFilter}
          onChange={(e) => setStateFilter(e.target.value)}
          className="min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg text-sm"
        />
        <input
          type="text"
          placeholder="Sector (e.g. food_processing)"
          value={sectorFilter}
          onChange={(e) => setSectorFilter(e.target.value)}
          className="min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg text-sm"
        />
        <input
          type="text"
          placeholder="Benefit (loan, subsidy, grant)"
          value={benefitFilter}
          onChange={(e) => setBenefitFilter(e.target.value)}
          className="min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg text-sm"
        />
        <select
          value={levelFilter}
          onChange={(e) => setLevelFilter(e.target.value)}
          className="min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg text-sm bg-white"
        >
          <option value="">All Levels</option>
          <option value="central">Central</option>
          <option value="state">State</option>
          <option value="district">District</option>
        </select>
        <button
          type="button"
          onClick={() => profileId && runSearch(profileId)}
          className="min-h-[44px] px-4 py-2 rounded-lg bg-brand-700 text-white font-bold text-sm"
        >
          {t("filters")}
        </button>
      </section>

      {batch?.degraded_notice && (
        <div role="status" className="bg-amber-50 border border-amber-400 text-amber-950 rounded-xl p-4 text-sm font-medium">
          {batch.degraded_notice}
        </div>
      )}

      {error && (
        <p role="alert" className="text-sm font-semibold text-rose-700">
          {error}
        </p>
      )}

      {loading && <p className="text-sm font-medium text-slate-600">Loading recommendations...</p>}

      <div className="space-y-4">
        {batch?.results.map((item) => (
          <article
            key={item.scheme_id}
            className="bg-white border border-slate-200 rounded-2xl p-5 shadow-sm space-y-4"
          >
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-xs font-bold text-slate-500">#{item.rank}</span>
                  <h2 className="text-lg font-bold text-slate-900">{item.scheme_name}</h2>
                  <EligibilityBadge label={item.eligibility_label} />
                </div>
                <p className="mt-1 text-xs text-slate-600">
                  {item.ministry} • {item.level.toUpperCase()}
                  {item.state ? ` (${item.state})` : ""} • {t("lastVerified")}:{" "}
                  {item.last_verified ? item.last_verified.slice(0, 10) : t("unverified")}
                </p>
              </div>
              <div className="text-right">
                <div className="text-xs text-slate-500">{t("readiness")}</div>
                <div className="text-base font-extrabold text-brand-700">
                  {item.application_readiness_score}%
                </div>
              </div>
            </div>

            <p className="text-sm text-slate-800">{item.explanation?.why_it_fits}</p>

            {/* Score breakdown */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
              <div className="bg-slate-50 p-2 rounded-lg border border-slate-200">
                <span className="text-slate-500">{t("ruleScore")}:</span>{" "}
                <strong>{(item.rule_score * 100).toFixed(0)}%</strong>
              </div>
              <div className="bg-slate-50 p-2 rounded-lg border border-slate-200">
                <span className="text-slate-500">{t("semanticScore")}:</span>{" "}
                <strong>{(item.semantic_score * 100).toFixed(0)}%</strong>
              </div>
              <div className="bg-slate-50 p-2 rounded-lg border border-slate-200">
                <span className="text-slate-500">{t("needFitScore")}:</span>{" "}
                <strong>{(item.need_fit_score * 100).toFixed(0)}%</strong>
              </div>
              <div className="bg-brand-50 p-2 rounded-lg border border-brand-200">
                <span className="text-brand-700">{t("finalScore")}:</span>{" "}
                <strong>{(item.final_score * 100).toFixed(1)}%</strong>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-100">
              <div className="flex flex-wrap gap-2">
                <Link
                  href={`/schemes/${item.scheme_id}${item.recommendation_id ? `?recId=${item.recommendation_id}` : ""}`}
                  className="min-h-[44px] inline-flex items-center px-4 py-2 rounded-xl bg-brand-700 text-white text-sm font-bold"
                >
                  {t("viewDetails")}
                </Link>
                <button
                  type="button"
                  onClick={() => handleSave(item.scheme_id)}
                  className="min-h-[44px] px-4 py-2 rounded-xl border border-slate-300 text-sm font-semibold"
                >
                  {savedIds.includes(item.scheme_id) ? t("saved") : t("save")}
                </button>
                <button
                  type="button"
                  onClick={() => setCompareIds(toggleCompareId(item.scheme_id))}
                  aria-pressed={compareIds.includes(item.scheme_id)}
                  className={`min-h-[44px] px-4 py-2 rounded-xl border text-sm font-semibold ${
                    compareIds.includes(item.scheme_id)
                      ? "bg-brand-50 border-brand-700 text-brand-700"
                      : "border-slate-300"
                  }`}
                >
                  {t("compare")}
                </button>
                <button
                  type="button"
                  onClick={() => handleReadAloud(item)}
                  className="min-h-[44px] px-4 py-2 rounded-xl border border-slate-300 text-sm font-semibold"
                >
                  {readingId === item.scheme_id ? t("stopReading") : t("readAloud")}
                </button>
              </div>
              <p className="text-xs text-slate-500">{item.disclaimer}</p>
            </div>
          </article>
        ))}
      </div>

      {/* What-If Simulator */}
      {profileId && (
        <section className="bg-white border border-slate-200 rounded-2xl p-5 space-y-3">
          <h2 className="text-lg font-bold text-slate-900">{t("whatIf")}</h2>
          <div className="flex flex-wrap gap-3">
            <select
              value={whatIfField}
              onChange={(e) => setWhatIfField(e.target.value)}
              className="min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg bg-white text-sm"
            >
              <option value="social_category">social_category</option>
              <option value="state">state</option>
              <option value="age">age</option>
              <option value="gender">gender</option>
              <option value="disability_status">disability_status</option>
              <option value="area_type">area_type</option>
            </select>
            <input
              type="text"
              value={whatIfValue}
              onChange={(e) => setWhatIfValue(e.target.value)}
              className="min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg text-sm"
            />
            <button
              type="button"
              onClick={runWhatIf}
              className="min-h-[44px] px-4 py-2 rounded-xl bg-slate-900 text-white text-sm font-bold"
            >
              Simulate Change
            </button>
          </div>
          {whatIfDeltas.length > 0 && (
            <ul className="space-y-1 text-sm">
              {whatIfDeltas.map((d) => (
                <li key={d.scheme_id} className="p-2 rounded bg-slate-50 border border-slate-200">
                  <strong>{d.scheme_name}:</strong> {d.before_label} →{" "}
                  <span className="font-bold text-brand-700">{d.after_label}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  );
}
