"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { useRouter } from "@/i18n/routing";
import {
  apiFetch,
  getStoredAuth,
  setConsentAccepted,
  setStoredAuth,
  TokenBundle,
} from "@/lib/api";

export default function AuthPage() {
  const t = useTranslations("auth");
  const tLand = useTranslations("landing");
  const router = useRouter();
  const existing = getStoredAuth();

  const [mode, setMode] = useState<"login" | "register">("login");
  const [identifier, setIdentifier] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<"entrepreneur" | "helper">("entrepreneur");
  const [consent, setConsent] = useState(true);
  const [error, setError] = useState("");
  const [statusMsg, setStatusMsg] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      let bundle: TokenBundle;
      if (mode === "login") {
        bundle = await apiFetch<TokenBundle>("/auth/login", {
          method: "POST",
          body: JSON.stringify({ identifier, password }),
        });
      } else {
        if (!consent) {
          throw new Error(tLand("consentRequired"));
        }
        bundle = await apiFetch<TokenBundle>("/auth/register", {
          method: "POST",
          body: JSON.stringify({
            email: email || null,
            phone: phone || null,
            full_name: fullName,
            password,
            role,
            consent_accepted: consent,
          }),
        });
        setConsentAccepted();
      }
      setStoredAuth(bundle);
      router.push(bundle.user.role === "admin" ? "/admin" : bundle.user.role === "helper" ? "/helper" : "/profile");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setLoading(false);
    }
  }

  async function handleExportData() {
    setError("");
    try {
      const data = await apiFetch<Record<string, unknown>>("/me/export", {}, true);
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "schemematch-my-data.json";
      a.click();
      URL.revokeObjectURL(url);
      setStatusMsg("Your personal data export has been downloaded.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Export failed");
    }
  }

  async function handleDeleteAccount() {
    if (!window.confirm("Permanently delete your account and all profiles? This cannot be undone.")) {
      return;
    }
    try {
      await apiFetch("/me", { method: "DELETE" }, true);
      setStoredAuth(null);
      router.push("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    }
  }

  return (
    <div className="max-w-lg mx-auto space-y-6">
      <div className="bg-white border border-slate-200 rounded-2xl p-6 shadow-sm">
        <h1 className="text-2xl font-bold text-slate-900">
          {mode === "login" ? t("loginTitle") : t("registerTitle")}
        </h1>

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          {mode === "login" ? (
            <div>
              <label className="block text-sm font-semibold text-slate-800 mb-1" htmlFor="login-id">
                {t("identifier")}
              </label>
              <input
                id="login-id"
                type="text"
                required
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
                className="w-full min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg"
              />
            </div>
          ) : (
            <>
              <div>
                <label className="block text-sm font-semibold text-slate-800 mb-1" htmlFor="reg-name">
                  {t("fullName")}
                </label>
                <input
                  id="reg-name"
                  type="text"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  className="w-full min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg"
                />
              </div>
              <div>
                <label className="block text-sm font-semibold text-slate-800 mb-1" htmlFor="reg-email">
                  {t("email")}
                </label>
                <input
                  id="reg-email"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="w-full min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg"
                />
              </div>
              <div>
                <label className="block text-sm font-semibold text-slate-800 mb-1" htmlFor="reg-phone">
                  {t("phone")}
                </label>
                <input
                  id="reg-phone"
                  type="tel"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="9876543210"
                  className="w-full min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg"
                />
              </div>
              <div>
                <label className="block text-sm font-semibold text-slate-800 mb-1" htmlFor="reg-role">
                  {t("role")}
                </label>
                <select
                  id="reg-role"
                  value={role}
                  onChange={(e) => setRole(e.target.value as "entrepreneur" | "helper")}
                  className="w-full min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg bg-white"
                >
                  <option value="entrepreneur">{t("roleEntrepreneur")}</option>
                  <option value="helper">{t("roleHelper")}</option>
                </select>
              </div>
            </>
          )}

          <div>
            <label className="block text-sm font-semibold text-slate-800 mb-1" htmlFor="auth-pass">
              {t("password")}
            </label>
            <input
              id="auth-pass"
              type="password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg"
            />
          </div>

          {mode === "register" && (
            <label className="flex items-start gap-3 cursor-pointer min-h-[44px]">
              <input
                type="checkbox"
                checked={consent}
                onChange={(e) => setConsent(e.target.checked)}
                className="mt-1 h-5 w-5 rounded border-slate-400"
              />
              <span className="text-sm text-slate-800">{tLand("consentAccept")}</span>
            </label>
          )}

          {error && (
            <p role="alert" className="text-sm font-semibold text-rose-700">
              {error}
            </p>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full min-h-[48px] bg-brand-700 text-white font-bold rounded-xl hover:bg-brand-600 disabled:opacity-60"
          >
            {loading ? "..." : mode === "login" ? t("submitLogin") : t("submitRegister")}
          </button>
        </form>

        <div className="mt-4 text-center">
          <button
            type="button"
            onClick={() => {
              setError("");
              setMode(mode === "login" ? "register" : "login");
            }}
            className="min-h-[44px] text-sm font-semibold text-brand-700 hover:underline"
          >
            {mode === "login" ? t("switchToRegister") : t("switchToLogin")}
          </button>
        </div>
      </div>

      {existing && (
        <div className="bg-white border border-slate-200 rounded-2xl p-6 space-y-3">
          <h2 className="text-base font-bold text-slate-900">
            DPDP Privacy Controls ({existing.user.full_name})
          </h2>
          {statusMsg && <p className="text-sm text-emerald-800 font-medium">{statusMsg}</p>}
          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              onClick={handleExportData}
              className="min-h-[44px] px-4 py-2 rounded-lg border border-brand-700 text-brand-700 font-semibold text-sm"
            >
              Export My Data (JSON)
            </button>
            <button
              type="button"
              onClick={handleDeleteAccount}
              className="min-h-[44px] px-4 py-2 rounded-lg border border-rose-700 text-rose-700 font-semibold text-sm"
            >
              Delete My Account &amp; Data
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
