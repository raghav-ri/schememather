"use client";

import { useEffect, useState } from "react";
import { useTranslations } from "next-intl";
import { Link } from "@/i18n/routing";
import {
  API_BASE,
  apiFetch,
  cacheOfflineSaved,
  getOfflineSaved,
  getStoredAuth,
} from "@/lib/api";

interface SavedItem {
  scheme_id: string;
  code: string;
  name: string;
  benefit_type: string;
  benefit_amount: string;
  status: string;
  last_verified: string | null;
}

interface NotificationItem {
  id: string;
  title: string;
  message: string;
  created_at: string;
}

export default function SavedPage() {
  const t = useTranslations("saved");
  const [items, setItems] = useState<SavedItem[]>([]);
  const [alerts, setAlerts] = useState<NotificationItem[]>([]);
  const [offlineNotice, setOfflineNotice] = useState(false);

  useEffect(() => {
    const cached = getOfflineSaved<SavedItem>();
    if (cached.length) setItems(cached);

    if (!getStoredAuth()) return;
    void apiFetch<SavedItem[]>("/saved", {}, true)
      .then((res) => {
        setItems(res);
        cacheOfflineSaved(res);
      })
      .catch(() => {
        setOfflineNotice(true);
      });

    void apiFetch<NotificationItem[]>("/me/notifications", {}, true)
      .then(setAlerts)
      .catch(() => {});
  }, []);

  async function removeSaved(schemeId: string) {
    await apiFetch(`/saved/${schemeId}`, { method: "DELETE" }, true);
    const updated = items.filter((i) => i.scheme_id !== schemeId);
    setItems(updated);
    cacheOfflineSaved(updated);
  }

  async function exportPdf() {
    const auth = getStoredAuth();
    if (!auth) return;
    const resp = await fetch(`${API_BASE}/export/pdf`, {
      headers: { Authorization: `Bearer ${auth.access_token}` },
    });
    if (!resp.ok) return;
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "schemematch-saved-schemes.pdf";
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold text-slate-900">{t("title")}</h1>
        <button
          type="button"
          onClick={exportPdf}
          className="min-h-[44px] px-4 py-2 rounded-xl bg-brand-700 text-white font-bold text-sm"
        >
          {t("exportPdf")}
        </button>
      </div>

      {offlineNotice && (
        <p className="text-xs font-semibold text-amber-800 bg-amber-50 p-3 rounded-xl border border-amber-200">
          {t("offlineReady")}
        </p>
      )}

      {alerts.length > 0 && (
        <section className="bg-amber-50 border border-amber-300 rounded-2xl p-4 space-y-2">
          <h2 className="text-sm font-bold text-amber-950">{t("alerts")}</h2>
          {alerts.map((a) => (
            <div key={a.id} className="text-xs text-amber-900">
              <strong>{a.title}:</strong> {a.message}
            </div>
          ))}
        </section>
      )}

      <div className="grid sm:grid-cols-2 gap-4">
        {items.map((item) => (
          <div key={item.scheme_id} className="bg-white border border-slate-200 rounded-2xl p-5 space-y-3">
            <h2 className="text-lg font-bold text-slate-900">{item.name}</h2>
            <p className="text-sm text-slate-700">
              {item.benefit_type}: {item.benefit_amount}
            </p>
            <div className="flex gap-2">
              <Link
                href={`/schemes/${item.scheme_id}`}
                className="min-h-[44px] inline-flex items-center px-4 py-2 rounded-xl bg-brand-700 text-white text-sm font-bold"
              >
                Open
              </Link>
              <button
                type="button"
                onClick={() => removeSaved(item.scheme_id)}
                className="min-h-[44px] px-4 py-2 rounded-xl border border-rose-300 text-rose-700 text-sm font-semibold"
              >
                Remove
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
