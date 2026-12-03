"use client";

import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { API_BASE, apiFetch, getCompareIds, getStoredAuth } from "@/lib/api";

interface ComparedScheme {
  id: string;
  code: string;
  name: string;
  ministry: string;
  level: string;
  state: string | null;
  benefit_type: string;
  benefit_amount: string;
  application_mode: string;
  official_url: string;
  last_verified: string | null;
  documents_required: Array<{ document_name: string }>;
}

export default function ComparePage() {
  const t = useTranslations("compare");
  const [schemes, setSchemes] = useState<ComparedScheme[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    const ids = getCompareIds();
    if (!ids.length) return;
    void apiFetch<{ schemes: ComparedScheme[] }>("/compare", {
      method: "POST",
      body: JSON.stringify({ scheme_ids: ids }),
    })
      .then((res) => setSchemes(res.schemes))
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to compare"));
  }, []);

  async function handleExportPdf() {
    const auth = getStoredAuth();
    const ids = schemes.map((s) => s.id).join(",");
    const resp = await fetch(`${API_BASE}/export/pdf?scheme_ids=${encodeURIComponent(ids)}`, {
      headers: auth ? { Authorization: `Bearer ${auth.access_token}` } : {},
    });
    if (!resp.ok) {
      setError("PDF export requires sign in.");
      return;
    }
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "schemematch-comparison.pdf";
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold text-slate-900">{t("title")}</h1>
        {schemes.length > 0 && (
          <button
            type="button"
            onClick={handleExportPdf}
            className="min-h-[44px] px-4 py-2 rounded-xl bg-brand-700 text-white font-bold text-sm"
          >
            {t("exportPdf")}
          </button>
        )}
      </div>

      {error && <p role="alert" className="text-rose-700 font-semibold text-sm">{error}</p>}

      {!schemes.length ? (
        <div className="bg-white border border-slate-200 rounded-2xl p-6 text-slate-600">
          {t("empty")}
        </div>
      ) : (
        <div className="overflow-x-auto bg-white border border-slate-200 rounded-2xl">
          <table className="min-w-full text-sm text-left">
            <thead className="bg-slate-50 border-b border-slate-200">
              <tr>
                <th className="p-3 font-bold">Attribute</th>
                {schemes.map((s) => (
                  <th key={s.id} className="p-3 font-bold text-brand-700">
                    {s.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              <tr>
                <td className="p-3 font-semibold">Ministry</td>
                {schemes.map((s) => (
                  <td key={s.id} className="p-3">{s.ministry}</td>
                ))}
              </tr>
              <tr>
                <td className="p-3 font-semibold">Level / State</td>
                {schemes.map((s) => (
                  <td key={s.id} className="p-3">{s.level} {s.state ? `(${s.state})` : ""}</td>
                ))}
              </tr>
              <tr>
                <td className="p-3 font-semibold">Benefit</td>
                {schemes.map((s) => (
                  <td key={s.id} className="p-3">{s.benefit_type}: {s.benefit_amount}</td>
                ))}
              </tr>
              <tr>
                <td className="p-3 font-semibold">Application Mode</td>
                {schemes.map((s) => (
                  <td key={s.id} className="p-3">{s.application_mode}</td>
                ))}
              </tr>
              <tr>
                <td className="p-3 font-semibold">Last Verified</td>
                {schemes.map((s) => (
                  <td key={s.id} className="p-3">{s.last_verified ? s.last_verified.slice(0, 10) : "Unverified"}</td>
                ))}
              </tr>
              <tr>
                <td className="p-3 font-semibold">Documents</td>
                {schemes.map((s) => (
                  <td key={s.id} className="p-3">
                    {s.documents_required.map((d) => d.document_name).join(", ") || "Not stated"}
                  </td>
                ))}
              </tr>
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
