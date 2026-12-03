"use client";

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { EligibilityBadge } from "@/components/EligibilityBadge";
import { apiFetch, getStoredAuth } from "@/lib/api";

interface SchemeDetail {
  id: string;
  code: string;
  name: string;
  ministry: string;
  level: string;
  state: string | null;
  description: string;
  benefit_type: string;
  benefit_amount: string;
  application_mode: string;
  application_steps: string[];
  official_url: string;
  last_verified: string | null;
  to_verify_fields: string[];
  disclaimer: string;
  criteria: Array<{
    id: string;
    attribute: string;
    operator: string;
    value: unknown;
    is_mandatory: boolean;
    description: string | null;
  }>;
  documents_required: Array<{
    id: string;
    document_name: string;
    document_code: string;
    is_mandatory: boolean;
  }>;
}

interface RecommendationDetail {
  recommendation_id: string;
  eligibility_label: string;
  criteria_results: Array<{
    criterion_id: string;
    attribute: string;
    outcome: string;
    reason: string;
    is_mandatory: boolean;
  }>;
  missing_info: Array<{
    attribute: string;
    impact_summary: string;
  }>;
  documents_checklist: Array<{
    document_code: string;
    document_name: string;
    status: string;
    is_mandatory: boolean;
  }>;
  explanation: {
    why_it_fits?: string;
    benefits?: string;
    steps?: string[];
    citations?: Array<{ chunk_id: string; doc_title: string; page: number | null; url: string | null }>;
  };
}

export default function SchemeDetailPage() {
  const t = useTranslations("detail");
  const params = useParams<{ id: string }>();
  const schemeId = params.id;

  const [scheme, setScheme] = useState<SchemeDetail | null>(null);
  const [recDetail, setRecDetail] = useState<RecommendationDetail | null>(null);
  const [rating, setRating] = useState<number>(5);
  const [comment, setComment] = useState("");
  const [feedbackSent, setFeedbackSent] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    void apiFetch<SchemeDetail>(`/schemes/${schemeId}`)
      .then(setScheme)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load scheme"));

    const search = new URLSearchParams(window.location.search);
    const recId = search.get("recId");
    if (recId && getStoredAuth()) {
      void apiFetch<RecommendationDetail>(`/recommendations/${recId}`, {}, true)
        .then(setRecDetail)
        .catch(() => {});
    }
  }, [schemeId]);

  async function submitFeedback(e: React.FormEvent) {
    e.preventDefault();
    if (!recDetail?.recommendation_id) return;
    try {
      await apiFetch(
        `/recommendations/${recDetail.recommendation_id}/feedback`,
        {
          method: "POST",
          body: JSON.stringify({ rating, comment: comment || null }),
        },
        true
      );
      setFeedbackSent(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Feedback failed");
    }
  }

  if (error) {
    return <p role="alert" className="text-rose-700 font-semibold">{error}</p>;
  }
  if (!scheme) {
    return <p className="text-slate-600">Loading scheme details...</p>;
  }

  const steps = recDetail?.explanation?.steps?.length
    ? recDetail.explanation.steps
    : scheme.application_steps;

  return (
    <div className="max-w-4xl mx-auto space-y-6">
      <div className="bg-white border border-slate-200 rounded-2xl p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h1 className="text-2xl font-bold text-slate-900">{scheme.name}</h1>
          {recDetail && <EligibilityBadge label={recDetail.eligibility_label} />}
        </div>

        <p className="text-sm text-slate-600">
          {scheme.ministry} • {scheme.level.toUpperCase()}
          {scheme.state ? ` (${scheme.state})` : ""} • Last verified:{" "}
          {scheme.last_verified ? scheme.last_verified.slice(0, 10) : "Not yet verified"}
        </p>

        {scheme.to_verify_fields.length > 0 && (
          <div className="bg-amber-50 border border-amber-300 rounded-xl p-3 text-xs font-semibold text-amber-900">
            Fields pending official verification (TO_VERIFY): {scheme.to_verify_fields.join(", ")}
          </div>
        )}

        <p className="text-slate-800">{scheme.description}</p>

        <div className="grid sm:grid-cols-3 gap-3 text-sm">
          <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
            <div className="text-xs text-slate-500">Benefit Type</div>
            <div className="font-bold">{scheme.benefit_type}</div>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
            <div className="text-xs text-slate-500">Benefit Amount</div>
            <div className="font-bold">{scheme.benefit_amount}</div>
          </div>
          <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
            <div className="text-xs text-slate-500">Application Mode</div>
            <div className="font-bold">{scheme.application_mode}</div>
          </div>
        </div>

        <p className="text-xs text-slate-600">
          Official URL:{" "}
          {scheme.official_url.startsWith("http") ? (
            <a
              href={scheme.official_url}
              target="_blank"
              rel="noreferrer"
              className="text-brand-700 underline font-semibold"
            >
              {scheme.official_url}
            </a>
          ) : (
            <span>{scheme.official_url}</span>
          )}
        </p>
      </div>

      {/* Criteria results */}
      <section className="bg-white border border-slate-200 rounded-2xl p-6 space-y-3">
        <h2 className="text-lg font-bold text-slate-900">{t("criteriaTitle")}</h2>
        {recDetail?.criteria_results?.length ? (
          <ul className="space-y-2">
            {recDetail.criteria_results.map((c) => (
              <li
                key={c.criterion_id}
                className="p-3 rounded-xl border border-slate-200 flex items-center justify-between gap-3 text-sm"
              >
                <div>
                  <span className="font-bold">{c.attribute}</span>{" "}
                  <span className="text-xs text-slate-500">
                    ({c.is_mandatory ? "Mandatory" : "Optional"})
                  </span>
                  <div className="text-slate-700">{c.reason}</div>
                </div>
                <span
                  className={`px-2.5 py-1 rounded-full text-xs font-bold uppercase ${
                    c.outcome === "pass"
                      ? "bg-emerald-100 text-emerald-900"
                      : c.outcome === "fail"
                        ? "bg-rose-100 text-rose-900"
                        : "bg-amber-100 text-amber-900"
                  }`}
                >
                  {c.outcome}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <ul className="space-y-2 text-sm">
            {scheme.criteria.map((c) => (
              <li key={c.id} className="p-2 rounded bg-slate-50 border border-slate-200">
                {c.attribute} {c.operator} {JSON.stringify(c.value)} (
                {c.is_mandatory ? "Mandatory" : "Optional"})
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* Missing Info Impact */}
      {recDetail && recDetail.missing_info.length > 0 && (
        <section className="bg-amber-50 border border-amber-300 rounded-2xl p-6 space-y-2">
          <h2 className="text-lg font-bold text-amber-950">{t("missingInfoTitle")}</h2>
          <ul className="list-disc pl-5 text-sm text-amber-900 space-y-1">
            {recDetail.missing_info.map((m) => (
              <li key={m.attribute}>{m.impact_summary}</li>
            ))}
          </ul>
        </section>
      )}

      {/* Documents Checklist */}
      <section className="bg-white border border-slate-200 rounded-2xl p-6 space-y-3">
        <h2 className="text-lg font-bold text-slate-900">{t("docsTitle")}</h2>
        <ul className="space-y-2 text-sm">
          {(recDetail?.documents_checklist || scheme.documents_required).map((d, idx) => (
            <li
              key={idx}
              className="p-3 rounded-xl border border-slate-200 flex items-center justify-between"
            >
              <span>{d.document_name}</span>
              {"status" in d && (
                <span className="px-2.5 py-1 rounded-full bg-slate-100 text-xs font-bold uppercase">
                  {d.status}
                </span>
              )}
            </li>
          ))}
        </ul>
      </section>

      {/* Application Guidance + Citations */}
      <section className="bg-white border border-slate-200 rounded-2xl p-6 space-y-3">
        <h2 className="text-lg font-bold text-slate-900">{t("stepsTitle")}</h2>
        <ol className="list-decimal pl-5 space-y-1 text-sm text-slate-800">
          {(steps.length ? steps : ["Verify steps on the official portal."]).map((step, i) => (
            <li key={i}>{step}</li>
          ))}
        </ol>

        {recDetail?.explanation?.citations && recDetail.explanation.citations.length > 0 && (
          <div className="pt-4 border-t border-slate-200 space-y-2">
            <h3 className="text-sm font-bold text-slate-900">{t("citationsTitle")}</h3>
            <ul className="space-y-1 text-xs text-slate-700">
              {recDetail.explanation.citations.map((cit) => (
                <li key={cit.chunk_id}>
                  [{cit.doc_title}, Page {cit.page ?? "?"}]{" "}
                  {cit.url && cit.url.startsWith("http") ? (
                    <a href={cit.url} target="_blank" rel="noreferrer" className="text-brand-700 underline">
                      {cit.url}
                    </a>
                  ) : (
                    cit.url
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>

      {/* Feedback */}
      {recDetail?.recommendation_id && (
        <section className="bg-white border border-slate-200 rounded-2xl p-6 space-y-3">
          <h2 className="text-lg font-bold text-slate-900">{t("feedbackTitle")}</h2>
          {feedbackSent ? (
            <p className="text-sm font-semibold text-emerald-700">Thank you for your feedback!</p>
          ) : (
            <form onSubmit={submitFeedback} className="space-y-3">
              <div className="flex gap-2">
                {[1, 2, 3, 4, 5].map((val) => (
                  <button
                    key={val}
                    type="button"
                    onClick={() => setRating(val)}
                    className={`min-h-[44px] min-w-[44px] rounded-xl border font-bold ${
                      rating === val ? "bg-brand-700 text-white border-brand-700" : "border-slate-300"
                    }`}
                  >
                    {val}
                  </button>
                ))}
              </div>
              <input
                type="text"
                placeholder="Optional comment..."
                value={comment}
                onChange={(e) => setComment(e.target.value)}
                className="w-full min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg text-sm"
              />
              <button
                type="submit"
                className="min-h-[44px] px-4 py-2 rounded-xl bg-brand-700 text-white text-sm font-bold"
              >
                Submit Feedback
              </button>
            </form>
          )}
        </section>
      )}
    </div>
  );
}
