import { api, get, patch, post } from "./client";

export type VoiceLanguage = "ur" | "en" | "pa";
export type VoiceScript = "native" | "roman";
export type FinancialReadback = { amount_pkr?: string; work_date?: string; payment_date?: string };
export type PendingConfirmation = {
  confirmation_id: string;
  session_id: string;
  expires_at: string;
  resolved?: boolean;
  reply_language?: VoiceLanguage;
  reply_script?: VoiceScript;
  change: { summary_for_user: string; kind: string; payload: Record<string, unknown> };
};
export type VoicePersona = { name: string; language: VoiceLanguage; experimental: boolean };
export type VoicePreferences = {
  autoplay: boolean;
  preferences: { language: VoiceLanguage; quiet_mode: boolean; listening_timeout_seconds: number };
  active_voice: VoicePersona;
  voices: Record<VoiceLanguage, VoicePersona>;
};
export type ReviewData = {
  pending_confirmation?: PendingConfirmation | null;
  confirmation_readback?: string | null;
  financial_readback?: FinancialReadback[];
  review_flags?: string[];
};
export type VoiceSession = ReviewData & {
  session_id: string;
  expires_at: string;
  limits: { audio_bytes: number; audio_seconds: number };
};
export type AgentReply = {
  message: string;
  status: "success" | "partial_success" | "needs_clarification" | "needs_confirmation" |
    "permission_denied" | "unsupported" | "feature_not_implemented" | "failed";
  language: VoiceLanguage;
  script?: VoiceScript;
  ui_preferences?: { language: VoiceLanguage } | null;
  results?: { data: Record<string, unknown>; error_code?: string | null }[];
  pending_confirmation?: PendingConfirmation | null;
};
type Speakable = { first: string; more: string[] };
export type VoiceReply = ReviewData & {
  response_id: string;
  status: string;
  text: string;
  speakable: Speakable;
  interrupted: boolean;
  retryable: boolean;
  assistant?: AgentReply | null;
  transcription?: { text: string; language?: VoiceLanguage; status: "ok" | "no_speech" | "error"; error?: string | null } | null;
};
export type ConfirmationReply = {
  status: "ask_again" | "select_employer" | "resolved" | "failed" | "retry";
  text: string;
  response_id?: string | null;
  speakable: Speakable;
  interrupted: boolean;
  assistant?: AgentReply | null;
};
export type SpeechAudio = { mime_type: string; audio_base64: string };
type Synthesis = { status: "ok" | "text_only"; audio?: SpeechAudio | null; error?: string | null };
export type EvidenceUpload = { evidence_id: string; content_type: string; scan_status: string; retention_until?: string };
export type UploadFile = { name: string; mimeType: string; uri: string; file?: File; size?: number };

export const getVoicePreferences = (signal?: AbortSignal) => get<VoicePreferences>("/voice/preferences", { signal });
export const updateVoicePreferences = (values: { quiet_mode?: boolean; autoplay?: boolean }, signal?: AbortSignal) =>
  patch<VoicePreferences>("/voice/preferences", values, { signal });

export const createConversation = (key: string, signal?: AbortSignal) =>
  post<{ session_id: string }>("/sessions", undefined, { idempotencyKey: key, signal });

export const openVoiceSession = (language: VoiceLanguage, key: string, signal?: AbortSignal) =>
  post<VoiceSession>("/voice/session", { language }, { idempotencyKey: key, signal });

export const resumeVoiceSession = (session_id: string, signal?: AbortSignal) =>
  post<VoiceSession>("/voice/session", { session_id }, { signal });

type TurnInput = { audio: Blob } | { transcript: string; confidence?: number };

export function sendVoiceTurn(session_id: string, utterance_id: string, language_hint: VoiceLanguage,
  input: TurnInput, signal?: AbortSignal) {
  const fields = { session_id, utterance_id, language_hint };
  const options = { idempotencyKey: utterance_id, signal };
  if ("transcript" in input) return post<VoiceReply>("/voice/message", { ...fields, ...input }, options);
  const form = new FormData();
  Object.entries(fields).forEach(([name, value]) => form.append(name, value));
  form.append("audio", input.audio, "turn.wav");
  return api<VoiceReply>("POST", "/voice/message", { ...options, form });
}

export const sendTextTurn = (session_id: string, client_operation_id: string, text: string,
  client_language: VoiceLanguage, signal?: AbortSignal) =>
  post<AgentReply>("/assistant/message", {
    session_id, client_operation_id, text, source: "text", client_language, client_script: "native",
  }, { idempotencyKey: client_operation_id, signal });

export const reviewAgentAction = (session_id: string, confirmation_id: string, approved: boolean,
  key: string, signal?: AbortSignal) =>
  post<AgentReply>("/agent/confirm", { session_id, confirmation_id, approved }, { idempotencyKey: key, signal });

export const reviewVoiceAction = (session_id: string, confirmation_id: string, approved: boolean,
  utterance_id: string, signal?: AbortSignal) =>
  post<ConfirmationReply>("/voice/confirm-action", {
    session_id, confirmation_id, transcript: approved ? "yes" : "no", utterance_id,
  }, { idempotencyKey: utterance_id, signal });

type SpeechInput = { response_id: string; chunk_index: number } | { text: string };
export const synthesizeVoice = (session_id: string, input: SpeechInput, allow_experimental: boolean, signal?: AbortSignal) =>
  post<Synthesis>("/voice/synthesize", { session_id, ...input, allow_experimental }, { signal });

export const interruptVoice = (session_id: string, response_id?: string, signal?: AbortSignal) =>
  post<unknown>("/voice/interrupt", { session_id, response_id }, { signal });

export const endVoice = (session_id: string, signal?: AbortSignal) => post<unknown>("/voice/end", { session_id }, { signal });

export function uploadVoiceDocument(file: UploadFile, key: string, signal?: AbortSignal) {
  const form = new FormData();
  if (file.file) form.append("file", file.file, file.name);
  else form.append("file", { uri: file.uri, name: file.name, type: file.mimeType } as unknown as Blob);
  form.append("category", "document");
  return api<EvidenceUpload>("POST", "/evidence", { form, idempotencyKey: key, signal });
}
