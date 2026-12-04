import { api, del, get, newIdempotencyKey, patch, post, ApiError } from "./client";

export type Language = "en" | "ur" | "pa";
export type PdfLanguage = "en" | "ur";
export const evidenceCategories = [
  "salary_receipt", "bank_transfer", "employment_contract", "conversation",
  "photo", "audio_statement", "document", "other",
] as const;
export type EvidenceCategory = typeof evidenceCategories[number];
export type Evidence = {
  evidence_id: string; title: string | null; category: EvidenceCategory; content_type: string;
  size_bytes: number; scan_status: string; retention_until: string | null; created_at: string;
  extraction_ids: string[]; case_ids: string[]; linked_record_ids: string[]; sha256: string; status: string;
};
export type EvidenceDetail = Evidence & {
  access_history: { action: string; at: string }[]; access_count_returned: number;
};
export type UploadAsset = { name: string; mime: string; size?: number; value: File | { uri: string; type: string; name: string } };
export type ReviewDecision = "confirmed" | "corrected" | "rejected";
export type FieldReview = { field_index: number; decision: ReviewDecision; corrected_value?: string };
export type Extraction = {
  extraction_id: string; evidence_id: string; status: "proposed" | "reviewed" | "failed";
  authenticity_note: string; warnings: string[];
  fields: { name: string; value?: string | null; corrected_value?: string | null; review: ReviewDecision | "proposed";
    confidence: "high" | "medium" | "low"; readable: boolean }[];
};

export const issues = [
  "unpaid_wages", "underpayment", "unfair_deductions", "overtime_unpaid", "below_minimum_wage",
  "unsafe_conditions", "harassment", "wrongful_termination", "other",
] as const;
export type Issue = typeof issues[number];
export const portalIssues = ["wages", "unsafe_conditions", "harassment", "social_security", "government_service", "other"] as const;
export type PortalIssue = typeof portalIssues[number];
export const jurisdictions = [
  "punjab", "sindh", "khyber_pakhtunkhwa", "balochistan", "islamabad", "gilgit_baltistan", "azad_kashmir", "federal",
] as const;
export type Jurisdiction = typeof jurisdictions[number];
export type Citation = {
  source_id: string; title: string; section_ref?: string | null; official_url?: string | null;
  effective_date?: string | null; last_verified?: string | null; jurisdiction: Jurisdiction; verification_status: string;
};
export type Fact = {
  key: string; value: string; provenance: string; confirmed: boolean;
  evidence_ids: string[]; record_ids: string[]; citations: Citation[];
};
export type InvestigationRequest = {
  start: string; end: string; issue: Issue; employment_id?: string; evidence_ids?: string[]; user_account?: string;
};
export type Investigation = {
  investigation_id: string; issue: Issue; period_start: string; period_end: string;
  jurisdiction?: Jurisdiction | null; user_account?: string | null; outstanding_pkr?: string | null;
  confirmed: Fact[]; unverified: Fact[]; calculations: Fact[]; legal_references: Citation[];
  evidence_ids: string[]; missing_evidence: string[]; uncertainties: string[]; next_steps: string[];
  assessment_concerns: { concern_id: string; message_key: string; amount_pkr?: string | null; citations: Citation[] }[];
};
export type Authority = {
  authority_id: string; name: string; name_ur?: string | null; phone?: string | null; address?: string | null;
  portal_url?: string | null; source_url?: string | null; last_verified?: string | null;
  verification_status: string; emergency: boolean; required_documents: string[];
};
export type PortalOption = { authority: Authority; name: string; steps: string[]; note: string; needs_native_review: boolean };
export type PortalList = { portals: PortalOption[]; other_contacts: PortalOption[] };
export type ComplaintFields = {
  worker_name: string; worker_contact: string | null; employer_name: string; employer_address: string | null;
  description: string; requested_resolution: string; evidence_ids: string[];
};
export type ComplaintEdit = Partial<ComplaintFields> & { language?: PdfLanguage; authority_id?: string | null };
export type ComplaintBinding = { version: number; content_sha256: string };
export type ComplaintVersion = ComplaintBinding & {
  created_at: string; investigation_id?: string | null;
  content: ComplaintFields & {
    language: PdfLanguage; issue: Issue; authority_id: string | null; employment_summary: Fact[];
    relevant_dates: Fact[]; calculations: Fact[]; payment_history: Fact[]; legal_references: Citation[];
  };
};
export type Complaint = {
  complaint_id: string; current_version: number; versions: ComplaintVersion[]; version_lock: number; status: string;
  approval?: ComplaintBinding | null; submitted_version?: number | null; case_id?: string | null;
  authority?: Authority | null; authority_id?: string | null; official_reference?: string | null;
};
type GenerateComplaint = { investigation_id: string; language: PdfLanguage; authority_id?: string };
export type Handoff = ComplaintBinding & { action: "portal_opened" | "submission_confirmed_by_user"; authority_id?: string };
export type ComplaintReference = ComplaintBinding & { official_reference: string; authority_id?: string };

export type CaseFilter = "active" | "resolved";
export type InternalStatus = "open" | "awaiting_user" | "waiting_authority" | "resolved" | "closed";
export type ExternalStatus = "not_submitted" | "submission_confirmed" | "reference_received" | "under_review" | "resolved";
export type CaseRecord = {
  case_id: string; complaint_id: string; complaint_version: number; category: Issue;
  internal_status: InternalStatus; external_status: ExternalStatus; external_status_source: "none" | "user" | "integration";
  official_reference?: string | null; resolution?: string | null; next_follow_up?: string | null;
  evidence_ids: string[]; created_at: string;
};
export type CaseEvent = {
  event_id: string; kind: string; actor: "user" | "system"; detail_key: string; params: Record<string, string>;
  note?: string | null; at: string; complaint_version?: number | null;
};
export type CaseDetail = CaseRecord & { timeline: CaseEvent[] };
export type FollowUp = { note: string; follow_up_date?: string; documents_requested: boolean };
export type OfficeKind = typeof officeKinds[number];
export const officeKinds = ["labour", "legal_aid", "workers_welfare", "harassment", "mines", "social_security", "pension"] as const;
export type Office = {
  id: string; kind: OfficeKind; name: string; address: string; district: string; phone?: string | null;
  phone_source_url?: string | null; source_url: string; retrieved_on: string; verification_status: string;
  directions_url: string; directions_label: string; distance_label?: string | null; travel_time_seconds?: number | null;
};
export type HelpNearby = {
  status: "found" | "no_verified_offices" | "needs_district" | "routes_unavailable";
  message: string; offices: Office[]; maps_attribution?: "Google Maps" | null;
  emergency: { label: string; number: string; source_url: string; verification_status: string; jurisdiction: string }[];
};

const evidencePath = (id: string) => "/evidence/" + encodeURIComponent(id);
const extractionPath = (id: string) => "/evidence/extractions/" + encodeURIComponent(id);
const complaintPath = (id: string) => "/complaints/" + encodeURIComponent(id);
const casePath = (id: string) => "/cases/" + encodeURIComponent(id);

export const evidenceTypes = [
  "image/jpeg", "image/png", "image/webp", "application/pdf", "text/plain",
  "audio/mpeg", "audio/mp4", "audio/x-m4a", "audio/ogg", "audio/wav", "audio/x-wav",
] as const;
export const evidenceMaxBytes = 20 * 1024 * 1024;
export const listEvidence = (signal: AbortSignal, cursor?: string) =>
  get<{ items: Evidence[]; next_cursor: string | null }>("/evidence", { signal, query: { cursor } });
export const getEvidence = (id: string, signal: AbortSignal) => get<EvidenceDetail>(evidencePath(id), { signal });
// The central client supplies the URL, refreshed auth headers, cancellation and envelope handling.
function uploadTransport(onProgress: (loaded: number, total: number) => void): typeof fetch {
  return (input, init) => {
    if (typeof XMLHttpRequest === "undefined") return fetch(input, init);
    return new Promise<Response>((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      const signal = init?.signal;
      const abort = () => xhr.abort();
      const rejectAbort = () => {
        const error = new Error("Upload cancelled");
        error.name = "AbortError";
        reject(error);
      };
      if (signal?.aborted) { rejectAbort(); return; }
      xhr.open(init?.method ?? "POST", String(input));
      new Headers(init?.headers).forEach((value, key) => xhr.setRequestHeader(key, value));
      xhr.upload.onprogress = event => {
        if (event.lengthComputable) onProgress(event.loaded, event.total);
      };
      xhr.onabort = rejectAbort;
      xhr.onerror = () => reject(new Error("Upload network error"));
      xhr.onloadend = () => signal?.removeEventListener("abort", abort);
      xhr.onload = () => {
        if (xhr.status === 0) { reject(new Error("Upload network error")); return; }
        const headers = new Headers();
        for (const line of xhr.getAllResponseHeaders().trim().split(/\r?\n/)) {
          const separator = line.indexOf(":");
          if (separator > 0) headers.append(line.slice(0, separator), line.slice(separator + 1).trim());
        }
        resolve(new Response(xhr.responseText || null, { status: xhr.status, headers }));
      };
      signal?.addEventListener("abort", abort, { once: true });
      try {
        xhr.send(init?.body instanceof FormData ? init.body : undefined);
      } catch (error) {
        signal?.removeEventListener("abort", abort);
        reject(error);
      }
    });
  };
}
export function uploadEvidence(asset: UploadAsset, category: EvidenceCategory, title: string, key: string,
  signal: AbortSignal, onUploadProgress: (loaded: number, total: number) => void) {
  const form = new FormData();
  if ("uri" in asset.value) form.append("file", asset.value as unknown as Blob);
  else form.append("file", asset.value, asset.name);
  form.append("category", category);
  if (title) form.append("title", title);
  const options = { form, idempotencyKey: key, signal, transport: uploadTransport(onUploadProgress) };
  return api<Evidence>("POST", "/evidence/upload", options);
}
export async function downloadEvidence(id: string, signal: AbortSignal): Promise<Response | { url: string; expiresAt: number }> {
  const path = evidencePath(id) + "/download";
  const { url, expires_in } = await get<{ url: string; expires_in: number }>(evidencePath(id) + "/url", { signal });
  // The app download route can receive our bearer token. Signed storage links open directly.
  if (url.startsWith("/api/v1" + path + "?")) {
    const token = new URLSearchParams(url.slice(url.indexOf("?") + 1)).get("token");
    if (token) return get<Response>(path, { raw: true, signal, query: { token } });
  } else {
    try {
      const target = new URL(url);
      if (target.protocol === "https:" && target.hostname === "storage.googleapis.com" && !target.username && !target.password)
        return { url: target.href, expiresAt: Date.now() + Math.max(0, expires_in - 5) * 1000 };
    } catch { /* malformed URL */ }
  }
  throw new ApiError(0, "INVALID_DOWNLOAD", "");
}
export const analyseEvidence = (id: string, key: string, signal: AbortSignal) =>
  post<Extraction>("/evidence/analyse", { evidence_id: id }, { signal, idempotencyKey: key });
export const getExtraction = (id: string, signal: AbortSignal) => get<Extraction>(extractionPath(id), { signal });
export const reviewExtraction = (id: string, fields: FieldReview[], signal: AbortSignal) =>
  post<Extraction>(extractionPath(id) + "/review", { fields }, { signal });
export const grantWageConsent = (signal: AbortSignal) =>
  patch("/profile/consents", { consents: { store_wage_records: true } }, { signal });
export const listJobs = (signal: AbortSignal) =>
  get<{ employment_id: string; employer_name?: string | null; occupation?: string | null; is_primary: boolean }[]>("/employment", { signal });
export const investigate = (body: InvestigationRequest, key: string, signal: AbortSignal) =>
  post<Investigation>("/complaints/investigate", body, { signal, idempotencyKey: key });
export const listComplaints = (signal: AbortSignal) => get<Complaint[]>("/complaints", { signal });
export const getComplaint = (id: string, signal: AbortSignal) => get<Complaint>(complaintPath(id), { signal });
export const generateComplaint = (body: GenerateComplaint, key: string, signal: AbortSignal) =>
  post<Complaint>("/complaints/generate", body, { signal, idempotencyKey: key });
export const editComplaint = (id: string, base_lock: number, changes: ComplaintEdit, signal: AbortSignal) =>
  patch<Complaint>(complaintPath(id), { base_lock, patch: changes }, { signal });
export const approveComplaint = (id: string, body: ComplaintBinding, signal: AbortSignal) =>
  post<Complaint>(complaintPath(id) + "/approve", body, { signal, idempotencyKey: newIdempotencyKey() });
export const handoffComplaint = (id: string, body: Handoff, signal: AbortSignal) =>
  post<Complaint>(complaintPath(id) + "/handoff", body, { signal, idempotencyKey: newIdempotencyKey() });
export const recordReference = (id: string, body: ComplaintReference, signal: AbortSignal) =>
  post<Complaint>(complaintPath(id) + "/reference", body, { signal, idempotencyKey: newIdempotencyKey() });
export const complaintPdf = (id: string, version: number, signal: AbortSignal) =>
  get<Response>(complaintPath(id) + "/pdf", { raw: true, query: { version }, signal });
export const complaintExplanation = (id: string, version: number, language: Language, signal: AbortSignal) =>
  get<{ language: Language; direction: string; text: string }>(complaintPath(id) + "/explanation",
    { query: { version, language, script: "native" }, signal });
export const listPortals = (issue: PortalIssue, jurisdiction: Jurisdiction | undefined, language: Language, signal: AbortSignal) =>
  get<PortalList>("/complaints/portals", { query: { issue, jurisdiction, language, script: "native" }, signal });

export const listCases = (status: CaseFilter, signal: AbortSignal) =>
  get<CaseRecord[]>("/cases", { query: { status, limit: 200 }, signal });
export const getCase = (id: string, signal: AbortSignal) => get<CaseDetail>(casePath(id), { signal });
export const attachEvidence = (id: string, evidence_id: string, signal: AbortSignal) =>
  post<CaseRecord>(casePath(id) + "/evidence", { evidence_id }, { signal, idempotencyKey: newIdempotencyKey() });
export const addFollowUp = (id: string, body: FollowUp, key: string, signal: AbortSignal) =>
  post<CaseRecord>(casePath(id) + "/follow-up", body, { signal, idempotencyKey: key });
export const updateInternal = (id: string, body: { status: InternalStatus; resolution?: string }, signal: AbortSignal) =>
  post<CaseRecord>(casePath(id) + "/status", body, { signal, idempotencyKey: newIdempotencyKey() });
export const updateExternal = (id: string, body: { status: ExternalStatus; note: string }, signal: AbortSignal) =>
  post<CaseRecord>(casePath(id) + "/external", body, { signal, idempotencyKey: newIdempotencyKey() });
export const deleteCase = (id: string, signal: AbortSignal) => del<null>(casePath(id), undefined, { signal });
export const caseReport = (id: string, language: PdfLanguage, signal: AbortSignal) =>
  get<Response>(casePath(id) + "/report", { raw: true, query: { language }, signal });
export function getNearby(district: string, kind: OfficeKind | "", language: Language, signal: AbortSignal, point?: string) {
  const headers: Record<string, string> = {};
  if (district) headers["X-HaqMera-District"] = encodeURIComponent(district);
  if (point) {
    headers["X-HaqMera-Location"] = point;
    headers["X-HaqMera-Location-Consent"] = "yes";
  }
  return get<HelpNearby>("/places/help-nearby", { query: { kind, language, script: "native" }, headers, signal });
}
export const createSpeechSession = (language: Language, key: string, signal: AbortSignal) =>
  post<{ session_id: string }>("/voice/session", { language }, { signal, idempotencyKey: key });
export function transcribeSpeech(session: string, audio: File, language: Language, utterance: string, signal: AbortSignal) {
  const form = new FormData();
  form.append("session_id", session);
  form.append("utterance_id", utterance);
  form.append("language_hint", language);
  form.append("audio", audio);
  return api<{ status: "ok" | "no_speech" | "error"; text: string }>("POST", "/voice/transcribe", { signal, form });
}
