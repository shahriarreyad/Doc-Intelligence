/** Typed client for the DocuMind REST API. The bearer token lives in localStorage. */
import type {
  Comparison,
  Correction,
  DocumentDetail,
  DocumentListItem,
  DocumentResult,
  ExtractedText,
  HistoryEvent,
  Job,
  Overview,
  Page,
  PageWords,
  ReviewItem,
  SearchResponse,
  SystemInfo,
  TokenResponse,
  UploadResponse,
  User,
} from "./types";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001").replace(/\/$/, "");
const TOKEN_KEY = "documind.token";

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public details?: unknown) {
    super(message);
  }
}

export const tokenStore = {
  get: (): string | null => (typeof window === "undefined" ? null : window.localStorage.getItem(TOKEN_KEY)),
  set: (t: string) => window.localStorage.setItem(TOKEN_KEY, t),
  clear: () => window.localStorage.removeItem(TOKEN_KEY),
};

type Query = Record<string, string | number | boolean | null | undefined>;

function qs(params?: Query): string {
  if (!params) return "";
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") sp.set(k, String(v));
  });
  const s = sp.toString();
  return s ? `?${s}` : "";
}

async function parseError(res: Response): Promise<ApiError> {
  let code = "http_error";
  let message = `Request failed (${res.status})`;
  let details: unknown;
  try {
    const body = await res.json();
    if (body?.error) {
      code = body.error.code ?? code;
      message = body.error.message ?? message;
      details = body.error.details;
    }
  } catch {
    /* non-JSON error body */
  }
  if (res.status === 401 && typeof window !== "undefined") {
    tokenStore.clear();
    window.dispatchEvent(new Event("documind:unauthorized"));
  }
  return new ApiError(res.status, code, message, details);
}

export async function request<T>(path: string, init: RequestInit & { query?: Query } = {}): Promise<T> {
  const { query, headers, ...rest } = init;
  const token = tokenStore.get();
  const isForm = typeof FormData !== "undefined" && rest.body instanceof FormData;
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}${qs(query)}`, {
      ...rest,
      headers: {
        ...(isForm || !rest.body ? {} : { "Content-Type": "application/json" }),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...headers,
      },
    });
  } catch {
    throw new ApiError(0, "network_error", `Cannot reach the API at ${API_URL}. Is the backend running?`);
  }
  if (!res.ok) throw await parseError(res);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** Fetch a binary resource with auth and return an object URL (for previews). */
export async function fetchBlobUrl(path: string): Promise<string> {
  const token = tokenStore.get();
  const res = await fetch(`${API_URL}${path}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!res.ok) throw await parseError(res);
  return URL.createObjectURL(await res.blob());
}

/** Upload with real progress events (fetch has no upload progress). */
export function uploadFiles(files: File[], onProgress?: (pct: number) => void): Promise<UploadResponse> {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    files.forEach((f) => form.append("files", f, f.name));
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_URL}/api/v1/documents/upload`);
    const token = tokenStore.get();
    if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && onProgress) onProgress(Math.round((e.loaded / e.total) * 100));
    };
    xhr.onload = () => {
      let body: unknown = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        /* ignore */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as UploadResponse);
      else {
        const err = (body as { error?: { code: string; message: string } })?.error;
        reject(new ApiError(xhr.status, err?.code ?? "upload_failed", err?.message ?? `Upload failed (${xhr.status})`));
      }
    };
    xhr.onerror = () => reject(new ApiError(0, "network_error", `Cannot reach the API at ${API_URL}`));
    xhr.send(form);
  });
}

const v1 = "/api/v1";

export const api = {
  login: (email: string, password: string) =>
    request<TokenResponse>(`${v1}/auth/login`, { method: "POST", body: JSON.stringify({ email, password }) }),
  register: (email: string, password: string, full_name?: string) =>
    request<TokenResponse>(`${v1}/auth/register`, { method: "POST", body: JSON.stringify({ email, password, full_name }) }),
  me: () => request<User>(`${v1}/auth/me`),
  users: () => request<User[]>(`${v1}/auth/users`),
  setRole: (id: string, role: string) =>
    request<User>(`${v1}/auth/users/${id}/role`, { method: "PATCH", body: JSON.stringify({ role }) }),

  documents: (query: Query) => request<Page<DocumentListItem>>(`${v1}/documents`, { query }),
  document: (id: string) => request<DocumentDetail>(`${v1}/documents/${id}`),
  result: (id: string) => request<DocumentResult>(`${v1}/documents/${id}/result`),
  text: (id: string) => request<ExtractedText[]>(`${v1}/documents/${id}/text`),
  pageWords: (id: string, page: number) => request<PageWords>(`${v1}/documents/${id}/pages/${page}/words`),
  documentHistory: (id: string) => request<HistoryEvent[]>(`${v1}/documents/${id}/history`),
  reprocess: (id: string, resume = false) =>
    request<Job>(`${v1}/documents/${id}/reprocess`, { method: "POST", query: { resume } }),
  deleteDocument: (id: string) => request<void>(`${v1}/documents/${id}`, { method: "DELETE" }),
  correct: (id: string, body: {
    invoice_id?: string;
    fields?: Record<string, string | null>;
    line_items?: Record<string, unknown>[];
    action?: "approve" | "reject" | "flag";
    reason?: string;
  }) => request<DocumentResult>(`${v1}/documents/${id}/corrections`, { method: "PATCH", body: JSON.stringify(body) }),

  job: (id: string) => request<Job>(`${v1}/jobs/${id}`),
  jobs: (query: Query) => request<Page<Job>>(`${v1}/jobs`, { query }),
  history: (query: Query) => request<Page<HistoryEvent>>(`${v1}/history`, { query }),

  compare: (body: { source_document_id: string; target_document_id: string; source_invoice_id?: string; target_invoice_id?: string }) =>
    request<Comparison>(`${v1}/verification/compare`, { method: "POST", body: JSON.stringify(body) }),
  comparison: (id: string) => request<Comparison>(`${v1}/verification/${id}`),
  comparisons: (query: Query) => request<Page<Comparison>>(`${v1}/verification`, { query }),
  reviewComparison: (id: string, action: "approve" | "reject" | "flag", reason?: string) =>
    request<Comparison>(`${v1}/verification/${id}/review`, { method: "POST", body: JSON.stringify({ action, reason }) }),

  search: (query: Query) => request<SearchResponse>(`${v1}/search`, { query }),
  overview: () => request<Overview>(`${v1}/analytics/overview`),
  reviewQueue: (query: Query) => request<Page<ReviewItem>>(`${v1}/review/queue`, { query }),
  validationIssues: (query: Query) =>
    request<{
      total: number;
      page: number;
      page_size: number;
      rules: { rule_id: string; status: string; count: number }[];
      items: (Record<string, string | null> & { id: string; document_id: string })[];
    }>(`${v1}/validation/issues`, { query }),
  corrections: (query: Query) => request<Page<Correction>>(`${v1}/corrections`, { query }),
  systemInfo: () => request<SystemInfo>(`${v1}/system/info`),
};
