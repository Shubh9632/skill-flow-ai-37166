import { Job } from "@/components/dashboard/JobCard";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL;

export interface UserProfile {
  full_name?: string;
  headline?: string;
  about?: string;
  location?: string;
  country?: string;
  experience_years?: number | string;
  work_type?: string;
  salary_expectation?: {
    min?: number | string;
    max?: number | string;
  };
  links?: {
    github?: string;
    linkedin?: string;
    portfolio?: string;
  };
  preferences?: {
    prefer_internships?: boolean;
    country?: string;
  };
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
      resource: {
        title: string;
        type: string;
        url: string;
      };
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

const getAuthToken = (explicitToken?: string | null) => {
  // Priority 1: Explicitly passed token (favored for Clerk useAuth workflow)
  if (explicitToken) return explicitToken;
  // Priority 2: localStorage (for custom auth fallback)
  return localStorage.getItem("token");
};

const getAuthHeaders = (includeAuth: boolean = true, explicitToken?: string | null): HeadersInit => {
  const headers: HeadersInit = { "Content-Type": "application/json" };
  if (includeAuth) {
    const token = getAuthToken(explicitToken);
    if (token) headers["Authorization"] = `Bearer ${token}`;
  }
  return headers;
};

/**
 * Headers for multipart/form-data (FormData) requests.
 * CRITICAL: Do NOT include Content-Type here — the browser must set it
 * automatically with the correct multipart boundary. If you manually set
 * 'Content-Type: application/json', FastAPI cannot parse the file body
 * and returns 422 Unprocessable Entity.
 */
const getFormDataAuthHeaders = (explicitToken?: string | null): HeadersInit => {
  const headers: HeadersInit = {};
  const token = getAuthToken(explicitToken);
  if (token) headers["Authorization"] = `Bearer ${token}`;
  return headers;
};

// Attaches HTTP status to thrown errors so components can display status-aware messages
const handleResponse = async (response: Response) => {
  if (response.status === 401) {
    if (!response.url.includes("/auth/login") && !response.url.includes("/auth/register")) {
      const body = await response.json().catch(() => ({ detail: "Unauthorized access" }));
      const msg = body.detail || body.message || "Unauthorized access";
      
      // We no longer force a window.location.href here to avoid conflicts with Clerk.
      const err = new Error(msg) as Error & { status: number };
      err.status = response.status;
      throw err;
    }
  }
  if (!response.ok) {
    const body = await response.json().catch(() => ({ detail: "An error occurred" }));
    // FastAPI returns errors in 'detail', not 'message'
    const msg = body.detail || body.message || response.statusText;
    const err = new Error(msg) as Error & { status: number };
    err.status = response.status;
    throw err;
  }
  return response.json();
};

/**
 * Returns a human-readable error message based on HTTP status code or error detail.
 * Use this in every component catch block instead of raw error.message.
 */
export const getErrorMessage = (error: unknown): string => {
  if (!error || typeof error !== "object") return "An unexpected error occurred.";
  const err = error as { status?: number; message?: string };
  // Surface backend detail messages directly
  if (err.message && err.message !== "An error occurred") {
    // Map known status codes to friendly messages
    if (err.status === 415) return "Only PDF files are supported.";
    if (err.status === 422) return "Resume contains no readable text.";
    if (err.status === 429) return "Too many requests. Please wait a moment.";
    if (err.status === 500) return "AI service temporarily unavailable. Please try again.";
    // Return backend's own detail message if it's meaningful
    return err.message;
  }
  if (err.status === 415) return "Only PDF files are supported.";
  if (err.status === 422) return "Resume contains no readable text.";
  if (err.status === 429) return "Too many requests. Please wait a moment.";
  if (err.status === 500) return "AI service temporarily unavailable. Please try again.";
  return "An unexpected error occurred.";
};

export const api = {
  // Auth
  login: async (credentials: LoginCredentials) => {
    const response = await fetch(`${API_BASE_URL}/api/v1/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(credentials),
    });
    return handleResponse(response);
  },

  signup: async (data: SignupData) => {
    const response = await fetch(`${API_BASE_URL}/api/v1/auth/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data),
    });
    return handleResponse(response);
  },

  // Profile
  getMe: async (token?: string | null): Promise<UserSkills> => {
    const response = await fetch(`${API_BASE_URL}/api/v1/auth/me`, {
      headers: getAuthHeaders(true, token),
    });
    return handleResponse(response);
  },

  updateSkills: async (skills: string[], token?: string | null): Promise<UserSkills> => {
    const response = await fetch(`${API_BASE_URL}/api/v1/auth/me/skills`, {
      method: "PUT",
      headers: getAuthHeaders(true, token),
      body: JSON.stringify({ skills }),
    });
    return handleResponse(response);
  },

  updateProfile: async (profile: UserProfile, token?: string | null) => {
    const response = await fetch(`${API_BASE_URL}/api/v1/auth/me/profile`, {
      method: "PUT",
      headers: getAuthHeaders(true, token),
      body: JSON.stringify(profile),
    });
    return handleResponse(response);
  },

  uploadFile: async (file: File, type: "avatar" | "resume", token?: string | null) => {
    const formData = new FormData();
    formData.append("file", file);
    formData.append("type", type);

    // Use getFormDataAuthHeaders — NOT getAuthHeaders.
    // getAuthHeaders adds Content-Type: application/json which overwrites
    // the browser's multipart/form-data boundary and causes a 422.
    const response = await fetch(`${API_BASE_URL}/api/v1/auth/me/upload`, {
      method: "POST",
      headers: getFormDataAuthHeaders(token),
      body: formData,
    });
    return handleResponse(response);
  },

  extractSkillsFromResume: async (file: File, token?: string | null): Promise<{ extracted: string[] }> => {
    const formData = new FormData();
    formData.append("file", file);

    // Use getFormDataAuthHeaders — NOT getAuthHeaders.
    // Browser must set Content-Type automatically to include the multipart boundary.
    const response = await fetch(`${API_BASE_URL}/api/v1/skills/extract-from-resume`, {
      method: "POST",
      headers: getFormDataAuthHeaders(token),
      body: formData,
    });
    return handleResponse(response);
  },

  // Analysis
  getInsights: async (skills: string[], token?: string | null): Promise<InsightResponse> => {
    const response = await fetch(`${API_BASE_URL}/api/v1/insights`, {
      method: "POST",
      headers: getAuthHeaders(true, token),
      body: JSON.stringify({ skills }),
    });
    return handleResponse(response);
  },

  analyzeSkills: async (skills: string[], token?: string | null): Promise<AnalysisResult> => {
    const response = await fetch(`${API_BASE_URL}/api/v1/analyze`, {
      method: "POST",
      headers: getAuthHeaders(true, token),
      body: JSON.stringify({ skills }),
    });

    const data = await handleResponse(response);

    // Map backend response matches:[{role, score, missing}] to UI format
    if (data.matches) {
      const matches = data.matches;
      const bestMatch = matches[0] || {};
      return {
        roleMatches: matches.map((m: RoleMatch) => ({
          role: m.role,
          compatibility: m.score,
          missingSkills: m.missing || [],
          matchedSkills: [],
          description: m.description || ""
        })),
        bestRole: bestMatch.role || "Unknown",
        skillCategories: data.skillCategories || [],
        readinessPercentage: data.readinessPercentage || bestMatch.score || 0,
        recommendedSkills: bestMatch.missing || []
      };
    }

    return data;
  },

  // Jobs
  getJobs: async (
    tags: string[],
    filters: Record<string, string | number | boolean | undefined | null> = {},
    token?: string | null,
    page = 1,
    limit = 30
  ): Promise<JobsResponse> => {
    const params = new URLSearchParams({
      tags: tags.join(","),
      page: page.toString(),
      limit: limit.toString(),
      ...filters
    });
    // Clean undefined/null params
    for (const [key, value] of Array.from(params.entries())) {
      if (value === "undefined" || value === "null" || value === "") params.delete(key);
    }

    // Jobs endpoint may work without auth
    const response = await fetch(`${API_BASE_URL}/api/v1/jobs?${params}`, {
      headers: getAuthHeaders(true, token),
    });
    return handleResponse(response);
  },

  getLiveJobs: async (tags: string[], page = 1, limit = 30): Promise<JobsResponse> => {
    const params = new URLSearchParams({
      tags: tags.join(","),
      location: "",
      remote_only: "true",
      page: page.toString(),
      limit: limit.toString(),
    });
    const response = await fetch(`${API_BASE_URL}/api/v1/jobs/live?${params}`, {
      headers: getAuthHeaders(false),
    });
    return handleResponse(response);
  },

  getJobsByRole: async (
    role: string,
    filters: Record<string, string | number | boolean | undefined | null> = {},
    token?: string | null,
    page = 1,
    limit = 30
  ): Promise<JobsResponse> => {
    const params = new URLSearchParams({
      role: role,
      page: page.toString(),
      limit: limit.toString(),
      ...filters
    });
    // Clean undefined/null params
    for (const [key, value] of Array.from(params.entries())) {
      if (value === "undefined" || value === "null" || value === "") params.delete(key);
    }

    const response = await fetch(`${API_BASE_URL}/api/v1/jobs/live/by-role?${params}`, {
      headers: getAuthHeaders(true, token),
    });
    return handleResponse(response);
  },

  refreshJobs: async (skills: string[], token?: string | null): Promise<void> => {
    const response = await fetch(`${API_BASE_URL}/api/v1/refresh-jobs`, {
      method: "POST",
      headers: getAuthHeaders(true, token),
      body: JSON.stringify({ skills, pages: 1 }),
    });
    return handleResponse(response);
  },

  chat: async (messages: { role: string; content: string }[], token?: string | null): Promise<{ reply: string; jobs?: unknown[] }> => {
    const response = await fetch(`${API_BASE_URL}/api/v1/chat`, {
      method: "POST",
      headers: getAuthHeaders(true, token),
      body: JSON.stringify({ messages, role_override: null }),
    });
    return handleResponse(response);
  },
};
