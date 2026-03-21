import { Job } from "@/components/dashboard/JobCard";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL;

// ---------------------------------------------------------------------------
// Types / Interfaces
// ---------------------------------------------------------------------------

export interface UserProfile {
  full_name?: string;
  headline?: string;
  about?: string;
  location?: string;
  country?: string;
  experience_years?: number | string;
  work_type?: string;
  salary_expectation?: { min?: number | string; max?: number | string };
  links?: { github?: string; linkedin?: string; portfolio?: string };
  preferences?: { prefer_internships?: boolean; country?: string };
  avatar_url?: string;
  resume_url?: string;
  [key: string]: unknown;
}

export interface UserSkills {
  skills: string[];
  email?: string;
  profile?: UserProfile;
}

export interface RoleMatch {
  role: string;
  score: number;
  missing?: string[];
  description?: string;
}

export interface UIRoleMatch {
  role: string;
  compatibility: number;
  missingSkills: string[];
  matchedSkills: string[];
  description: string;
}

export interface SkillCategory {
  name: string;
  current: number;
  required: number;
}

export interface AnalysisResult {
  roleMatches: UIRoleMatch[];
  bestRole: string;
  skillCategories: SkillCategory[];
  readinessPercentage: number;
  recommendedSkills: string[];
}

export interface InsightResponse {
  one_line: string;
  data: {
    role: string;
    current_score: number;
    target_score: number;
    missing: string[];
    next_steps: {
      skill: string;
      why: string;
      resource: { title: string; type: string; url: string };
    }[];
  };
}

export interface JobsResponse {
  jobs?: Job[];
  items?: Job[];
  total: number;
  page: number;
  pages?: number;
  limit?: number;
}

export interface LoginCredentials {
  email: string;
  password: string;
}

export interface SignupData {
  email: string;
  password: string;
  full_name: string;
  country?: string;
}

// ---------------------------------------------------------------------------
// Core request helper — advanced production version
// ---------------------------------------------------------------------------

interface ApiRequestOptions {
  url: string;
  method?: string;
  body?: unknown | FormData;
  token?: string | null;
  /** Skip 401 token-clear + logging guard (use for /auth/login, /auth/register) */
  isAuthEndpoint?: boolean;
  /** External AbortSignal for component-level cancellation */
  signal?: AbortSignal;
  /** Per-request timeout in ms (default 8000, set 0 to disable) */
  timeoutMs?: number;
  /** Skip GET response cache even if one exists */
  noCache?: boolean;
  /**
   * Request priority hint.
   * high   — bypasses GET cache (auth/profile — always fresh)
   * normal — standard 30s GET cache (default)
   * low    — extended 2-minute GET cache (heavy AI calls: chat, insights)
   */
  priority?: "high" | "normal" | "low";
}

/** Shape of a FastAPI error body */
interface ErrBody {
  detail?: string;
  message?: string;
}

// ---------------------------------------------------------------------------
// Config
// ---------------------------------------------------------------------------

const MAX_RETRIES   = 2;
const BASE_DELAY_MS = 500;  // exponential backoff: 500ms, 1000ms

/** HTTP status codes that are safe to retry (server-side transient errors) */
const RETRYABLE_STATUSES = new Set([502, 503, 504]);

// ---------------------------------------------------------------------------
// State: deduplication, loading counter, GET cache
// ---------------------------------------------------------------------------

/** In-flight request map — key → Promise<unknown>. Prevents duplicate requests. */
const _inFlight = new Map<string, Promise<unknown>>();

/** Count of active requests (incremented on start, decremented on settle) */
let _activeCount = 0;

/** Expose for components: true while any apiRequest is outstanding */
export const isLoading = () => _activeCount > 0;

interface CacheEntry<T> { data: T; expiresAt: number }

const CACHE_TTL_MS        = 30_000;   // normal  priority: 30s
const CACHE_TTL_LOW_MS    = 120_000;  // low     priority: 2 min
const MAX_CACHE_SIZE      = 50;       // LRU cap — evict oldest on overflow

/** 30-second (default) GET response cache with LRU eviction */
const _cache = new Map<string, CacheEntry<unknown>>();

/** Insert into cache, evicting the oldest entry if over MAX_CACHE_SIZE */
function cacheSet(key: string, entry: CacheEntry<unknown>): void {
  if (_cache.size >= MAX_CACHE_SIZE) {
    // Map preserves insertion order — first key is the oldest
    const oldestKey = _cache.keys().next().value;
    if (oldestKey !== undefined) _cache.delete(oldestKey);
  }
  _cache.set(key, entry);
}

/**
 * Invalidate cache entries whose key contains `pattern`.
 * Call after mutations that affect a resource:
 *   invalidateCache("/api/v1/insights")
 *   invalidateCache("/api/v1/auth/me")
 */
export function invalidateCache(pattern: string): void {
  for (const key of _cache.keys()) {
    if (key.includes(pattern)) _cache.delete(key);
  }
}

/**
 * Debug snapshot for development tooling.
 * Usage: console.table(getDebugInfo())
 */
export function getDebugInfo() {
  return {
    activeRequests:  _activeCount,
    inFlightCount:   _inFlight.size,
    inFlightKeys:    Array.from(_inFlight.keys()),
    cacheSize:       _cache.size,
    cacheMaxSize:    MAX_CACHE_SIZE,
    cacheKeys:       Array.from(_cache.entries()).map(([k, v]) => ({
      key: k,
      expiresInMs: Math.max(0, v.expiresAt - Date.now()),
    })),
  };
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/** Parse JSON from a Response without throwing. Returns {} on parse failure. */
async function safeJson<T = Record<string, unknown>>(response: Response): Promise<T> {
  try {
    return (await response.json()) as T;
  } catch {
    return {} as T;
  }
}

/** Simple hash for deduplication / cache key of a request body */
function hashBody(body: unknown): string {
  if (body === undefined || body === null) return "";
  if (body instanceof FormData) return "[FormData]";
  try { return JSON.stringify(body); } catch { return "[unstringifiable]"; }
}

/** Build a stable key for dedup / cache */
function requestKey(method: string, url: string, body: unknown): string {
  return `${method}:${url}:${hashBody(body)}`;
}

/** Structured log entry printed on every request completion */
function logRequest(entry: {
  request_id: string;
  method: string;
  url: string;
  status: number | "timeout" | "network" | "cancelled";
  latency_ms: number;
  attempt: number;
  error?: string;
}) {
  if (entry.error) {
    console.error("[api]", entry);
  } else {
    console.debug("[api]", entry);
  }
}

/** Short random 6-char ID for correlating log lines */
function makeRequestId(): string {
  return Math.random().toString(36).slice(2, 8);
}

/** Exponential backoff delay */
const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms));

// ---------------------------------------------------------------------------
// Core: single fetch attempt (no retry logic here)
// ---------------------------------------------------------------------------

async function fetchOnce<T>(
  options: ApiRequestOptions,
  requestId: string,
  attempt: number,
  startTime: number,
): Promise<T> {
  const {
    url,
    method = "GET",
    body,
    token,
    isAuthEndpoint = false,
    signal: externalSignal,
    timeoutMs = 8000,
  } = options;

  const headers: Record<string, string> = {};
  const authToken = token ?? localStorage.getItem("token");
  if (authToken) headers["Authorization"] = `Bearer ${authToken}`;

  const isFormData = body instanceof FormData;
  if (body && !isFormData) headers["Content-Type"] = "application/json";

  // Timeout controller merged with optional external signal
  const timeoutCtrl = new AbortController();
  let timeoutId: ReturnType<typeof setTimeout> | undefined;
  if (timeoutMs > 0) timeoutId = setTimeout(() => timeoutCtrl.abort(), timeoutMs);

  const signals: AbortSignal[] = [timeoutCtrl.signal];
  if (externalSignal) signals.push(externalSignal);
  const signal =
    signals.length === 1
      ? signals[0]
      : (() => {
          const c = new AbortController();
          signals.forEach((s) => s.addEventListener("abort", () => c.abort()));
          return c.signal;
        })();

  try {
    const response = await fetch(url, {
      method,
      headers,
      body: isFormData ? body : body !== undefined ? JSON.stringify(body) : undefined,
      signal,
    });
    clearTimeout(timeoutId);

    const latency = Date.now() - startTime;

    if (response.status === 401 && !isAuthEndpoint) {
      localStorage.removeItem("token");
      const rb = await safeJson<ErrBody>(response);
      const msg = rb.detail ?? rb.message ?? "Unauthorized access";
      logRequest({ request_id: requestId, method, url, status: 401, latency_ms: latency, attempt, error: msg });
      throw Object.assign(new Error(msg), { status: 401 });
    }

    if (!response.ok) {
      const rb = await safeJson<ErrBody>(response);
      const msg = rb.detail ?? rb.message ?? response.statusText;
      logRequest({ request_id: requestId, method, url, status: response.status, latency_ms: latency, attempt, error: msg });
      throw Object.assign(new Error(msg), { status: response.status });
    }

    const data = await safeJson<T>(response);
    logRequest({ request_id: requestId, method, url, status: response.status, latency_ms: latency, attempt });
    return data;

  } catch (err: unknown) {
    clearTimeout(timeoutId);

    const isAbort = err instanceof DOMException && err.name === "AbortError";

    // User-initiated cancellation — surface immediately, no retry
    if (isAbort && externalSignal?.aborted) {
      logRequest({ request_id: requestId, method, url, status: "cancelled", latency_ms: Date.now() - startTime, attempt, error: "cancelled" });
      throw Object.assign(new Error("Request cancelled"), { status: 0 });
    }

    // Propagate structured API errors (4xx that shouldn't retry)
    if (!isAbort && !(err instanceof TypeError)) throw err;

    // Mark as timeout or network error for retry logic
    throw Object.assign(new Error(isAbort ? "timeout" : "network"), {
      status: 0,
      _retryable: true,
      _isTimeout: isAbort,
    });
  }
}

// ---------------------------------------------------------------------------
// Public: apiRequest with retry + backoff + dedup + cache
// ---------------------------------------------------------------------------

/**
 * Production-grade API request helper.
 *
 * • Auto Content-Type: JSON for plain bodies, omitted for FormData
 * • 8s timeout with AbortController (configurable via timeoutMs)
 * • Exponential backoff: 500ms × 2^attempt, up to MAX_RETRIES=2
 * • Status-based retry: network/timeout/502/503/504 only
 * • In-flight deduplication: same (method+url+body) → shared Promise
 * • 30s GET response cache (bypass with noCache: true)
 * • Active request counter via isLoading()
 * • Structured per-request logging: {request_id, url, method, status, latency_ms, attempt, error?}
 */
async function apiRequest<T = unknown>(options: ApiRequestOptions): Promise<T> {
  const { url, method = "GET", body, priority = "normal" } = options;
  // high priority always bypasses cache; noCache option also bypasses
  const skipCache = options.noCache === true || priority === "high";
  const cacheTtl  = priority === "low" ? CACHE_TTL_LOW_MS : CACHE_TTL_MS;
  const key = requestKey(method, url, body);

  // --- GET cache check ---
  if (method === "GET" && !skipCache) {
    const cached = _cache.get(key);
    if (cached && cached.expiresAt > Date.now()) {
      return cached.data as T;
    }
  }

  // --- In-flight deduplication ---
  const existing = _inFlight.get(key);
  if (existing) return existing as Promise<T>;

  const requestId = makeRequestId();
  const startTime = Date.now();
  _activeCount++;

  const promise = (async (): Promise<T> => {
    let attempt = 0;

    while (true) {  // eslint-disable-line no-constant-condition
      try {
        const data = await fetchOnce<T>(options, requestId, attempt, startTime);

        // Cache successful GET responses with priority-aware TTL
        if (method === "GET" && !skipCache) {
          cacheSet(key, { data, expiresAt: Date.now() + cacheTtl });
        }

        return data;

      } catch (err: unknown) {
        const e = err as { status?: number; _retryable?: boolean; _isTimeout?: boolean; message?: string };

        // Determine if we should retry
        const isRetryable =
          e._retryable === true ||                   // network error or timeout (flagged by fetchOnce)
          RETRYABLE_STATUSES.has(e.status ?? 0);     // 502 / 503 / 504

        if (isRetryable && attempt < MAX_RETRIES) {
          const delayMs = BASE_DELAY_MS * Math.pow(2, attempt);
          const reason = e._isTimeout ? "timeout" : e.status ? `HTTP ${e.status}` : "network error";
          console.warn(
            `[api] [${requestId}] Retrying after ${reason} (attempt ${attempt + 1}/${MAX_RETRIES}, backoff ${delayMs}ms) — ${method} ${url}`
          );
          await sleep(delayMs);
          attempt++;
          continue;
        }

        // All retries exhausted — surface a friendly error
        if (e._isTimeout) {
          logRequest({ request_id: requestId, method, url, status: "timeout", latency_ms: Date.now() - startTime, attempt, error: "timed out" });
          throw Object.assign(new Error("Request timed out. Please check your connection."), { status: 0 });
        }
        if (e._retryable) {
          logRequest({ request_id: requestId, method, url, status: "network", latency_ms: Date.now() - startTime, attempt, error: "network error" });
          throw Object.assign(new Error("Network error. Please check your connection."), { status: 0 });
        }

        throw err;
      }
    }
  })().finally(() => {
    _inFlight.delete(key);
    _activeCount--;
  });

  _inFlight.set(key, promise);
  return promise;
}


// ---------------------------------------------------------------------------
// Friendly error messages for components
// ---------------------------------------------------------------------------

export const getErrorMessage = (error: unknown): string => {
  if (!error || typeof error !== "object") return "An unexpected error occurred.";
  const err = error as { status?: number; message?: string };
  const { status, message } = err;

  if (status === 415) return "Only PDF files are supported.";
  if (status === 422) return "Resume contains no readable text.";
  if (status === 429) return "Too many requests. Please wait a moment.";
  if (status === 500) return "AI service temporarily unavailable. Please try again.";

  if (message && message !== "An error occurred") return message;
  return "An unexpected error occurred.";
};

// ---------------------------------------------------------------------------
// API surface
// ---------------------------------------------------------------------------

export const api = {
  // Auth
  login: (credentials: LoginCredentials) =>
    apiRequest({
      url: `${API_BASE_URL}/api/v1/auth/login`,
      method: "POST",
      body: credentials,
      isAuthEndpoint: true,
    }),

  signup: (data: SignupData) =>
    apiRequest({
      url: `${API_BASE_URL}/api/v1/auth/register`,
      method: "POST",
      body: data,
      isAuthEndpoint: true,
    }),

  // Profile
  getMe: (token?: string | null): Promise<UserSkills> =>
    apiRequest({
      url: `${API_BASE_URL}/api/v1/auth/me`,
      token,
      priority: "high",   // always fetch fresh profile data
    }),

  updateSkills: async (skills: string[], token?: string | null): Promise<UserSkills> => {
    const result = await apiRequest<UserSkills>({
      url: `${API_BASE_URL}/api/v1/auth/me/skills`,
      method: "PUT",
      body: { skills },
      token,
    });
    // Skills change affects profile and insights — bust both
    invalidateCache("/api/v1/auth/me");
    invalidateCache("/api/v1/insights");
    return result;
  },

  updateProfile: async (profile: UserProfile, token?: string | null) => {
    const result = await apiRequest({
      url: `${API_BASE_URL}/api/v1/auth/me/profile`,
      method: "PUT",
      body: profile,
      token,
    });
    // Profile update affects /me cache
    invalidateCache("/api/v1/auth/me");
    return result;
  },

  uploadFile: (file: File, type: "avatar" | "resume", token?: string | null) => {
    const formData = new FormData();
    formData.append("file", file);
    formData.append("type", type);
    // FormData body → Content-Type set by browser (multipart/form-data + boundary)
    return apiRequest({
      url: `${API_BASE_URL}/api/v1/auth/me/upload`,
      method: "POST",
      body: formData,
      token,
    });
  },

  extractSkillsFromResume: async (file: File, token?: string | null): Promise<{ extracted: string[] }> => {
    const formData = new FormData();
    formData.append("file", file);
    // FormData body → Content-Type set by browser (multipart/form-data + boundary)
    const result = await apiRequest<{ extracted: string[] }>({
      url: `${API_BASE_URL}/api/v1/skills/extract-from-resume`,
      method: "POST",
      body: formData,
      token,
    });
    // Extracted skills may be added to profile — invalidate profile cache
    invalidateCache("/api/v1/auth/me");
    return result;
  },

  // Analysis
  getInsights: (skills: string[], token?: string | null): Promise<InsightResponse> =>
    apiRequest({
      url: `${API_BASE_URL}/api/v1/insights`,
      method: "POST",
      body: { skills },
      token,
      priority: "low",    // heavy AI call — cache for 2 minutes
    }),

  analyzeSkills: async (skills: string[], token?: string | null): Promise<AnalysisResult> => {
    const data = await apiRequest<{
      matches?: RoleMatch[];
      skillCategories?: SkillCategory[];
      readinessPercentage?: number;
      roleMatches?: UIRoleMatch[];
      bestRole?: string;
      recommendedSkills?: string[];
    }>({
      url: `${API_BASE_URL}/api/v1/analyze`,
      method: "POST",
      body: { skills },
      token,
      priority: "normal",
    });

    // Stale insights may now be wrong — bust insights cache
    invalidateCache("/api/v1/insights");

    // Map backend shape {matches:[{role, score, missing}]} → UI shape
    if (data.matches) {
      const matches = data.matches;
      const best = matches[0] ?? {};
      return {
        roleMatches: matches.map((m) => ({
          role: m.role,
          compatibility: m.score,
          missingSkills: m.missing ?? [],
          matchedSkills: [],
          description: m.description ?? "",
        })),
        bestRole: best.role ?? "Unknown",
        skillCategories: data.skillCategories ?? [],
        readinessPercentage: data.readinessPercentage ?? best.score ?? 0,
        recommendedSkills: best.missing ?? [],
      };
    }

    return data as AnalysisResult;
  },

  // Jobs
  getJobs: (
    tags: string[],
    filters: Record<string, string | number | boolean | undefined | null> = {},
    token?: string | null,
    page = 1,
    limit = 30
  ): Promise<JobsResponse> => {
    const params = new URLSearchParams({ tags: tags.join(","), page: String(page), limit: String(limit), ...filters });
    for (const [key, value] of Array.from(params.entries())) {
      if (value === "undefined" || value === "null" || value === "") params.delete(key);
    }
    return apiRequest({ url: `${API_BASE_URL}/api/v1/jobs?${params}`, token });
  },

  getLiveJobs: (tags: string[], page = 1, limit = 30): Promise<JobsResponse> => {
    const params = new URLSearchParams({
      tags: tags.join(","),
      location: "",
      remote_only: "true",
      page: String(page),
      limit: String(limit),
    });
    return apiRequest({ url: `${API_BASE_URL}/api/v1/jobs/live?${params}` });
  },

  getJobsByRole: (
    role: string,
    filters: Record<string, string | number | boolean | undefined | null> = {},
    token?: string | null,
    page = 1,
    limit = 30
  ): Promise<JobsResponse> => {
    const params = new URLSearchParams({ role, page: String(page), limit: String(limit), ...filters });
    for (const [key, value] of Array.from(params.entries())) {
      if (value === "undefined" || value === "null" || value === "") params.delete(key);
    }
    return apiRequest({ url: `${API_BASE_URL}/api/v1/jobs/live/by-role?${params}`, token });
  },

  refreshJobs: (skills: string[], token?: string | null): Promise<void> =>
    apiRequest({
      url: `${API_BASE_URL}/api/v1/refresh-jobs`,
      method: "POST",
      body: { skills, pages: 1 },
      token,
    }),

  chat: (
    messages: { role: string; content: string }[],
    token?: string | null
  ): Promise<{ reply: string; jobs?: unknown[] }> =>
    apiRequest({
      url: `${API_BASE_URL}/api/v1/chat`,
      method: "POST",
      body: { messages, role_override: null },
      token,
    }),
};
