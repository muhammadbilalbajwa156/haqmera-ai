/**
 * The single HaqMera API client. Every call goes through `api()`: bearer auth from the session, the standard
 * {ok, data, error} envelope, one token refresh on 401, typed errors, cancellation and idempotency keys.
 * The user identity always comes from the verified token on the server; the client never sends a user_id.
 */
import { API_BASE } from "./config";
import { type AuthSession, refresh, saveSession } from "./auth";

export type ApiErrorBody = { code: string; message: string; details?: Record<string, unknown>; retryable?: boolean };

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public retryable = false,
    public retryAfterSeconds?: number,
    public details?: Record<string, unknown>,
  ) {
    super(message);
  }
}

type SessionRef = { get: () => AuthSession | null; set: (session: AuthSession | null) => void };
let sessionRef: SessionRef | undefined;
let refreshing: { owner: SessionRef; session: AuthSession; promise: Promise<AuthSession | null> } | undefined;

/** Wired by the AuthProvider so the client can read and refresh the current session. */
export function bindSession(ref: SessionRef) {
  sessionRef = ref;
  return () => {
    if (sessionRef === ref) sessionRef = undefined;
  };
}

async function validToken(owner: SessionRef | undefined, rejectedToken?: string): Promise<string | null> {
  if (!owner || sessionRef !== owner) return null;
  const session = owner.get();
  if (!session) return null;
  if (refreshing?.owner === owner && refreshing.session === session) {
    return (await refreshing.promise)?.idToken ?? null;
  }
  if (session.idToken !== rejectedToken && session.expiresAt > Date.now()) return session.idToken;
  const isCurrent = () => sessionRef === owner && owner.get() === session;
  const promise = refresh(session)
    .then((next) => {
      if (!isCurrent()) return null;
      owner.set(next);
      saveSession(next);
      return next;
    })
    .catch(() => {
      if (isCurrent()) {
        owner.set(null);
        saveSession(null);
      }
      return null;
    })
    .finally(() => {
      if (refreshing?.promise === promise) refreshing = undefined;
    });
  refreshing = { owner, session, promise };
  return (await promise)?.idToken ?? null;
}

export function newIdempotencyKey(): string {
  const random = typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`;
  return random.replace(/[^A-Za-z0-9-]/g, "").slice(0, 64);
}

export type RequestOptions = {
  body?: unknown;
  form?: FormData;
  query?: Record<string, string | number | boolean | undefined | null>;
  headers?: Record<string, string>;
  idempotencyKey?: string;
  signal?: AbortSignal;
  transport?: typeof fetch;
  raw?: boolean; // return the Response (binary downloads such as PDFs)
  auth?: boolean; // default true
};

function url(path: string, query?: RequestOptions["query"]): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
  }
  const qs = params.toString();
  return `${API_BASE}${path.startsWith("/") ? path : `/${path}`}${qs ? `?${qs}` : ""}`;
}

export async function api<T = any>(method: string, path: string, options: RequestOptions = {}): Promise<T> {
  const owner = sessionRef;
  const send = async (rejectedToken?: string) => {
    const headers: Record<string, string> = { ...(options.headers ?? {}) };
    let token: string | null = null;
    if (options.auth !== false) {
      token = await validToken(owner, rejectedToken);
      if (!token || sessionRef !== owner || !owner?.get()) {
        throw new ApiError(401, "UNAUTHENTICATED", "Sign in to continue.");
      }
      headers.Authorization = `Bearer ${token}`;
    }
    if (options.idempotencyKey) headers["Idempotency-Key"] = options.idempotencyKey;
    let body: BodyInit | undefined;
    if (options.form) body = options.form;
    else if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(options.body);
    }
    try {
      const response = await (options.transport ?? fetch)(url(path, options.query), {
        method, headers, body, signal: options.signal,
      });
      return { response, token };
    } catch (error) {
      if ((error as Error)?.name === "AbortError") throw error;
      throw new ApiError(0, "NETWORK", "Network unavailable.", true);
    }
  };
  const first = await send();
  const { response } = first.response.status === 401 && first.token ? await send(first.token) : first;
  if (options.raw && response.ok) return response as unknown as T;
  const json = await response.json().catch(() => null);
  if (!response.ok || !json || json.ok === false) {
    const error: ApiErrorBody = json?.error ?? { code: "HTTP_" + response.status, message: response.statusText };
    const retryAfter = Number(response.headers.get("Retry-After") ?? "") || undefined;
    throw new ApiError(response.status, error.code, error.message, Boolean(error.retryable), retryAfter, error.details);
  }
  return json.data as T;
}

export const get = <T = any>(path: string, options?: RequestOptions) => api<T>("GET", path, options);
export const post = <T = any>(path: string, body?: unknown, options?: RequestOptions) =>
  api<T>("POST", path, { ...options, body });
export const patch = <T = any>(path: string, body?: unknown, options?: RequestOptions) =>
  api<T>("PATCH", path, { ...options, body });
export const del = <T = any>(path: string, body?: unknown, options?: RequestOptions) =>
  api<T>("DELETE", path, { ...options, body });
