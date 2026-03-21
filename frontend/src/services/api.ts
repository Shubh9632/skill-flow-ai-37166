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
// Core request helper
// ---------------------------------------------------------------------------

interface ApiRequestOptions {
  url: string;
  method?: string;
  body?: unknown | FormData;
  token?: string | null;
  /** Caller is an auth endpoint — skip 401 redirect guard */
  isAuthEndpoint?: boolean;
}

/**
 * Centralised fetch wrapper.
 *
 * Automatically handles:
 *  • Authorization header from token
 *  • Content-Type: application/json for plain objects / no body
 *  • NO Content-Type for FormData — the browser sets multipart/form-data
 *    with the correct boundary. Manually setting it would break file uploads.
 *  • Unified error object with `.status` for component-level handling
 */
async function apiRequest<T = unknown>({
  url,
  method = "GET",
  body,
  token,
  isAuthEndpoint = false,
}: ApiRequestOptions): Promise<T> {
  const headers: Record<string, string> = {};

  // Auth token from explicit arg, then localStorage fallback
  const authToken = token ?? localStorage.getItem("token");
  if (authToken) {
    headers["Authorization"] = `Bearer ${authToken}`;
  }

  // Only set JSON Content-Type for non-FormData bodies
  const isFormData = body instanceof FormData;
  if (body && !isFormData) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(url, {
    method,
    headers,
    body: isFormData ? body : body !== undefined ? JSON.stringify(body) : undefined,
  });

  if (response.status === 401 && !isAuthEndpoint) {
    const responseBody = await response.json().catch(() => ({ detail: "Unauthorized access" }));
    const msg = responseBody.detail ?? responseBody.message ?? "Unauthorized access";
    const err = Object.assign(new Error(msg), { status: 401 });
    throw err;
  }

  if (!response.ok) {
    const responseBody = await response.json().catch(() => ({ detail: "An error occurred" }));
    const msg = responseBody.detail ?? responseBody.message ?? response.statusText;
    const err = Object.assign(new Error(msg), { status: response.status });
    throw err;
  }

  return response.json() as Promise<T>;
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
    }),

  updateSkills: (skills: string[], token?: string | null): Promise<UserSkills> =>
    apiRequest({
      url: `${API_BASE_URL}/api/v1/auth/me/skills`,
      method: "PUT",
      body: { skills },
      token,
    }),

  updateProfile: (profile: UserProfile, token?: string | null) =>
    apiRequest({
      url: `${API_BASE_URL}/api/v1/auth/me/profile`,
      method: "PUT",
      body: profile,
      token,
    }),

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

  extractSkillsFromResume: (file: File, token?: string | null): Promise<{ extracted: string[] }> => {
    const formData = new FormData();
    formData.append("file", file);
    // FormData body → Content-Type set by browser (multipart/form-data + boundary)
    return apiRequest({
      url: `${API_BASE_URL}/api/v1/skills/extract-from-resume`,
      method: "POST",
      body: formData,
      token,
    });
  },

  // Analysis
  getInsights: (skills: string[], token?: string | null): Promise<InsightResponse> =>
    apiRequest({
      url: `${API_BASE_URL}/api/v1/insights`,
      method: "POST",
      body: { skills },
      token,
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
    });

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
