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
   * normal — standard 30s base TTL (default)
   * low    — 2-minute base TTL (heavy AI: chat, insights)
   */
  priority?: "high" | "normal" | "low";
  /**
   * Cache tags for this request — used by invalidateTag().
   * e.g. tags: ["user"] lets invalidateTag("user") bust this entry.
   */
  tags?: string[];
}

/** Shape of a FastAPI error body */
interface ErrBody {
  detail?: string;
  message?: string;
}

// ---------------------------------------------------------------------------
// Logging Hook & Auto Invalidation
// ---------------------------------------------------------------------------

export type AppLogger = {
  debug: (msg: string, data?: unknown) => void;
  error: (msg: string, data?: unknown) => void;
  warn: (msg: string, data?: unknown) => void;
};
let _logger: AppLogger = console;

/** Set a custom logger for telemetry (e.g. Sentry/Datadog) */
export function setApiLogger(logger: AppLogger) {
  _logger = logger;
}

/** Automatically busts tags when specific endpoints succeed with mutating methods */
const AUTO_INVALIDATE_RULES: Array<{ match: (url: string) => boolean; tags: string[] }> = [
  { match: (url) => url.includes("/auth/me/skills"),   tags: ["user", "profile", "insights"] },
  { match: (url) => url.includes("/auth/me/profile"),  tags: ["user", "profile"] },
  { match: (url) => url.includes("/skills/extract-from-resume"), tags: ["user"] },
  { match: (url) => url.includes("/chat"),             tags: ["chat"] },
  { match: (url) => url.includes("/analyze"),          tags: ["insights"] },
];

// ---------------------------------------------------------------------------
// Config & Cache Constants
// ---------------------------------------------------------------------------

const MAX_RETRIES      = 2;
const BASE_DELAY_MS    = 500;  // exponential backoff
const CACHE_TTL_MS     = 30_000;   // normal priority: exact 30s
const CACHE_TTL_LOW_MS = 120_000;  // low priority: exact 2 min
const MAX_CACHE_SIZE   = 50;       // LRU cap

const MAX_CONCURRENT_GLOBAL = 5;
const MAX_CONCURRENT_HEAVY  = 2;

/** HTTP status codes that are retryable */
const RETRYABLE_STATUSES = new Set([502, 503, 504]);

// ---------------------------------------------------------------------------
// State: Queue, In-Flight, GET cache, Tag index
// ---------------------------------------------------------------------------

type QueueTask = {
  isHeavy: boolean;
  execute: () => Promise<void>;
};

class RequestQueue {
  private activeGlobal = 0;
  private activeHeavy  = 0;
  private queue: QueueTask[] = [];

  async enqueue(isHeavy: boolean, task: () => Promise<unknown>): Promise<unknown> {
    return new Promise((resolve, reject) => {
      this.queue.push({
        isHeavy,
        execute: async () => {
          this.activeGlobal++;
          if (isHeavy) this.activeHeavy++;
          try {
            resolve(await task());
          } catch (e) {
            reject(e);
          } finally {
            this.activeGlobal--;
            if (isHeavy) this.activeHeavy--;
            this.pump();
          }
        }
      });
      this.pump();
    });
  }

  private pump() {
    if (this.queue.length === 0) return;
    if (this.activeGlobal >= MAX_CONCURRENT_GLOBAL) return;

    // Find the first task we can legally run
    const idx = this.queue.findIndex(t => !t.isHeavy || this.activeHeavy < MAX_CONCURRENT_HEAVY);
    if (idx !== -1) {
      const task = this.queue.splice(idx, 1)[0];
      void task.execute();
    }
  }

  get stats() {
    return { active: this.activeGlobal, queued: this.queue.length };
  }
}

const _queue = new RequestQueue();

/** In-flight request map — key → Promise. Prevents duplicate concurrent requests. */
const _inFlight = new Map<string, Promise<unknown>>();

/** Count of active requests */
let _activeCount = 0;

/** True while any apiRequest is outstanding */
export const isLoading = () => _activeCount > 0;

interface CacheEntry<T = unknown> {
  data: T;
  expiresAt: number;   // absolute timestamp (Date.now() + TTL)
  tags: string[];      // for tag-based invalidation
}

/** True LRU GET cache — Map insertion order = LRU order (oldest first) */
const _cache = new Map<string, CacheEntry>();

/** tag → Set of cache keys that carry that tag */
const _tagIndex = new Map<string, Set<string>>();

// ---------------------------------------------------------------------------
// Cache internals
// ---------------------------------------------------------------------------

/**
 * Insert or update a cache entry.
 * True LRU: deletes the key first (moves to tail = most-recently-used).
 * On overflow: evicts the head (least-recently-used = first entry).
 */
function cacheSet(key: string, entry: CacheEntry): void {
  // Evict LRU entry if at capacity (head of Map = oldest)
  if (!_cache.has(key) && _cache.size >= MAX_CACHE_SIZE) {
    const lruKey = _cache.keys().next().value;
    if (lruKey !== undefined) cacheDelete(lruKey);
  }
  // Delete + reinsert moves key to tail (most-recently-used)
  _cache.delete(key);
  _cache.set(key, entry);

  // Register tags in index
  for (const tag of entry.tags) {
    if (!_tagIndex.has(tag)) _tagIndex.set(tag, new Set());
    _tagIndex.get(tag)!.add(key);
  }
}

/** Fully remove a cache entry and clean up its tag index entries. */
function cacheDelete(key: string): void {
  const entry = _cache.get(key);
  if (!entry) return;
  for (const tag of entry.tags) {
    _tagIndex.get(tag)?.delete(key);
  }
  _cache.delete(key);
}

/**
 * Cache hit with LRU promotion.
 * Deletes + reinserts the entry to mark it most-recently-used.
 * Returns the entry, or undefined if not found / expired.
 */
function cacheGet(key: string): CacheEntry | undefined {
  const entry = _cache.get(key);
  if (!entry) return undefined;
  if (entry.expiresAt <= Date.now()) {
    cacheDelete(key);
    return undefined;
  }
  // Promote to tail (MRU) — standard LRU on-hit behaviour
  _cache.delete(key);
  _cache.set(key, entry);
  return entry;
}

// (adaptiveTtl removed)
// ---------------------------------------------------------------------------
// Public cache API
// ---------------------------------------------------------------------------

/**
 * Invalidate cache entries whose URL key contains `pattern`.
 * Backward-compatible with previous invalidateCache() usage.
 */
export function invalidateCache(pattern: string): void {
  for (const key of Array.from(_cache.keys())) {
    if (key.includes(pattern)) cacheDelete(key);
  }
}

/**
 * Invalidate all cache entries that carry a given tag.
 *
 * Usage:
 *   invalidateTag("user")      // clears all entries tagged "user"
 *   invalidateTag("insights")
 *   invalidateTag("skills")
 */
export function invalidateTag(tag: string): void {
  const keys = _tagIndex.get(tag);
  if (!keys) return;
  for (const key of Array.from(keys)) {
    cacheDelete(key);
  }
  _tagIndex.delete(tag);
}

/**
 * Debug snapshot — use in dev to inspect cache / in-flight state.
 * Usage:  console.table(getDebugInfo().cacheKeys)
 *         console.log(getDebugInfo())
 */
export function getDebugInfo() {
  const stats = _queue.stats;
  return {
    activeRequests: stats.active,
    queuedRequests: stats.queued,
    inFlightCount:  _inFlight.size,
    inFlightKeys:   Array.from(_inFlight.keys()),
    cacheSize:      _cache.size,
    cacheMaxSize:   MAX_CACHE_SIZE,
    tagIndex: Object.fromEntries(
      Array.from(_tagIndex.entries()).map(([tag, keys]) => [tag, Array.from(keys)])
    ) as Record<string, string[]>,
    cacheKeys: Array.from(_cache.entries()).map(([k, v]) => ({
      key:         k,
      tags:        v.tags,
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
    _logger.error("[api]", entry);
  } else {
    _logger.debug("[api]", entry);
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
    timeoutMs = 30000,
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
  const { url, method = "GET", body, priority = "normal", tags = [] } = options;
  // high priority always bypasses cache; noCache option also bypasses
  const skipCache  = options.noCache === true || priority === "high";
  const baseTtl    = priority === "low" ? CACHE_TTL_LOW_MS : CACHE_TTL_MS;
  const key        = requestKey(method, url, body);

  // --- GET cache check with stale-while-revalidate ---
  if (method === "GET" && !skipCache) {
    const cached = cacheGet(key);
    if (cached) {
      const remaining = cached.expiresAt - Date.now();
      const halfLife  = (cached.expiresAt - (Date.now() - remaining)) / 2;
      
      // SWR: If entry is stale, AND we aren't already fetching it, refresh in background
      if (remaining < halfLife && !_inFlight.has(key)) {
        const bgPromise = _queue.enqueue(priority === "low", () =>
          fetchOnce<T>(options, makeRequestId(), 0, Date.now())
        ).then((fresh) => {
          cacheSet(key, { data: fresh, expiresAt: Date.now() + baseTtl, tags });
        }).catch(() => { /* background refresh failure is silent */ })
          .finally(() => _inFlight.delete(key));
          
        _inFlight.set(key, bgPromise);
      }
      return cached.data as T;
    }
  }

  // --- In-flight deduplication ---
  const existing = _inFlight.get(key);
  if (existing) return existing as Promise<T>;

  const requestId = makeRequestId();
  const startTime = Date.now();

  const task = async (): Promise<T> => {
    let attempt = 0;

    while (true) {  // eslint-disable-line no-constant-condition
      try {
        const data = await fetchOnce<T>(options, requestId, attempt, startTime);

        // Cache successful GET responses with fixed TTL
        if (method === "GET" && !skipCache) {
          cacheSet(key, { data, expiresAt: Date.now() + baseTtl, tags });
        }

        // Auto-invalidate tags on successful mutations
        if (method !== "GET") {
          for (const rule of AUTO_INVALIDATE_RULES) {
            if (rule.match(url)) {
              rule.tags.forEach(invalidateTag);
            }
          }
        }

        return data;

      } catch (err: unknown) {
        const e = err as { status?: number; _retryable?: boolean; _isTimeout?: boolean; message?: string };
        const isRetryable = e._retryable === true || RETRYABLE_STATUSES.has(e.status ?? 0);

        if (isRetryable && attempt < MAX_RETRIES) {
          const delayMs = BASE_DELAY_MS * Math.pow(2, attempt);
          const reason = e._isTimeout ? "timeout" : e.status ? `HTTP ${e.status}` : "network error";
          _logger.warn(
            `[api] [${requestId}] Retrying after ${reason} (attempt ${attempt + 1}/${MAX_RETRIES}, backoff ${delayMs}ms) — ${method} ${url}`
          );
          await sleep(delayMs);
          attempt++;
          continue;
        }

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
  };

  const promise = _queue.enqueue(priority === "low", task).finally(() => {
    _inFlight.delete(key);
  }) as Promise<T>;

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
      priority: "high",
      tags: ["user", "profile"],
    }),

  updateSkills: async (skills: string[], token?: string | null): Promise<UserSkills> => {
    const result = await apiRequest<UserSkills>({
      url: `${API_BASE_URL}/api/v1/auth/me/skills`,
      method: "PUT",
      body: { skills },
      token,
    });
    // Bust dependent tags
    invalidateTag("user");
    invalidateTag("insights");
    return result;
  },

  updateProfile: async (profile: UserProfile, token?: string | null) => {
    const result = await apiRequest({
      url: `${API_BASE_URL}/api/v1/auth/me/profile`,
      method: "PUT",
      body: profile,
      token,
    });
    invalidateTag("profile");
    invalidateTag("user");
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
    
    // 1. Submit the file and receive a background job block
    const { job_id } = await apiRequest<{ job_id: string }>({
      url: `${API_BASE_URL}/api/v1/skills/extract-from-resume`,
      method: "POST",
      body: formData,
      token,
    });

    // 2. Poll the status roughly every 2 seconds
    while (true) {
      await new Promise((r) => setTimeout(r, 2000));
      
      const statusResponse = await apiRequest<{
        status: string;
        result?: string[];
        error?: string;
      }>({
        url: `${API_BASE_URL}/api/v1/skills/extract-status/${job_id}`,
        method: "GET",
        token,
        timeoutMs: 15000, // Short timeout for polling checks
        priority: "high", // Keep high priority to avoid queue choking
      });

      if (statusResponse.status === "completed") {
        invalidateTag("user");
        return { extracted: statusResponse.result || [] };
      }

      if (statusResponse.status === "failed") {
        throw new Error(statusResponse.error || "Async extraction failed remotely.");
      }
    }
  },

  // Analysis
  getInsights: (skills: string[], token?: string | null): Promise<InsightResponse> =>
    apiRequest({
      url: `${API_BASE_URL}/api/v1/insights`,
      method: "POST",
      body: { skills },
      token,
      priority: "low",
      tags: ["insights"],
      timeoutMs: 60000,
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
      timeoutMs: 60000,
    });

    invalidateTag("insights");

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
      timeoutMs: 60000,
    }),
};
