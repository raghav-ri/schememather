export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

export interface AuthUser {
  id: string;
  email: string | null;
  phone: string | null;
  full_name: string;
  role: "entrepreneur" | "helper" | "admin";
  preferred_language: string;
  consent_at: string | null;
}

export interface TokenBundle {
  access_token: string;
  refresh_token: string;
  expires_in: number;
  user: AuthUser;
}

const TOKEN_KEY = "schemematch_tokens";
const CONSENT_KEY = "schemematch_consent_at";
const OFFLINE_SAVED_KEY = "schemematch_offline_saved";
const COMPARE_KEY = "schemematch_compare_ids";
const LAST_RESULTS_KEY = "schemematch_last_results";

export function getStoredAuth(): TokenBundle | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(TOKEN_KEY);
    return raw ? (JSON.parse(raw) as TokenBundle) : null;
  } catch {
    return null;
  }
}

export function setStoredAuth(bundle: TokenBundle | null): void {
  if (typeof window === "undefined") return;
  if (!bundle) {
    window.localStorage.removeItem(TOKEN_KEY);
  } else {
    window.localStorage.setItem(TOKEN_KEY, JSON.stringify(bundle));
  }
}

export function getConsentAccepted(): boolean {
  if (typeof window === "undefined") return false;
  return Boolean(window.localStorage.getItem(CONSENT_KEY));
}

export function setConsentAccepted(): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(CONSENT_KEY, new Date().toISOString());
}

export function getCompareIds(): string[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(COMPARE_KEY);
    return raw ? (JSON.parse(raw) as string[]) : [];
  } catch {
    return [];
  }
}

export function toggleCompareId(schemeId: string): string[] {
  const current = getCompareIds();
  let updated: string[];
  if (current.includes(schemeId)) {
    updated = current.filter((id) => id !== schemeId);
  } else {
    if (current.length >= 4) {
      updated = [...current.slice(1), schemeId];
    } else {
      updated = [...current, schemeId];
    }
  }
  if (typeof window !== "undefined") {
    window.localStorage.setItem(COMPARE_KEY, JSON.stringify(updated));
  }
  return updated;
}

export function cacheOfflineSaved(items: unknown[]): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(OFFLINE_SAVED_KEY, JSON.stringify(items));
}

export function getOfflineSaved<T>(): T[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(OFFLINE_SAVED_KEY);
    return raw ? (JSON.parse(raw) as T[]) : [];
  } catch {
    return [];
  }
}

export function cacheLastResults(data: unknown): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(LAST_RESULTS_KEY, JSON.stringify(data));
}

export function getCachedLastResults<T>(): T | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(LAST_RESULTS_KEY);
    return raw ? (JSON.parse(raw) as T) : null;
  } catch {
    return null;
  }
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
  requireAuth = false
): Promise<T> {
  const auth = getStoredAuth();
  const headers = new Headers(options.headers || {});
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (auth?.access_token) {
    headers.set("Authorization", `Bearer ${auth.access_token}`);
  } else if (requireAuth) {
    throw new Error("Please sign in to perform this action.");
  }

  const resp = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (resp.status === 401 && auth?.refresh_token) {
    // Attempt silent token refresh once
    const refreshResp = await fetch(`${API_BASE}/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: auth.refresh_token }),
    });
    if (refreshResp.ok) {
      const nextBundle = (await refreshResp.json()) as TokenBundle;
      setStoredAuth(nextBundle);
      headers.set("Authorization", `Bearer ${nextBundle.access_token}`);
      const retry = await fetch(`${API_BASE}${path}`, { ...options, headers });
      if (!retry.ok) {
        const err = await retry.json().catch(() => ({ detail: retry.statusText }));
        throw new Error(err.detail || "Request failed");
      }
      if (retry.status === 204) return undefined as T;
      return (await retry.json()) as T;
    } else {
      setStoredAuth(null);
    }
  }

  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }));
    throw new Error(
      typeof err.detail === "string" ? err.detail : JSON.stringify(err.detail || resp.statusText)
    );
  }
  if (resp.status === 204) return undefined as T;
  return (await resp.json()) as T;
}
