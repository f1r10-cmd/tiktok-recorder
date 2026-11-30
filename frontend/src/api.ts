import type {
  Account,
  AuthStatus,
  Health,
  HostResources,
  ImportResult,
  LoginResponse,
  MeResponse,
  OkResponse,
  Overview,
  QueueStatus,
  Recording,
  RecordingDetail,
  RecordingEvent,
  RecordingList,
  Settings,
  SystemSummary,
} from "./types";

const TOKEN_KEY = "tiktok_recorder.token";
const USERNAME_KEY = "tiktok_recorder.username";

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

let unauthorizedHandler: (() => void) | null = null;

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  unauthorizedHandler = handler;
}

export function getToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string): void {
  try {
    window.localStorage.setItem(TOKEN_KEY, token);
  } catch {
    /* storage unavailable - ignore */
  }
}

export function clearToken(): void {
  try {
    window.localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* storage unavailable - ignore */
  }
}

export function storeUsername(username: string): void {
  try {
    window.localStorage.setItem(USERNAME_KEY, username);
  } catch {
    /* storage unavailable - ignore */
  }
}

export function getStoredUsername(): string | null {
  try {
    return window.localStorage.getItem(USERNAME_KEY);
  } catch {
    return null;
  }
}

export function clearStoredUsername(): void {
  try {
    window.localStorage.removeItem(USERNAME_KEY);
  } catch {
    /* storage unavailable - ignore */
  }
}

type QueryValue = string | number | boolean | undefined | null;

function buildQuery(params: Record<string, QueryValue>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === "") continue;
    search.set(key, String(value));
  }
  const encoded = search.toString();
  return encoded ? `?${encoded}` : "";
}

function extractDetail(payload: unknown): string | null {
  if (typeof payload === "string") return payload;
  if (payload && typeof payload === "object") {
    const detail = (payload as { detail?: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      const parts = detail.map((entry) => {
        if (entry && typeof entry === "object" && "msg" in entry) {
          return String((entry as { msg: unknown }).msg);
        }
        return String(entry);
      });
      return parts.join("; ");
    }
  }
  return null;
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  formData?: FormData;
  signal?: AbortSignal;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = {};
  const token = getToken();
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  let body: BodyInit | undefined;
  if (options.formData) {
    body = options.formData;
  } else if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body);
  }

  const response = await fetch(path, {
    method: options.method ?? "GET",
    headers,
    body,
    signal: options.signal,
  });

  if (response.status === 401) {
    clearToken();
    clearStoredUsername();
    if (unauthorizedHandler) unauthorizedHandler();
    throw new ApiError(401, "Your session has expired. Please sign in again.");
  }

  if (!response.ok) {
    let detail: string | null = null;
    try {
      const text = await response.text();
      if (text) {
        try {
          detail = extractDetail(JSON.parse(text));
        } catch {
          detail = text;
        }
      }
    } catch {
      /* body unavailable */
    }
    throw new ApiError(response.status, detail ?? `Request failed with status ${response.status}`);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const contentType = response.headers.get("content-type") ?? "";
  if (contentType.includes("application/json")) {
    return (await response.json()) as T;
  }

  const text = await response.text();
  if (!text) return undefined as T;
  try {
    return JSON.parse(text) as T;
  } catch {
    return text as unknown as T;
  }
}

/* ---------------- Auth ---------------- */

export function getAuthStatus(): Promise<AuthStatus> {
  return request<AuthStatus>("/api/auth/status");
}

export function login(username: string, password: string): Promise<LoginResponse> {
  return request<LoginResponse>("/api/auth/login", {
    method: "POST",
    body: { username, password },
  });
}

export function getMe(): Promise<MeResponse> {
  return request<MeResponse>("/api/auth/me");
}

export function logout(): Promise<OkResponse> {
  return request<OkResponse>("/api/auth/logout", { method: "POST" });
}

/* ---------------- Accounts ---------------- */

export interface AccountQuery {
  search?: string;
  enabled?: boolean;
  limit?: number;
  offset?: number;
}

export function getAccounts(params: AccountQuery = {}): Promise<Account[]> {
  return request<Account[]>(
    `/api/accounts${buildQuery({
      search: params.search,
      enabled: params.enabled,
      limit: params.limit,
      offset: params.offset,
    })}`,
  );
}

export function createAccount(input: {
  username: string;
  enabled?: boolean;
  note?: string | null;
}): Promise<Account> {
  return request<Account>("/api/accounts", { method: "POST", body: input });
}

export function getAccount(id: number): Promise<Account> {
  return request<Account>(`/api/accounts/${id}`);
}

export function updateAccount(
  id: number,
  input: { username?: string; enabled?: boolean; note?: string | null },
): Promise<Account> {
  return request<Account>(`/api/accounts/${id}`, { method: "PATCH", body: input });
}

export function deleteAccount(id: number): Promise<void> {
  return request<void>(`/api/accounts/${id}`, { method: "DELETE" });
}

export function getAccountRecordings(
  id: number,
  params: { limit?: number; offset?: number } = {},
): Promise<RecordingList> {
  return request<RecordingList>(
    `/api/accounts/${id}/recordings${buildQuery({ limit: params.limit, offset: params.offset })}`,
  );
}

export function importAccounts(usernames: string[]): Promise<ImportResult> {
  return request<ImportResult>("/api/accounts/import", {
    method: "POST",
    body: { usernames },
  });
}

export function importAccountsFile(file: File): Promise<ImportResult> {
  const form = new FormData();
  form.append("file", file);
  return request<ImportResult>("/api/accounts/import/file", {
    method: "POST",
    formData: form,
  });
}

/* ---------------- Recordings ---------------- */

export interface RecordingQuery {
  status?: string;
  account_id?: number;
  search?: string;
  limit?: number;
  offset?: number;
}

export function getRecordings(params: RecordingQuery = {}): Promise<RecordingList> {
  return request<RecordingList>(
    `/api/recordings${buildQuery({
      status: params.status,
      account_id: params.account_id,
      search: params.search,
      limit: params.limit,
      offset: params.offset,
    })}`,
  );
}

export function createRecording(accountId: number, priority?: number): Promise<RecordingDetail> {
  return request<RecordingDetail>("/api/recordings", {
    method: "POST",
    body: priority === undefined ? { account_id: accountId } : { account_id: accountId, priority },
  });
}

export function getRecording(id: number): Promise<RecordingDetail> {
  return request<RecordingDetail>(`/api/recordings/${id}`);
}

export function startRecording(id: number): Promise<RecordingDetail> {
  return request<RecordingDetail>(`/api/recordings/${id}/start`, { method: "POST" });
}

export function stopRecording(id: number): Promise<RecordingDetail> {
  return request<RecordingDetail>(`/api/recordings/${id}/stop`, { method: "POST" });
}

export function cancelRecording(id: number): Promise<RecordingDetail> {
  return request<RecordingDetail>(`/api/recordings/${id}/cancel`, { method: "POST" });
}

export function retryRecording(id: number): Promise<RecordingDetail> {
  return request<RecordingDetail>(`/api/recordings/${id}/retry`, { method: "POST" });
}

export function updateRecordingPriority(id: number, priority: number): Promise<RecordingDetail> {
  return request<RecordingDetail>(`/api/recordings/${id}`, {
    method: "PATCH",
    body: { priority },
  });
}

export function getRecordingEvents(id: number): Promise<RecordingEvent[]> {
  return request<RecordingEvent[]>(`/api/recordings/${id}/events`);
}

export function deleteRecordingFile(id: number): Promise<void> {
  return request<void>(`/api/recordings/${id}/file`, { method: "DELETE" });
}

export function recordingDownloadUrl(id: number): string {
  const token = getToken() ?? "";
  return `/api/recordings/${id}/download?token=${encodeURIComponent(token)}`;
}

/* ---------------- Queue ---------------- */

export function getQueue(): Promise<Recording[]> {
  return request<Recording[]>("/api/queue");
}

export function getQueueStatus(): Promise<QueueStatus> {
  return request<QueueStatus>("/api/queue/status");
}

export function getQueueActive(): Promise<RecordingDetail[]> {
  return request<RecordingDetail[]>("/api/queue/active");
}

/* ---------------- Resources / overview ---------------- */

export function getHostResources(): Promise<HostResources> {
  return request<HostResources>("/api/host/resources");
}

export function getOverview(): Promise<Overview> {
  return request<Overview>("/api/overview");
}

/* ---------------- System ---------------- */

export function getHealth(): Promise<Health> {
  return request<Health>("/api/health");
}

export function getSystemSummary(): Promise<SystemSummary> {
  return request<SystemSummary>("/api/system/summary");
}

/* ---------------- Settings ---------------- */

export function getSettings(): Promise<Settings> {
  return request<Settings>("/api/settings");
}

export type SettingsPatch = Partial<Settings>;

export function updateSettings(patch: SettingsPatch): Promise<Settings> {
  return request<Settings>("/api/settings", { method: "PATCH", body: patch });
}
