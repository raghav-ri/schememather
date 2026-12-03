"use client";

import { useEffect, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { useRouter } from "@/i18n/routing";
import { apiFetch, cacheLastResults, getStoredAuth } from "@/lib/api";

interface ExtractedField {
  field: string;
  value: unknown;
  confidence: number;
  evidence: string;
}

interface FollowUpQuestion {
  field: string;
  question: string;
  options: string[];
}

interface ExtractResponse {
  detected_language: string;
  extracted_profile: Record<string, unknown>;
  field_confidences: Record<string, ExtractedField>;
  follow_up_questions: FollowUpQuestion[];
  missing_mandatory_fields: string[];
  needs_confirmation: boolean;
  prompt_injection_detected: boolean;
}

const GENDERS = ["female", "male", "non_binary"] as const;
const CATEGORIES = ["SC", "ST", "OBC", "General", "EWS"] as const;
const AREAS = ["rural", "semi_urban", "urban"] as const;
const SECTORS = [
  "food_processing",
  "textiles_apparel",
  "handicrafts_artisan",
  "manufacturing",
  "retail_trade",
  "agri_allied",
  "services",
  "it_digital",
] as const;
const STAGES = ["idea", "early_stage", "growing", "micro_existing"] as const;
const DOCS = [
  { code: "aadhaar", label: "Aadhaar Card" },
  { code: "pan", label: "PAN Card" },
  { code: "bank_passbook", label: "Bank Passbook" },
  { code: "udyam_certificate", label: "Udyam Certificate" },
  { code: "caste_certificate", label: "Caste Certificate" },
  { code: "disability_certificate", label: "Disability Certificate (UDID)" },
  { code: "project_report", label: "Project Report (DPR)" },
] as const;

export default function ProfilePage() {
  const t = useTranslations("profile");
  const locale = useLocale();
  const router = useRouter();

  const [tab, setTab] = useState<"guided" | "freetext">("guided");
  const [step, setStep] = useState(1);

  const [gender, setGender] = useState<string>("");
  const [age, setAge] = useState<string>("");
  const [socialCategory, setSocialCategory] = useState<string>("");
  const [isMinority, setIsMinority] = useState(false);
  const [disabilityStatus, setDisabilityStatus] = useState(false);
  const [stateName, setStateName] = useState("Punjab");
  const [district, setDistrict] = useState("");
  const [areaType, setAreaType] = useState<string>("");
  const [businessSector, setBusinessSector] = useState<string>("");
  const [businessStage, setBusinessStage] = useState<string>("");
  const [fundingNeed, setFundingNeed] = useState<string>("");
  const [annualTurnover, setAnnualTurnover] = useState<string>("");
  const [documentsHeld, setDocumentsHeld] = useState<string[]>(["aadhaar"]);

  const [needText, setNeedText] = useState("");
  const [listening, setListening] = useState(false);
  const [extraction, setExtraction] = useState<ExtractResponse | null>(null);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const params = new URLSearchParams(window.location.search);
      if (params.get("mode") === "freetext") {
        setTab("freetext");
      }
    }
  }, []);

  function toggleDoc(code: string) {
    setDocumentsHeld((prev) =>
      prev.includes(code) ? prev.filter((c) => c !== code) : [...prev, code]
    );
  }

  function startVoiceInput() {
    const SpeechRec =
      (window as unknown as Record<string, unknown>).SpeechRecognition ||
      (window as unknown as Record<string, unknown>).webkitSpeechRecognition;
    if (!SpeechRec) {
      setError("Voice input is not supported in this browser. Please type your text.");
      return;
    }
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const recognition = new (SpeechRec as any)();
    recognition.lang = locale === "hi" ? "hi-IN" : locale === "pa" ? "pa-IN" : "en-IN";
    recognition.interimResults = false;
    setListening(true);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    recognition.onresult = (event: any) => {
      const transcript = event.results?.[0]?.[0]?.transcript || "";
      setNeedText((prev) => `${prev} ${transcript}`.trim().slice(0, 1000));
      setListening(false);
    };
    recognition.onerror = () => setListening(false);
    recognition.onend = () => setListening(false);
    recognition.start();
  }

  async function handleExtract() {
    setError("");
    setSubmitting(true);
    try {
      const res = await apiFetch<ExtractResponse>("/profiles/extract", {
        method: "POST",
        body: JSON.stringify({
          text: needText,
          preferred_language: locale === "hi" || locale === "pa" ? locale : undefined,
        }),
      });
      setExtraction(res);
      const p = res.extracted_profile;
      if (typeof p.gender === "string") setGender(p.gender);
      if (typeof p.age === "number") setAge(String(p.age));
      if (typeof p.social_category === "string") setSocialCategory(p.social_category);
      if (typeof p.is_minority === "boolean") setIsMinority(p.is_minority);
      if (typeof p.disability_status === "boolean") setDisabilityStatus(p.disability_status);
      if (typeof p.state === "string") setStateName(p.state);
      if (typeof p.district === "string") setDistrict(p.district);
      if (typeof p.area_type === "string") setAreaType(p.area_type);
      if (typeof p.business_sector === "string") setBusinessSector(p.business_sector);
      if (typeof p.business_stage === "string") setBusinessStage(p.business_stage);
      if (typeof p.funding_need === "number") setFundingNeed(String(p.funding_need));
      if (typeof p.annual_turnover === "number") setAnnualTurnover(String(p.annual_turnover));
      if (Array.isArray(p.documents_held)) setDocumentsHeld(p.documents_held as string[]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Extraction failed");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSaveAndRecommend() {
    setError("");
    const auth = getStoredAuth();
    if (!auth) {
      router.push("/auth");
      return;
    }
    setSubmitting(true);
    try {
      const profile = await apiFetch<{ id: string }>(
        "/profiles",
        {
          method: "POST",
          body: JSON.stringify({
            gender: gender || null,
            age: age ? Number(age) : null,
            social_category: socialCategory || null,
            is_minority: isMinority,
            disability_status: disabilityStatus,
            state: stateName || null,
            district: district || null,
            area_type: areaType || null,
            business_sector: businessSector || null,
            business_stage: businessStage || null,
            funding_need: fundingNeed ? Number(fundingNeed) : null,
            annual_turnover: annualTurnover ? Number(annualTurnover) : null,
            documents_held: documentsHeld,
            need_text: needText || null,
            preferred_language: locale,
            consent_accepted: true,
          }),
        },
        true
      );
      window.localStorage.setItem("schemematch_active_profile_id", profile.id);
      const recs = await apiFetch(
        "/recommendations",
        {
          method: "POST",
          body: JSON.stringify({ profile_id: profile.id, need_text: needText || null }),
        },
        true
      );
      cacheLastResults(recs);
      router.push(`/results?profileId=${profile.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to save profile");
    } finally {
      setSubmitting(false);
    }
  }

  function applyFollowUp(field: string, value: string) {
    if (field === "gender") setGender(value);
    if (field === "age") setAge(value);
    if (field === "social_category") setSocialCategory(value);
    if (field === "state") setStateName(value);
    if (field === "business_sector") setBusinessSector(value);
    if (field === "business_stage") setBusinessStage(value);
    if (field === "funding_need") setFundingNeed(value);
  }

  return (
    <div className="max-w-3xl mx-auto space-y-6">
      <div className="bg-white border border-slate-200 rounded-2xl p-6 shadow-sm">
        <h1 className="text-2xl font-bold text-slate-900">{t("title")}</h1>

        <div className="mt-4 flex flex-wrap gap-2" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={tab === "guided"}
            onClick={() => setTab("guided")}
            className={`min-h-[44px] px-4 py-2 rounded-xl font-semibold text-sm border ${
              tab === "guided"
                ? "bg-brand-700 text-white border-brand-700"
                : "bg-slate-50 text-slate-800 border-slate-300"
            }`}
          >
            {t("modeGuided")}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "freetext"}
            onClick={() => setTab("freetext")}
            className={`min-h-[44px] px-4 py-2 rounded-xl font-semibold text-sm border ${
              tab === "freetext"
                ? "bg-brand-700 text-white border-brand-700"
                : "bg-slate-50 text-slate-800 border-slate-300"
            }`}
          >
            {t("modeFreeText")}
          </button>
        </div>

        {tab === "freetext" ? (
          <div className="mt-6 space-y-4">
            <label htmlFor="need-text-box" className="block text-sm font-medium text-slate-700">
              {t("freeTextHint")}
            </label>
            <textarea
              id="need-text-box"
              maxLength={1000}
              rows={4}
              value={needText}
              onChange={(e) => setNeedText(e.target.value)}
              className="w-full p-3 border border-slate-300 rounded-xl text-base"
            />
            <div className="flex flex-wrap items-center justify-between gap-3">
              <span className="text-xs text-slate-500">{needText.length}/1000</span>
              <div className="flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={startVoiceInput}
                  className="min-h-[44px] px-4 py-2 rounded-xl border border-slate-300 bg-slate-50 font-semibold text-sm"
                >
                  {listening ? t("voiceStop") : t("voiceStart")}
                </button>
                <button
                  type="button"
                  disabled={needText.trim().length < 3 || submitting}
                  onClick={handleExtract}
                  className="min-h-[44px] px-5 py-2 rounded-xl bg-brand-700 text-white font-bold text-sm disabled:opacity-50"
                >
                  {t("extractBtn")}
                </button>
              </div>
            </div>

            {extraction && (
              <div className="mt-6 border-t border-slate-200 pt-5 space-y-4">
                <h2 className="text-lg font-bold text-slate-900">{t("confirmTitle")}</h2>
                <p className="text-sm text-slate-600">{t("confirmHint")}</p>

                <div className="grid sm:grid-cols-2 gap-3">
                  {Object.values(extraction.field_confidences).map((fc) => (
                    <div
                      key={fc.field}
                      className="p-3 rounded-xl border border-slate-200 bg-slate-50"
                    >
                      <div className="flex items-center justify-between text-xs text-slate-500">
                        <span className="font-semibold uppercase">{fc.field}</span>
                        <span>
                          {t("confidence")}: {Math.round(fc.confidence * 100)}%
                        </span>
                      </div>
                      <div className="mt-1 font-bold text-slate-900">
                        {Array.isArray(fc.value) ? fc.value.join(", ") : String(fc.value)}
                      </div>
                    </div>
                  ))}
                </div>

                {extraction.follow_up_questions.length > 0 && (
                  <div className="bg-amber-50 border border-amber-300 rounded-xl p-4 space-y-3">
                    <h3 className="text-sm font-bold text-amber-900">{t("followUpTitle")}</h3>
                    {extraction.follow_up_questions.map((fq) => (
                      <div key={fq.field} className="space-y-1.5">
                        <label className="block text-sm font-semibold text-slate-900">
                          {fq.question}
                        </label>
                        {fq.options.length > 0 ? (
                          <div className="flex flex-wrap gap-2">
                            {fq.options.map((opt) => (
                              <button
                                key={opt}
                                type="button"
                                onClick={() => applyFollowUp(fq.field, opt)}
                                className="min-h-[40px] px-3 py-1 rounded-lg border border-slate-300 bg-white text-xs font-semibold hover:bg-brand-50"
                              >
                                {opt}
                              </button>
                            ))}
                          </div>
                        ) : (
                          <input
                            type="text"
                            onChange={(e) => applyFollowUp(fq.field, e.target.value)}
                            className="w-full min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg bg-white"
                          />
                        )}
                      </div>
                    ))}
                  </div>
                )}

                <button
                  type="button"
                  disabled={submitting}
                  onClick={handleSaveAndRecommend}
                  className="w-full min-h-[48px] rounded-xl bg-emerald-700 text-white font-bold text-base hover:bg-emerald-600"
                >
                  {t("saveAndMatch")}
                </button>
              </div>
            )}
          </div>
        ) : (
          <div className="mt-6 space-y-6">
            <div className="flex gap-2 text-xs font-bold">
              {[1, 2, 3].map((s) => (
                <button
                  key={s}
                  type="button"
                  onClick={() => setStep(s)}
                  className={`flex-1 min-h-[44px] px-2 py-2 rounded-lg border ${
                    step === s
                      ? "bg-brand-50 border-brand-700 text-brand-700"
                      : "bg-slate-50 border-slate-200 text-slate-600"
                  }`}
                >
                  {s === 1 ? t("step1") : s === 2 ? t("step2") : t("step3")}
                </button>
              ))}
            </div>

            {step === 1 && (
              <div className="space-y-4">
                <div>
                  <span className="block text-sm font-semibold mb-2">{t("gender")}</span>
                  <div className="flex flex-wrap gap-2">
                    {GENDERS.map((g) => (
                      <button
                        key={g}
                        type="button"
                        onClick={() => setGender(g)}
                        aria-pressed={gender === g}
                        className={`min-h-[44px] px-4 py-2 rounded-xl border text-sm font-semibold ${
                          gender === g
                            ? "bg-brand-700 text-white border-brand-700"
                            : "bg-white text-slate-800 border-slate-300"
                        }`}
                      >
                        {g}
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <label htmlFor="age-input" className="block text-sm font-semibold mb-1">
                    {t("age")}
                  </label>
                  <input
                    id="age-input"
                    type="number"
                    min={14}
                    max={100}
                    value={age}
                    onChange={(e) => setAge(e.target.value)}
                    className="w-40 min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg"
                  />
                </div>

                <div>
                  <span className="block text-sm font-semibold mb-2">{t("socialCategory")}</span>
                  <div className="flex flex-wrap gap-2">
                    {CATEGORIES.map((c) => (
                      <button
                        key={c}
                        type="button"
                        onClick={() => setSocialCategory(c)}
                        aria-pressed={socialCategory === c}
                        className={`min-h-[44px] px-4 py-2 rounded-xl border text-sm font-semibold ${
                          socialCategory === c
                            ? "bg-brand-700 text-white border-brand-700"
                            : "bg-white text-slate-800 border-slate-300"
                        }`}
                      >
                        {c}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="flex flex-wrap gap-4">
                  <label className="flex items-center gap-2 min-h-[44px] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={isMinority}
                      onChange={(e) => setIsMinority(e.target.checked)}
                      className="h-5 w-5"
                    />
                    <span className="text-sm font-semibold">{t("minority")}</span>
                  </label>
                  <label className="flex items-center gap-2 min-h-[44px] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={disabilityStatus}
                      onChange={(e) => setDisabilityStatus(e.target.checked)}
                      className="h-5 w-5"
                    />
                    <span className="text-sm font-semibold">{t("disability")}</span>
                  </label>
                </div>
              </div>
            )}

            {step === 2 && (
              <div className="space-y-4">
                <div className="grid sm:grid-cols-2 gap-4">
                  <div>
                    <label htmlFor="state-input" className="block text-sm font-semibold mb-1">
                      {t("state")}
                    </label>
                    <input
                      id="state-input"
                      type="text"
                      value={stateName}
                      onChange={(e) => setStateName(e.target.value)}
                      className="w-full min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg"
                    />
                  </div>
                  <div>
                    <label htmlFor="district-input" className="block text-sm font-semibold mb-1">
                      {t("district")}
                    </label>
                    <input
                      id="district-input"
                      type="text"
                      value={district}
                      onChange={(e) => setDistrict(e.target.value)}
                      className="w-full min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg"
                    />
                  </div>
                </div>

                <div>
                  <span className="block text-sm font-semibold mb-2">{t("areaType")}</span>
                  <div className="flex flex-wrap gap-2">
                    {AREAS.map((a) => (
                      <button
                        key={a}
                        type="button"
                        onClick={() => setAreaType(a)}
                        aria-pressed={areaType === a}
                        className={`min-h-[44px] px-4 py-2 rounded-xl border text-sm font-semibold ${
                          areaType === a
                            ? "bg-brand-700 text-white border-brand-700"
                            : "bg-white text-slate-800 border-slate-300"
                        }`}
                      >
                        {a}
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <span className="block text-sm font-semibold mb-2">{t("sector")}</span>
                  <div className="flex flex-wrap gap-2">
                    {SECTORS.map((sec) => (
                      <button
                        key={sec}
                        type="button"
                        onClick={() => setBusinessSector(sec)}
                        aria-pressed={businessSector === sec}
                        className={`min-h-[44px] px-3 py-2 rounded-xl border text-xs font-semibold ${
                          businessSector === sec
                            ? "bg-brand-700 text-white border-brand-700"
                            : "bg-white text-slate-800 border-slate-300"
                        }`}
                      >
                        {sec.replace("_", " ")}
                      </button>
                    ))}
                  </div>
                </div>

                <div>
                  <span className="block text-sm font-semibold mb-2">{t("stage")}</span>
                  <div className="flex flex-wrap gap-2">
                    {STAGES.map((st) => (
                      <button
                        key={st}
                        type="button"
                        onClick={() => setBusinessStage(st)}
                        aria-pressed={businessStage === st}
                        className={`min-h-[44px] px-4 py-2 rounded-xl border text-sm font-semibold ${
                          businessStage === st
                            ? "bg-brand-700 text-white border-brand-700"
                            : "bg-white text-slate-800 border-slate-300"
                        }`}
                      >
                        {st.replace("_", " ")}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            )}

            {step === 3 && (
              <div className="space-y-4">
                <div className="grid sm:grid-cols-2 gap-4">
                  <div>
                    <label htmlFor="funding-input" className="block text-sm font-semibold mb-1">
                      {t("fundingNeed")}
                    </label>
                    <input
                      id="funding-input"
                      type="number"
                      min={0}
                      value={fundingNeed}
                      onChange={(e) => setFundingNeed(e.target.value)}
                      className="w-full min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg"
                    />
                  </div>
                  <div>
                    <label htmlFor="turnover-input" className="block text-sm font-semibold mb-1">
                      {t("turnover")}
                    </label>
                    <input
                      id="turnover-input"
                      type="number"
                      min={0}
                      value={annualTurnover}
                      onChange={(e) => setAnnualTurnover(e.target.value)}
                      className="w-full min-h-[44px] px-3 py-2 border border-slate-300 rounded-lg"
                    />
                  </div>
                </div>

                <div>
                  <span className="block text-sm font-semibold mb-2">{t("documentsHeld")}</span>
                  <div className="flex flex-wrap gap-2">
                    {DOCS.map((doc) => {
                      const active = documentsHeld.includes(doc.code);
                      return (
                        <button
                          key={doc.code}
                          type="button"
                          onClick={() => toggleDoc(doc.code)}
                          aria-pressed={active}
                          className={`min-h-[44px] px-3 py-2 rounded-xl border text-sm font-semibold ${
                            active
                              ? "bg-emerald-700 text-white border-emerald-700"
                              : "bg-white text-slate-800 border-slate-300"
                          }`}
                        >
                          {doc.label}
                        </button>
                      );
                    })}
                  </div>
                </div>
              </div>
            )}

            {error && (
              <p role="alert" className="text-sm font-semibold text-rose-700">
                {error}
              </p>
            )}

            <div className="flex justify-between pt-4 border-t border-slate-200">
              <button
                type="button"
                disabled={step === 1}
                onClick={() => setStep((s) => Math.max(1, s - 1))}
                className="min-h-[44px] px-5 py-2 rounded-xl border border-slate-300 font-semibold disabled:opacity-40"
              >
                {t("back")}
              </button>
              {step < 3 ? (
                <button
                  type="button"
                  onClick={() => setStep((s) => Math.min(3, s + 1))}
                  className="min-h-[44px] px-5 py-2 rounded-xl bg-brand-700 text-white font-bold"
                >
                  {t("next")}
                </button>
              ) : (
                <button
                  type="button"
                  disabled={submitting}
                  onClick={handleSaveAndRecommend}
                  className="min-h-[48px] px-6 py-2 rounded-xl bg-emerald-700 text-white font-bold"
                >
                  {t("saveAndMatch")}
                </button>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
