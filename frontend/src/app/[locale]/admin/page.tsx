"use client";

import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { apiFetch, getStoredAuth } from "@/lib/api";

interface ReviewItem {
  scheme_id: string;
  code: string;
  name: string;
  status: string;
  to_verify_fields: string[];
  reasons: string[];
}

interface AdminScheme {
  id: string;
  code: string;
  name: string;
  status: string;
  version: number;
  to_verify_fields: string[];
}

interface AdminMetrics {
  total_recommendations: number;
  average_rating: number | null;
  flagged_count: number;
  p95_latency_ms: number | null;
  pending_review_count: number;
  flagged_answers: Array<{
    feedback_id: string;
    recommendation_id: string;
    rating: number;
    comment: string | null;
  }>;
  latest_evaluation_run: {
    run_name: string;
    system_variant: string;
    metrics: Record<string, unknown>;
  } | null;
}

export default function AdminDashboardPage() {
  const t = useTranslations("admin");
  const [queue, setQueue] = useState<ReviewItem[]>([]);
  const [schemes, setSchemes] = useState<AdminScheme[]>([]);
  const [metrics, setMetrics] = useState<AdminMetrics | null>(null);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [level, setLevel] = useState<"central" | "state">("central");
  const [stateName, setStateName] = useState("");
  const [statusMsg, setStatusMsg] = useState("");
  const [error, setError] = useState("");

  async function loadAdminData() {
    if (!getStoredAuth()) return;
    try {
      const [q, s, m] = await Promise.all([
        apiFetch<ReviewItem[]>("/admin/review-queue", {}, true),
        apiFetch<AdminScheme[]>("/admin/schemes", {}, true),
        apiFetch<AdminMetrics>("/admin/metrics", {}, true),
      ]);
      setQueue(q);
      setSchemes(s);
      setMetrics(m);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Admin access required");
    }
  }

  useEffect(() => {
    void loadAdminData();
  }, []);

  async function verifyScheme(id: string) {
    await apiFetch(`/admin/schemes/${id}/verify`, { method: "POST" }, true);
    setStatusMsg("Scheme marked verified.");
    await loadAdminData();
  }

  async function toggleStatus(s: AdminScheme) {
    const action = s.status === "active" ? "deactivate" : "activate";
    await apiFetch(`/admin/schemes/${s.id}/${action}`, { method: "POST" }, true);
    setStatusMsg(`Scheme ${action}d.`);
    await loadAdminData();
  }

  async function createScheme(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await apiFetch(
        "/admin/schemes",
        {
          method: "POST",
          body: JSON.stringify({
            code,
            name,
            level,
            state: stateName || null,
          }),
        },
        true
      );
      setCode("");
      setName("");
      setStatusMsg("Scheme created (unprovided fields marked TO_VERIFY).");
      await loadAdminData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Create failed");
    }
  }

  async function triggerReindex() {
    const res = await apiFetch<{ processed: number; indexed: number }>("/admin/reindex", { method: "POST" }, true);
    setStatusMsg(`Reindexed ${res.indexed}/${res.processed} source documents.`);
  }

  async function triggerLinkCheck() {
    const res = await apiFetch<Array<{ ok: boolean }>>("/admin/links/check", { method: "POST" }, true);
    setStatusMsg(`Checked ${res.length} links.`);
    await loadAdminData();
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold text-slate-900">{t("title")}</h1>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={triggerLinkCheck}
            className="min-h-[44px] px-4 py-2 rounded-xl border border-slate-300 bg-white font-semibold text-sm"
          >
            {t("checkLinks")}
          </button>
          <button
            type="button"
            onClick={triggerReindex}
            className="min-h-[44px] px-4 py-2 rounded-xl bg-brand-700 text-white font-bold text-sm"
          >
            {t("reindex")}
          </button>
        </div>
      </div>

      {statusMsg && <p className="p-3 rounded-xl bg-emerald-50 text-emerald-900 text-sm font-semibold">{statusMsg}</p>}
      {error && <p role="alert" className="p-3 rounded-xl bg-rose-50 text-rose-800 text-sm font-semibold">{error}</p>}

      {metrics && (
        <section aria-label="System Metrics" className="grid grid-cols-2 sm:grid-cols-5 gap-3">
          <div className="bg-white border border-slate-200 rounded-xl p-4">
            <div className="text-xs text-slate-500">Recommendations</div>
            <div className="text-2xl font-extrabold text-slate-900">{metrics.total_recommendations}</div>
          </div>
          <div className="bg-white border border-slate-200 rounded-xl p-4">
            <div className="text-xs text-slate-500">Avg Rating</div>
            <div className="text-2xl font-extrabold text-slate-900">{metrics.average_rating ?? "-"}</div>
          </div>
          <div className="bg-white border border-slate-200 rounded-xl p-4">
            <div className="text-xs text-slate-500">p95 Latency</div>
            <div className="text-2xl font-extrabold text-slate-900">
              {metrics.p95_latency_ms !== null ? `${metrics.p95_latency_ms} ms` : "-"}
            </div>
          </div>
          <div className="bg-white border border-slate-200 rounded-xl p-4">
            <div className="text-xs text-slate-500">Flagged Answers</div>
            <div className="text-2xl font-extrabold text-rose-700">{metrics.flagged_count}</div>
          </div>
          <div className="bg-white border border-slate-200 rounded-xl p-4">
            <div className="text-xs text-slate-500">Latest Eval</div>
            <div className="text-sm font-bold text-brand-700 truncate">
              {metrics.latest_evaluation_run?.run_name || "No run yet"}
            </div>
          </div>
        </section>
      )}

      {/* Create Scheme */}
      <form onSubmit={createScheme} className="bg-white border border-slate-200 rounded-2xl p-5 grid sm:grid-cols-5 gap-3">
        <input
          type="text"
          required
          placeholder="Code (e.g. PB_NEW)"
          value={code}
          onChange={(e) => setCode(e.target.value)}
          className="min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg text-sm"
        />
        <input
          type="text"
          required
          placeholder="Scheme Name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          className="sm:col-span-2 min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg text-sm"
        />
        <select
          value={level}
          onChange={(e) => setLevel(e.target.value as "central" | "state")}
          className="min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg bg-white text-sm"
        >
          <option value="central">Central</option>
          <option value="state">State</option>
        </select>
        <button type="submit" className="min-h-[44px] px-4 py-2 rounded-xl bg-brand-700 text-white font-bold text-sm">
          {t("createScheme")}
        </button>
        <input
          type="text"
          placeholder="State (if state-level)"
          value={stateName}
          onChange={(e) => setStateName(e.target.value)}
          className="sm:col-span-2 min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg text-sm"
        />
      </form>

      {/* Review Queue */}
      <section className="bg-white border border-slate-200 rounded-2xl p-5 space-y-3">
        <h2 className="text-lg font-bold text-slate-900">
          {t("reviewQueue")} ({queue.length})
        </h2>
        <div className="space-y-2">
          {queue.map((item) => (
            <div key={item.scheme_id} className="p-3 rounded-xl border border-amber-300 bg-amber-50 flex flex-wrap items-center justify-between gap-3">
              <div>
                <div className="font-bold text-slate-900">{item.name} ({item.code})</div>
                <div className="text-xs text-amber-900">{item.reasons.join(" • ")}</div>
              </div>
              <button
                type="button"
                onClick={() => verifyScheme(item.scheme_id)}
                className="min-h-[44px] px-4 py-2 rounded-xl bg-emerald-700 text-white text-xs font-bold"
              >
                {t("verifyNow")}
              </button>
            </div>
          ))}
        </div>
      </section>

      {/* All Schemes */}
      <section className="bg-white border border-slate-200 rounded-2xl p-5 space-y-3">
        <h2 className="text-lg font-bold text-slate-900">Repository ({schemes.length})</h2>
        <div className="space-y-2">
          {schemes.map((s) => (
            <div key={s.id} className="p-3 rounded-xl border border-slate-200 flex flex-wrap items-center justify-between gap-2 text-sm">
              <div>
                <span className="font-bold">{s.name}</span>{" "}
                <span className="text-xs text-slate-500">v{s.version} • {s.status}</span>
                {s.to_verify_fields.length > 0 && (
                  <span className="ml-2 px-2 py-0.5 rounded bg-amber-100 text-amber-900 text-xs font-bold">
                    {s.to_verify_fields.length} {t("toVerify")}
                  </span>
                )}
              </div>
              <button
                type="button"
                onClick={() => toggleStatus(s)}
                className="min-h-[44px] px-4 py-2 rounded-xl border border-slate-300 text-xs font-bold"
              >
                {s.status === "active" ? t("deactivate") : t("activate")}
              </button>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
