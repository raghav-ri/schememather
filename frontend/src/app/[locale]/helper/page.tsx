"use client";

import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { useRouter } from "@/i18n/routing";
import { apiFetch, getStoredAuth } from "@/lib/api";

interface ClientProfile {
  id: string;
  profile_name: string | null;
  state: string | null;
  business_sector: string | null;
  funding_need: number | null;
  missing_mandatory_fields: string[];
}

export default function HelperDashboardPage() {
  const t = useTranslations("helper");
  const router = useRouter();
  const [profiles, setProfiles] = useState<ClientProfile[]>([]);
  const [clientName, setClientName] = useState("");
  const [stateVal, setStateVal] = useState("Punjab");
  const [sector, setSector] = useState("food_processing");
  const [csvMsg, setCsvMsg] = useState("");
  const [error, setError] = useState("");

  async function loadProfiles() {
    if (!getStoredAuth()) return;
    try {
      const res = await apiFetch<ClientProfile[]>("/profiles", {}, true);
      setProfiles(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load client profiles");
    }
  }

  useEffect(() => {
    void loadProfiles();
  }, []);

  async function createClientProfile(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await apiFetch(
        "/profiles",
        {
          method: "POST",
          body: JSON.stringify({
            profile_name: clientName,
            state: stateVal,
            business_sector: sector,
            is_helper_managed: true,
            consent_accepted: true,
          }),
        },
        true
      );
      setClientName("");
      await loadProfiles();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create profile");
    }
  }

  async function handleCsvUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setError("");
    setCsvMsg("");
    try {
      const formData = new FormData();
      formData.append("file", file);
      const res = await apiFetch<{ imported_count: number; error_count: number }>(
        "/profiles/bulk-csv?run_recommendations=true",
        { method: "POST", body: formData },
        true
      );
      setCsvMsg(`Imported ${res.imported_count} profiles (${res.error_count} errors).`);
      await loadProfiles();
    } catch (err) {
      setError(err instanceof Error ? err.message : "CSV import failed");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">{t("title")}</h1>
          <p className="text-sm text-slate-600">{t("subtitle")}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <label className="min-h-[44px] inline-flex items-center px-4 py-2 rounded-xl border border-brand-700 text-brand-700 font-semibold text-sm cursor-pointer">
            Import CSV Bulk
            <input type="file" accept=".csv" onChange={handleCsvUpload} className="sr-only" />
          </label>
          <button
            type="button"
            onClick={() => window.print()}
            className="min-h-[44px] px-4 py-2 rounded-xl border border-slate-300 bg-white font-semibold text-sm"
          >
            {t("printChecklist")}
          </button>
        </div>
      </div>

      {csvMsg && <p className="p-3 rounded-xl bg-emerald-50 text-emerald-900 text-sm font-semibold">{csvMsg}</p>}

      <form
        onSubmit={createClientProfile}
        className="bg-white border border-slate-200 rounded-2xl p-5 grid sm:grid-cols-4 gap-3"
      >
        <input
          type="text"
          required
          placeholder="Entrepreneur Name"
          value={clientName}
          onChange={(e) => setClientName(e.target.value)}
          className="min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg text-sm"
        />
        <input
          type="text"
          placeholder="State"
          value={stateVal}
          onChange={(e) => setStateVal(e.target.value)}
          className="min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg text-sm"
        />
        <input
          type="text"
          placeholder="Sector"
          value={sector}
          onChange={(e) => setSector(e.target.value)}
          className="min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg text-sm"
        />
        <button
          type="submit"
          className="min-h-[44px] px-4 py-2 rounded-xl bg-brand-700 text-white font-bold text-sm"
        >
          {t("createClient")}
        </button>
      </form>

      {error && <p role="alert" className="text-sm font-semibold text-rose-700">{error}</p>}

      <div className="grid sm:grid-cols-2 gap-4">
        {profiles.map((p) => (
          <div key={p.id} className="bg-white border border-slate-200 rounded-2xl p-5 space-y-2">
            <h2 className="text-lg font-bold text-slate-900">
              {p.profile_name || "Entrepreneur Profile"}
            </h2>
            <p className="text-sm text-slate-600">
              {p.state || "-"} • {p.business_sector || "-"}
            </p>
            <p className="text-xs text-amber-800">
              Missing mandatory fields: {p.missing_mandatory_fields.length}
            </p>
            <button
              type="button"
              onClick={() => {
                window.localStorage.setItem("schemematch_active_profile_id", p.id);
                router.push(`/results?profileId=${p.id}`);
              }}
              className="min-h-[44px] px-4 py-2 rounded-xl bg-brand-700 text-white text-sm font-bold"
            >
              Run Recommendations
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
