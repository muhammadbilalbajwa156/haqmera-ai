import { Platform } from "react-native";
import {
  api,
  ApiError,
  get,
  newIdempotencyKey,
  patch,
  post,
  type RequestOptions,
} from "./client";
import type { Locale } from "../locale";

type Localisation = {
  language: Locale;
  direction: "ltr" | "rtl";
  font_hint: string;
};
export type OnboardingStep =
  | "language"
  | "name"
  | "occupation"
  | "province"
  | "district"
  | "employment_type"
  | "start_date"
  | "wage"
  | "hours"
  | "payment_schedule"
  | "weekly_holidays"
  | "employer"
  | "review";
export type Consent =
  | "store_profile_details"
  | "store_employment_details"
  | "store_wage_records"
  | "store_conversation_history";
export type Consents = Partial<Record<Consent, boolean>>;
export type OnboardingTurn = {
  status: "not_started" | "in_progress" | "awaiting_confirmation" | "completed";
  step: OnboardingStep;
  question: string;
  acknowledgement?: string | null;
  heard?: string | null;
  review_decision?: "approve" | "change" | null;
  speak_text: string;
  input_kind:
    | "choice"
    | "multi_choice"
    | "text"
    | "number"
    | "date"
    | "money"
    | "confirm";
  options: { value: string; label: string }[];
  optional: boolean;
  answered: number;
  total: number;
  summary: Record<string, unknown>;
  understood: Record<string, unknown>;
  error: string | null;
  localisation: Localisation;
  revision: string;
};
export type Answer = { step: OnboardingStep } & (
  | {
      value:
        | string
        | string[]
        | { amount: string; period: "daily" | "weekly" | "monthly" };
    }
  | { text: string }
  | { skip: true }
);

async function withHeaders<T>(
  method: "GET" | "POST" | "PATCH",
  path: string,
  options: RequestOptions,
) {
  const response = await api<Response>(method, path, { ...options, raw: true });
  const envelope = (await response.json()) as { ok: boolean; data: T | null };
  if (!envelope.ok || envelope.data === null)
    throw new ApiError(502, "INVALID_RESPONSE", "Missing response data.");
  return { data: envelope.data, headers: response.headers };
}
async function onboarding(
  method: "GET" | "POST",
  path: string,
  options: RequestOptions,
): Promise<OnboardingTurn> {
  const { data, headers } = await withHeaders<Omit<OnboardingTurn, "revision">>(
    method,
    path,
    options,
  );
  // Compressing proxies (e.g. Vercel) weaken ETags to W/"n"; the draft revision is the quoted number.
  const revision = headers.get("ETag")?.replace(/^W\//, "");
  if (!revision || !/^"\d+"$/.test(revision))
    throw new ApiError(502, "INVALID_RESPONSE", "Missing draft revision.");
  return { ...data, revision };
}
export const getOnboarding = (signal?: AbortSignal) =>
  onboarding("GET", "/onboarding/status", { signal });
export const startOnboarding = (
  language: Locale | undefined,
  signal?: AbortSignal,
) =>
  onboarding("POST", "/onboarding/start", {
    body: { language },
    signal,
    idempotencyKey: newIdempotencyKey(),
  });
export const answerOnboarding = (
  body: Answer,
  revision: string,
  signal?: AbortSignal,
) =>
  onboarding("POST", "/onboarding/respond", {
    body,
    signal,
    headers: { "If-Match": revision },
  });
export function answerOnboardingVoice(
  audio: Blob,
  extension: string,
  step: OnboardingStep,
  revision: string,
  signal: AbortSignal,
) {
  const form = new FormData();
  form.append("audio", audio, `answer.${extension}`);
  form.append("step", step);
  return onboarding("POST", "/onboarding/voice", {
    form,
    signal,
    headers: { "If-Match": revision },
  });
}
export const confirmOnboarding = (
  approved: boolean,
  revision: string,
  consents: Consents,
  signal?: AbortSignal,
) =>
  onboarding("POST", "/onboarding/confirm", {
    body: { approved, consents },
    signal,
    headers: { "If-Match": revision },
  });

export type ServerPreferences = {
  language: Locale;
  language_confirmed: boolean;
  script: "native" | "roman";
  quiet_mode: boolean;
  auto_greeting: boolean;
  greeting_frequency: "every_open" | "once_per_day" | "off";
  assistant_voice: "female" | "male";
  accessibility_mode: "standard" | "low_literacy" | "screen_reader";
  text_size: "normal" | "large" | "extra_large";
  voice_first: boolean;
  listening_timeout_seconds: number;
};
export type PreferencesPatch = Partial<
  Omit<ServerPreferences, "language_confirmed">
>;
type PreferencesView = {
  preferences: ServerPreferences;
  localisation: Localisation;
};
export type ServerProfile = {
  display_name: string | null;
  onboarding_completed: boolean;
  consents: Consents;
  version: number;
  employment: {
    occupation: string | null;
    city: string | null;
    agreed_rate_pkr: string | null;
    standard_hours_per_day: string | null;
  };
};
export type Employment = {
  employment_id: string;
  is_primary: boolean;
  status: "active" | "ended";
  occupation: string | null;
  district: string | null;
  wage_amount_pkr: string | null;
  hours_per_day: string | null;
  payment_schedule: string | null;
};
export const getProfile = (signal?: AbortSignal) =>
  get<ServerProfile>("/profile", { signal });
export const getJobs = (signal?: AbortSignal) =>
  get<Employment[]>("/employment", { signal });
export const getPreferences = (signal?: AbortSignal) =>
  get<PreferencesView>("/preferences", { signal });
export const updatePreferences = (
  body: PreferencesPatch,
  signal?: AbortSignal,
) => patch<PreferencesView>("/preferences", body, { signal });
export const updateConsents = (consents: Consents, signal?: AbortSignal) =>
  patch<ServerProfile>("/profile/consents", { consents }, { signal });
export const changeName = (
  display_name: string,
  version: number,
  signal?: AbortSignal,
) =>
  patch<ServerProfile>(
    "/profile",
    { display_name },
    { headers: { "If-Match": `"${version}"` }, signal },
  );

export async function selectLanguageByName(
  languageName: string,
  locale: Locale,
  signal: AbortSignal,
) {
  const key = newIdempotencyKey();
  const session = await post<{ session_id: string }>("/sessions", undefined, {
    idempotencyKey: key,
    signal,
  });
  return post<{
    status: string;
    message: string;
    ui_preferences: { language: Locale } | null;
  }>(
    "/assistant/message",
    {
      session_id: session.session_id,
      client_operation_id: key,
      action: "LANGUAGE_SELECTION",
      action_payload: { language: languageName, script: "native" },
      client_language: locale,
      client_script: "native",
    },
    { signal },
  );
}

export type PendingChange = {
  confirmation_id: string;
  session_id: string;
  expires_at: string;
  change: { kind: string; summary_for_user: string };
};
export const getPendingChanges = (signal?: AbortSignal) =>
  get<{ pending_actions: PendingChange[] }>("/assistant/memory", {
    query: { categories: "pending_actions" },
    signal,
  });
export const decidePendingChange = (
  change: PendingChange,
  approved: boolean,
  key: string,
  signal: AbortSignal,
) =>
  post<{ status: string; message: string; ui_preferences?: { language: Locale } | null }>(
    "/agent/confirm",
    {
      session_id: change.session_id,
      confirmation_id: change.confirmation_id,
      approved,
    },
    { signal, idempotencyKey: key },
  );

type AssistantAction = { action: string; label: string };
export type Greeting = {
  localisation?: Localisation;
  reason:
    | "ok"
    | "quiet_mode"
    | "disabled"
    | "duplicate"
    | "frequency"
    | "onboarding_required";
  text: string;
  speak: boolean;
  fallback_prompt: string;
  requires_user_gesture: boolean;
  recommendations: AssistantAction[];
};
type GreetingEvent = "app_open" | "foreground" | "manual_replay";
export const getGreeting = (event: GreetingEvent, signal?: AbortSignal) =>
  post<Greeting>(
    "/assistant/greeting",
    { event, client_platform: Platform.OS },
    { signal },
  );
export type SpeechSource = "greeting" | "tour_step" | "onboarding_question";
export const getSpeech = (
  source: SpeechSource,
  signal: AbortSignal,
  index?: number,
) =>
  post<{ audio_base64: string; mime_type: "audio/mpeg" }>(
    "/assistant/speech",
    // Google marks its Punjabi voices experimental; the app still speaks Punjabi everywhere.
    { source, index, allow_experimental: true },
    { signal },
  );

export type TourAction =
  | "play"
  | "pause"
  | "next"
  | "previous"
  | "replay"
  | "skip"
  | "complete";
export type Tour = {
  state: "not_started" | "playing" | "paused" | "completed" | "skipped";
  current_index: number;
  steps: {
    index: number;
    title: string;
    text: string;
    action: AssistantAction | null;
  }[];
};
export const getTour = (signal?: AbortSignal) =>
  get<Tour>("/assistant/tour", { signal });
export const progressTour = (
  action: TourAction,
  signal: AbortSignal,
  index?: number,
) => post<Tour>("/assistant/tour/progress", { action, index }, { signal });

export async function transcribe(
  audio: Blob,
  extension: string,
  language: Locale,
  signal: AbortSignal,
) {
  const key = newIdempotencyKey();
  const { session_id } = await post<{ session_id: string }>(
    "/voice/session",
    { language },
    { signal, idempotencyKey: key },
  );
  try {
    const form = new FormData();
    form.append("session_id", session_id);
    form.append("utterance_id", key);
    form.append("language_hint", language);
    form.append("audio", audio, `answer.${extension}`);
    return await api<{ status: "ok" | "no_speech" | "error"; text: string }>(
      "POST",
      "/voice/transcribe",
      {
        form,
        signal,
        idempotencyKey: key,
      },
    );
  } finally {
    void post("/voice/end", { session_id }).catch(() => undefined);
  }
}

export type WageAnalysis = {
  has_records: boolean;
  status: "complete" | "incomplete";
  totals: {
    expected_pkr: string | null;
    received_pkr: string;
    outstanding_pkr: string | null;
    days_worked: number;
  };
  series: {
    period_start: string;
    expected_pkr: string | null;
    received_pkr: string;
    outstanding_pkr: string | null;
    underpaid_days: number;
  }[];
};
export type DiaryReceipt = {
  record_id: string;
  work_date: string;
  kind: string;
  amount_pkr: string | null;
  payment_date: string | null;
  cash_received_pkr?: string | null;
  linked_wage_entry_id?: string | null;
};
type LegacyReceipt = {
  entry_id: string;
  work_date: string;
  amount_received_pkr: string;
};
export const getAnalysis = (
  start: string,
  end: string,
  signal?: AbortSignal,
  employment_id?: string,
) =>
  get<WageAnalysis>("/wages/analysis", {
    query: { start, end, granularity: "day", employment_id },
    signal,
  });
export const getRecentDiary = (signal?: AbortSignal) =>
  get<DiaryReceipt[]>("/diary/records", { query: { limit: 5 }, signal });
export const getRecentWages = (signal?: AbortSignal) =>
  get<LegacyReceipt[]>("/wages", { query: { limit: 5 }, signal });
export const addReceipt = (
  amount_pkr: string,
  date: string,
  idempotencyKey: string,
  signal: AbortSignal,
  employment_id?: string,
) =>
  post<DiaryReceipt>(
    "/diary/records",
    {
      kind: "payment",
      amount_pkr,
      work_date: date,
      payment_date: date,
      employment_id,
    },
    { idempotencyKey, signal },
  );

export type Alert = {
  alert_id: string;
  status: "active" | "read" | "dismissed" | "resolved";
  title: string;
  message: string;
  actions: AssistantAction[];
  record_ids: string[];
  created_at: string;
};
export type Notification = {
  notification_id: string;
  source: "alert" | "reminder";
  source_id: string;
  delivery_key: string;
  title: string;
  body: string;
  read: boolean;
  created_at: string;
  message_key: string;
  params: Record<string, string>;
};
export type Reminder = { reminder_id: string; kind: string; enabled: boolean };
export type CaseUpdate = {
  case_id: string;
  category: string;
  internal_status: string;
  external_status: string;
  updated_at: string;
};
export const getAlerts = (signal?: AbortSignal, active = false) =>
  get<Alert[]>(
    active
      ? "/alerts?status=active&limit=5"
      : "/alerts?status=active&status=read&limit=100",
    { signal },
  );
export const getAlert = (id: string, signal?: AbortSignal) =>
  get<Alert>(`/alerts/${encodeURIComponent(id)}`, { signal });
export const updateAlert = (
  id: string,
  action: "read" | "dismiss",
  signal: AbortSignal,
) =>
  post<Alert>(`/alerts/${encodeURIComponent(id)}/${action}`, undefined, {
    signal,
  });
export const getNotifications = (signal?: AbortSignal) =>
  get<Notification[]>("/notifications", { query: { limit: 100 }, signal });
export const readNotification = (id: string, signal: AbortSignal) =>
  post<Notification>(
    `/notifications/${encodeURIComponent(id)}/read`,
    undefined,
    { signal },
  );
export const getReminders = (signal?: AbortSignal) =>
  get<Reminder[]>("/reminders", { signal });
export const updateReminder = (
  id: string,
  enabled: boolean,
  signal: AbortSignal,
) =>
  patch<Reminder>(
    `/reminders/${encodeURIComponent(id)}`,
    { enabled },
    { signal },
  );
export const getCaseUpdates = (signal?: AbortSignal) =>
  get<CaseUpdate[]>("/cases", { query: { limit: 5 }, signal });

export type Aggregate = {
  intent: string | null;
  agent: string | null;
  count: number;
  p50_ms: number;
  p95_ms: number;
  model_calls: number;
  tool_calls: number;
  statuses: Record<string, number>;
  tokens: Record<string, number>;
  est_cost_usd: number | null;
  errors: Record<string, number>;
};
export type Trace = {
  request_id: string;
  agents: string[];
  intents: string[];
  status: string;
  duration_ms: number;
  model_calls: number;
  tool_calls: number;
  models_used: string[];
  tools_used: string[];
  tool_statuses: Record<string, string>;
  tokens: Record<string, number>;
  est_cost_usd: number | null;
  errors: string[];
};
export const getAggregates = (signal?: AbortSignal) =>
  get<Aggregate[]>("/dev/observability/summary", { signal });
export const getTraces = (signal?: AbortSignal) =>
  get<Trace[]>("/dev/traces/recent", { query: { limit: 25 }, signal });
