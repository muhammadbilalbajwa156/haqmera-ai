/** Firebase Authentication over its public REST API (no SDK): email/password sign-up, sign-in, refresh, reset. */
import { API_BASE, FIREBASE_API_KEY, LOCAL_DEV_LOGIN } from "./config";

const IDT = "https://identitytoolkit.googleapis.com/v1/accounts";
const STS = "https://securetoken.googleapis.com/v1/token";
const STORAGE_KEY = "haqmera.auth.v1";

export type AuthSession = { uid: string; email: string; idToken: string; refreshToken: string; expiresAt: number };

export class AuthError extends Error {
  constructor(public code: string) {
    super(code);
  }
}

function storage(): Storage | null {
  try {
    return typeof window !== "undefined" && window.localStorage ? window.localStorage : null;
  } catch {
    return null;
  }
}

export function loadSession(): AuthSession | null {
  try {
    const raw = storage()?.getItem(STORAGE_KEY);
    if (!raw) return null;
    const value = JSON.parse(raw) as AuthSession;
    return value && value.uid && value.refreshToken ? value : null;
  } catch {
    return null;
  }
}

export function saveSession(session: AuthSession | null): void {
  try {
    const store = storage();
    if (!store) return;
    if (session) store.setItem(STORAGE_KEY, JSON.stringify(session));
    else store.removeItem(STORAGE_KEY);
  } catch {
    /* storage blocked: session stays in memory only */
  }
}

async function post(url: string, body: Record<string, unknown>, form = false): Promise<any> {
  if (!FIREBASE_API_KEY) throw new AuthError("CONFIG_MISSING");
  let response: Response;
  try {
    response = await fetch(`${url}?key=${encodeURIComponent(FIREBASE_API_KEY)}`, {
      method: "POST",
      headers: { "Content-Type": form ? "application/x-www-form-urlencoded" : "application/json" },
      body: form ? new URLSearchParams(body as Record<string, string>).toString() : JSON.stringify(body),
    });
  } catch {
    throw new AuthError("NETWORK");
  }
  const json = await response.json().catch(() => ({}));
  if (!response.ok) {
    const raw = String(json?.error?.message ?? "UNKNOWN");
    throw new AuthError(raw.split(" ")[0]?.split(":")[0] || "UNKNOWN");
  }
  return json;
}

function fromSignIn(json: any): AuthSession {
  return {
    uid: json.localId,
    email: json.email,
    idToken: json.idToken,
    refreshToken: json.refreshToken,
    expiresAt: Date.now() + (Number(json.expiresIn) - 60) * 1000,
  };
}

/** Accept a short-lived token minted by the developer's local API. Keep it in memory. */
export async function signInLocal(token: string): Promise<AuthSession> {
  const payload = /^haqmera-dev-v1\.([\w-]+)\.[\w-]+$/.exec(token)?.[1];
  if (!LOCAL_DEV_LOGIN || !payload || token.length > 4096) {
    throw new AuthError("LOCAL_TOKEN_INVALID");
  }
  const response = await fetch(`${API_BASE}/preferences`, {
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
    redirect: "error",
  });
  if (!response.ok) throw new AuthError("LOCAL_TOKEN_INVALID");

  // Use claims for local session display and expiry only after the API verifies the signature.
  const decoded = atob(payload.replace(/-/g, "+").replace(/_/g, "/"));
  const { sub, exp } = JSON.parse(new TextDecoder().decode(Uint8Array.from(decoded, (c) => c.charCodeAt(0))));
  return { uid: sub, email: "", idToken: token, refreshToken: "", expiresAt: exp * 1000 };
}

export async function signUp(email: string, password: string): Promise<AuthSession> {
  return fromSignIn(await post(`${IDT}:signUp`, { email, password, returnSecureToken: true }));
}

export async function signIn(email: string, password: string): Promise<AuthSession> {
  return fromSignIn(await post(`${IDT}:signInWithPassword`, { email, password, returnSecureToken: true }));
}

export async function sendPasswordReset(email: string): Promise<void> {
  await post(`${IDT}:sendOobCode`, { requestType: "PASSWORD_RESET", email });
}

export async function refresh(session: AuthSession): Promise<AuthSession> {
  if (!session.refreshToken) throw new AuthError("SESSION_EXPIRED");
  const json = await post(STS, { grant_type: "refresh_token", refresh_token: session.refreshToken }, true);
  return {
    uid: json.user_id,
    email: session.email,
    idToken: json.id_token,
    refreshToken: json.refresh_token,
    expiresAt: Date.now() + (Number(json.expires_in) - 60) * 1000,
  };
}

/** Localization keys for the Firebase error codes a worker can trigger. */
export function authErrorKey(code: string): string {
  switch (code) {
    case "EMAIL_EXISTS":
      return "auth_email_exists";
    case "EMAIL_NOT_FOUND":
    case "INVALID_PASSWORD":
    case "INVALID_LOGIN_CREDENTIALS":
      return "auth_wrong_credentials";
    case "WEAK_PASSWORD":
      return "auth_weak_password";
    case "INVALID_EMAIL":
      return "auth_invalid_email";
    case "TOO_MANY_ATTEMPTS_TRY_LATER":
      return "auth_too_many";
    case "NETWORK":
      return "network_error";
    default:
      return "auth_failed";
  }
}
