"use client";

import { useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { apiFetch, getStoredAuth } from "@/lib/api";

interface ChatTurn {
  role: "user" | "assistant";
  content: string;
  citations?: Array<{ chunk_id: string; doc_title: string; page: number | null; url: string | null }>;
  out_of_scope?: boolean;
}

export default function ChatPage() {
  const t = useTranslations("chat");
  const locale = useLocale();
  const [sessionId] = useState(() => `sess-${Date.now()}`);
  const [input, setInput] = useState("");
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  async function sendMessage(e: React.FormEvent) {
    e.preventDefault();
    if (!input.trim()) return;
    if (!getStoredAuth()) {
      setError("Please sign in to chat with the scheme repository.");
      return;
    }

    const question = input.trim();
    setInput("");
    setError("");
    setTurns((prev) => [...prev, { role: "user", content: question }]);
    setSending(true);
    try {
      const res = await apiFetch<{
        answer: string;
        citations: ChatTurn["citations"];
        out_of_scope: boolean;
      }>(
        "/chat",
        {
          method: "POST",
          body: JSON.stringify({ message: question, session_id: sessionId, language: locale }),
        },
        true
      );
      setTurns((prev) => [
        ...prev,
        {
          role: "assistant",
          content: res.answer,
          citations: res.citations,
          out_of_scope: res.out_of_scope,
        },
      ]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Chat request failed");
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="max-w-3xl mx-auto space-y-4">
      <h1 className="text-2xl font-bold text-slate-900">{t("title")}</h1>

      <div
        aria-live="polite"
        className="bg-white border border-slate-200 rounded-2xl p-4 min-h-[340px] space-y-4"
      >
        {turns.map((turn, idx) => (
          <div
            key={idx}
            className={`p-3 rounded-xl text-sm ${
              turn.role === "user"
                ? "bg-brand-50 text-slate-900 ml-8 border border-brand-200"
                : "bg-slate-50 text-slate-900 mr-8 border border-slate-200"
            }`}
          >
            <p>{turn.content}</p>
            {turn.citations && turn.citations.length > 0 && (
              <div className="mt-2 pt-2 border-t border-slate-200 text-xs text-slate-600 space-y-1">
                {turn.citations.map((c) => (
                  <div key={c.chunk_id}>
                    Source: {c.doc_title} (p.{c.page ?? "?"})
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>

      {error && <p role="alert" className="text-sm font-semibold text-rose-700">{error}</p>}

      <form onSubmit={sendMessage} className="flex gap-2">
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder={t("placeholder")}
          className="flex-1 min-h-[48px] px-4 py-2 border border-slate-300 rounded-xl bg-white"
        />
        <button
          type="submit"
          disabled={sending}
          className="min-h-[48px] px-6 py-2 rounded-xl bg-brand-700 text-white font-bold"
        >
          {t("send")}
        </button>
      </form>
    </div>
  );
}
