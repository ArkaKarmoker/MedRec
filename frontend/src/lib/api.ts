import type {
  AlternateBrandsData,
  AuthResponse,
  BrandCard,
  BrandDetail,
  BrandDirectoryResponse,
  ChatSessionDetail,
  ChatSessionSummary,
  DirectoryFilters,
  LLMProviderItem,
  ModelOption,
  ReviewItem,
  ReviewListResponse,
  ShareLinkItem,
  User,
  UserReviewItem,
  VisionScanResult,
} from "./types";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://localhost:8001";

let cachedCsrfToken: string | null = null;

export function setCsrfToken(token: string | null) {
  cachedCsrfToken = token;
}

function getCsrfFromCookie(): string | null {
  if (typeof document === "undefined") return cachedCsrfToken;
  const match = document.cookie
    .split("; ")
    .find((row) => row.startsWith("medrec_csrf_token="));
  if (match) {
    return decodeURIComponent(match.split("=")[1] || "");
  }
  return cachedCsrfToken;
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function rawFetch(
  path: string,
  options: RequestInit = {},
  retryOnUnauthorized = true
): Promise<Response> {
  const headers = new Headers(options.headers || {});
  const method = (options.method || "GET").toUpperCase();

  if (method !== "GET" && method !== "HEAD" && method !== "OPTIONS") {
    const csrf = getCsrfFromCookie();
    if (csrf) headers.set("X-CSRF-Token", csrf);
  }
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${API_BASE}/api/v1${path}`, {
    ...options,
    headers,
    credentials: "include",
  });

  if (res.status === 401 && retryOnUnauthorized && !path.startsWith("/auth/")) {
    const refreshRes = await fetch(`${API_BASE}/api/v1/auth/refresh`, {
      method: "POST",
      credentials: "include",
    });
    if (refreshRes.ok) {
      const refreshed = (await refreshRes.json()) as AuthResponse;
      setCsrfToken(refreshed.csrf_token);
      return rawFetch(path, options, false);
    }
  }
  return res;
}

export async function apiJson<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await rawFetch(path, options);
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const errData = await res.json();
      detail = errData.detail || errData.error || detail;
    } catch {
      // ignore non-JSON body
    }
    throw new ApiError(detail, res.status);
  }
  return (await res.json()) as T;
}

// === Auth ===
export const authApi = {
  me: () => apiJson<AuthResponse>("/auth/me"),
  login: (email: string, password: string) =>
    apiJson<AuthResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),
  demoLogin: () =>
    apiJson<AuthResponse>("/auth/demo-login", {
      method: "POST",
    }),
  register: (payload: {
    email: string;
    password: string;
    first_name: string;
    last_name: string;
  }) =>
    apiJson<AuthResponse>("/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  logout: () => apiJson<{ status: string }>("/auth/logout", { method: "POST" }),
  logoutAll: () => apiJson<{ status: string }>("/auth/logout-all", { method: "POST" }),
  updatePreferences: (payload: Partial<User>) =>
    apiJson<User>("/auth/preferences", {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  changePassword: async (current_password: string, new_password: string) => {
    const res = await apiJson<{ status: string; message: string; csrf_token?: string }>(
      "/auth/change-password",
      {
        method: "POST",
        body: JSON.stringify({ current_password, new_password }),
      }
    );
    if (res.csrf_token) setCsrfToken(res.csrf_token);
    return res;
  },
  deleteAccount: () => apiJson<{ status: string }>("/auth/account", { method: "DELETE" }),
  forgotPassword: (email: string) =>
    apiJson<{ status: string; message: string }>("/auth/forgot-password", {
      method: "POST",
      body: JSON.stringify({ email }),
    }),
  verifyOtp: (email: string, otp: string) =>
    apiJson<{ reset_token: string; message: string }>("/auth/verify-otp", {
      method: "POST",
      body: JSON.stringify({ email, otp }),
    }),
  resetPassword: (reset_token: string, new_password: string) =>
    apiJson<{ status: string; message: string }>("/auth/reset-password", {
      method: "POST",
      body: JSON.stringify({ reset_token, new_password }),
    }),
  googleLoginUrl: () => `${API_BASE}/api/v1/auth/google/login`,
  providersConfig: () =>
    apiJson<{ google_oauth_enabled: boolean; demo_login_enabled: boolean }>(
      "/auth/providers-config"
    ),
};

// === Sessions ===
export const sessionsApi = {
  list: () => apiJson<ChatSessionSummary[]>("/sessions"),
  create: (title = "New Chat") =>
    apiJson<ChatSessionSummary>("/sessions", {
      method: "POST",
      body: JSON.stringify({ title }),
    }),
  get: (id: string) => apiJson<ChatSessionDetail>(`/sessions/${id}`),
  rename: (id: string, title: string) =>
    apiJson<ChatSessionSummary>(`/sessions/${id}/rename`, {
      method: "PATCH",
      body: JSON.stringify({ title }),
    }),
  togglePin: (id: string) =>
    apiJson<ChatSessionSummary>(`/sessions/${id}/pin`, { method: "POST" }),
  share: (id: string) =>
    apiJson<ShareLinkItem>(`/sessions/${id}/share`, { method: "POST" }),
  revokeShare: (id: string) =>
    apiJson<{ status: string }>(`/sessions/${id}/share`, { method: "DELETE" }),
  listSharedLinks: () => apiJson<ShareLinkItem[]>("/sessions/shared-links"),
  remove: (id: string) => apiJson<{ status: string }>(`/sessions/${id}`, { method: "DELETE" }),
  deleteAll: () => apiJson<{ status: string }>("/sessions/all", { method: "DELETE" }),
  exportData: () => apiJson<Record<string, unknown>>("/sessions/export"),
  getPublicShared: (shareId: string) =>
    apiJson<ChatSessionDetail>(`/sessions/public/${shareId}`),
};

// === Chat, Models, Feedback, Providers ===
export const chatApi = {
  models: () => apiJson<{ models: ModelOption[] }>("/chat/models"),
  feedback: (messageId: string, rating: "up" | "down", comment = "") =>
    apiJson<{ status: string }>(`/chat/messages/${messageId}/feedback`, {
      method: "POST",
      body: JSON.stringify({ rating, comment }),
    }),
  providers: () => apiJson<LLMProviderItem[]>("/providers"),
  updateProvider: (
    id: number,
    payload: { is_active?: boolean; priority?: number; default_model?: string }
  ) =>
    apiJson<LLMProviderItem>(`/providers/${id}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
};

// === Medicines & Media ===
export const medicinesApi = {
  filters: () => apiJson<DirectoryFilters>("/medicines/filters"),
  directory: (
    params: {
      q?: string;
      medicine_type?: string;
      dosage_form?: string;
      manufacturer?: string;
      sort_by?: string;
      sort_dir?: "asc" | "desc";
      page?: number;
      page_size?: number;
    },
    signal?: AbortSignal
  ) => {
    const qs = new URLSearchParams();
    if (params.q) qs.set("q", params.q);
    if (params.medicine_type && params.medicine_type !== "All")
      qs.set("medicine_type", params.medicine_type);
    if (params.dosage_form && params.dosage_form !== "All")
      qs.set("dosage_form", params.dosage_form);
    if (params.manufacturer && params.manufacturer !== "All")
      qs.set("manufacturer", params.manufacturer);
    if (params.sort_by) qs.set("sort_by", params.sort_by);
    if (params.sort_dir) qs.set("sort_dir", params.sort_dir);
    if (params.page) qs.set("page", String(params.page));
    if (params.page_size) qs.set("page_size", String(params.page_size));
    return apiJson<BrandDirectoryResponse>(`/medicines/directory?${qs.toString()}`, {
      signal,
    });
  },
  brandDetail: (brandId: number | string) =>
    apiJson<BrandDetail>(`/medicines/brands/${brandId}`),
  search: (q: string, limit = 6) => {
    const params = new URLSearchParams({ q, limit: String(limit) });
    return apiJson<{ query: string; total: number; items: BrandCard[] }>(
      `/medicines/search?${params.toString()}`
    );
  },
  alternates: (query: string, dosageForm?: string, strength?: string) => {
    const params = new URLSearchParams({ query, sort_by: "price_asc", limit: "12" });
    if (dosageForm) params.set("dosage_form", dosageForm);
    if (strength) params.set("strength", strength);
    return apiJson<AlternateBrandsData>(`/medicines/alternates?${params.toString()}`);
  },
  scanImage: async (file: File): Promise<VisionScanResult> => {
    const formData = new FormData();
    formData.append("file", file);
    return apiJson<VisionScanResult>("/media/scan-image", {
      method: "POST",
      body: formData,
    });
  },
  transcribeAudio: async (blob: Blob, language?: string): Promise<{ text: string; language: string }> => {
    const formData = new FormData();
    formData.append("file", blob, "voice.webm");
    if (language && language !== "auto") {
      formData.append("language", language);
    }
    return apiJson<{ text: string; language: string }>("/media/transcribe", {
      method: "POST",
      body: formData,
    });
  },
};

// === Community Medicine Reviews (MedRev Integration) ===
export const reviewsApi = {
  listForBrand: (brandId: number | string, page = 1, pageSize = 15) =>
    apiJson<ReviewListResponse>(
      `/reviews/brand/${brandId}?page=${page}&page_size=${pageSize}`
    ),
  create: (brandId: number | string, rating: number, comment: string) =>
    apiJson<ReviewItem>(`/reviews/brand/${brandId}`, {
      method: "POST",
      body: JSON.stringify({ rating, comment }),
    }),
  update: (reviewId: number, rating: number, comment: string) =>
    apiJson<ReviewItem>(`/reviews/${reviewId}`, {
      method: "PATCH",
      body: JSON.stringify({ rating, comment }),
    }),
  remove: (reviewId: number) =>
    apiJson<{ status: string }>(`/reviews/${reviewId}`, {
      method: "DELETE",
    }),
  myReviews: () => apiJson<UserReviewItem[]>("/reviews/me"),
};

// === SSE Streaming Parser ===
export interface StreamHandlers {
  onSession?: (data: {
    session_id: string;
    title: string;
    user_message_id: string;
    user_parent_id?: string | null;
    user_branch_group_id?: string | null;
    user_version_index?: number;
  }) => void;
  onStatus?: (data: { stage: string; message: string }) => void;
  onRetrieval?: (data: Record<string, unknown>) => void;
  onRagDelta?: (delta: string) => void;
  onGeneralDelta?: (delta: string) => void;
  onDone?: (data: {
    message_id: string;
    parent_id: string;
    branch_group_id: string;
    version_index: number;
    model_name: string;
    provider_name: string;
    latency_ms: number | null;
    dual_response: boolean;
  }) => void;
  onError?: (message: string) => void;
}

export async function consumeSseEndpoint(
  path: string,
  body: Record<string, unknown>,
  handlers: StreamHandlers,
  signal?: AbortSignal
): Promise<void> {
  const res = await rawFetch(path, {
    method: "POST",
    body: JSON.stringify(body),
    signal,
  });

  if (!res.ok || !res.body) {
    let errMsg = `Stream failed (${res.status})`;
    try {
      const parsed = await res.json();
      errMsg = parsed.detail || errMsg;
    } catch {
      // ignore
    }
    handlers.onError?.(errMsg);
    return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() || "";

    for (const block of blocks) {
      if (!block.trim()) continue;
      let eventName = "message";
      const dataLines: string[] = [];

      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }

      if (!dataLines.length) continue;
      const rawJson = dataLines.join("\n");
      let parsed: Record<string, unknown>;
      try {
        parsed = JSON.parse(rawJson);
      } catch {
        continue;
      }

      switch (eventName) {
        case "session":
          handlers.onSession?.(
            parsed as {
              session_id: string;
              title: string;
              user_message_id: string;
              user_parent_id?: string | null;
              user_branch_group_id?: string | null;
              user_version_index?: number;
            }
          );
          break;
        case "status":
          handlers.onStatus?.(parsed as { stage: string; message: string });
          break;
        case "retrieval":
          handlers.onRetrieval?.(parsed);
          break;
        case "rag_delta":
          handlers.onRagDelta?.(String(parsed.delta || ""));
          break;
        case "general_delta":
          handlers.onGeneralDelta?.(String(parsed.delta || ""));
          break;
        case "done":
          handlers.onDone?.(
            parsed as {
              message_id: string;
              parent_id: string;
              branch_group_id: string;
              version_index: number;
              model_name: string;
              provider_name: string;
              latency_ms: number | null;
              dual_response: boolean;
            }
          );
          break;
        case "error":
          handlers.onError?.(String(parsed.message || "An error occurred."));
          break;
      }
    }
  }
}
