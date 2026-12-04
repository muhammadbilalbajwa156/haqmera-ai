/**
 * Runtime configuration. Only public values live in the frontend: the API base path and the project's
 * public Firebase browser key (identity toolkit). No service-account credentials or private keys.
 */
export const API_BASE: string = (process.env.EXPO_PUBLIC_API_BASE ?? "/api/v1").replace(/\/$/, "");
export const FIREBASE_API_KEY: string = process.env.EXPO_PUBLIC_FIREBASE_API_KEY ?? "";
export const LOCAL_DEV_LOGIN = process.env.EXPO_PUBLIC_LOCAL_DEV_LOGIN === "true"
  && API_BASE === "/api/v1"
  && typeof window !== "undefined"
  && ["localhost", "127.0.0.1", "[::1]"].includes(window.location.hostname);
/** WebSocket URL for Gemini Live; derived from the page origin when the API is same-origin. */
export function liveSocketUrl(): string {
  const base = process.env.EXPO_PUBLIC_LIVE_URL;
  if (base) return base;
  if (typeof window !== "undefined" && window.location) {
    const scheme = window.location.protocol === "https:" ? "wss:" : "ws:";
    return `${scheme}//${window.location.host}${API_BASE}/voice/live`;
  }
  return "";
}
