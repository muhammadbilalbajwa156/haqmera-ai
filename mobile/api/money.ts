import { ApiError, api, del, get, patch, post } from "./client";

export type Language = "en" | "ur" | "pa";
export type Period = { start: string; end: string; employment_id?: string };
export type IdPage<T> = { items: T[]; next_cursor: string | null };
export type OffsetPage<T> = { items: T[]; next_offset: number | null };
export type Province = "punjab" | "sindh" | "khyber_pakhtunkhwa" | "balochistan" | "islamabad" | "gilgit_baltistan" | "azad_kashmir";
export type Jurisdiction = Province | "federal";
export type PayArrangement = "daily" | "hourly" | "weekly" | "monthly" | "piece_rate";
export type EmploymentFields = {
  occupation?: string | null; district?: string | null; employer_name?: string | null;
  province?: Province | null; start_date?: string | null;
  wage_amount_pkr?: string | null; wage_period?: "daily" | "weekly" | "monthly" | null;
  payment_schedule?: "daily" | "weekly" | "fortnightly" | "monthly" | null;
  hours_per_day?: string | null;
  employment_type?: "daily_wage" | "weekly_wage" | "monthly_salary" | "contract" | "piece_rate" | "domestic_work" | null;
};
export type Job = EmploymentFields & {
  employment_id: string; is_primary: boolean; status: "active" | "ended"; version: number;
};
export type TermsDraft = {
  effective_from: string; arrangement: PayArrangement; rate_pkr: string;
  standard_hours_per_day?: string; overtime_multiplier?: string;
  working_days_per_month?: number; working_days_per_week?: number;
};
export type Terms = TermsDraft & { terms_id: string; effective_to: string | null };
export type Consent = "store_wage_records" | "store_profile_details" | "store_employment_details" | "store_conversation_history";
export type Profile = { display_name: string | null; version: number; consents: Partial<Record<Consent, boolean>> };
export type Preferences = {
  language: Language; script: "native" | "roman"; assistant_voice: "female" | "male";
  accessibility_mode: "standard" | "low_literacy" | "screen_reader";
  text_size: "normal" | "large" | "extra_large"; voice_first: boolean; quiet_mode: boolean;
  auto_greeting: boolean; greeting_frequency: "every_open" | "once_per_day" | "off"; listening_timeout_seconds: number;
};
export type PreferencesView = { preferences: Preferences; localisation: { language: Language; direction: "ltr" | "rtl"; font_hint: string } };
export type VoiceOptions = { spoken_greeting_opt_in: boolean; autoplay: boolean; speaking_rate: number };
export type VoicePreferences = VoiceOptions & { preferences: Preferences; active_voice: { name: string } };
export type RecordKind = "work_day" | "payment" | "advance" | "deduction" | "overtime" | "holiday" | "absence" | "note";
export type DiaryInput = {
  kind: RecordKind; employment_id?: string; work_date?: string | null;
  hours_worked?: string | null; overtime_hours?: string | null;
  payment_date?: string | null; amount_pkr?: string | null;
  payment_method?: "cash" | "bank" | "jazzcash" | "easypaisa" | "other" | null;
  payment_type?: "wage" | "salary" | "partial" | "bonus" | null;
  covers_from?: string | null; covers_to?: string | null;
  cash_received_pkr?: string | null; deduction_reason?: string | null;
  deduction_authorized?: boolean | null; separate_receipt?: true | null;
  note?: string | null; evidence_ids?: string[];
};
export type DiaryRecord = DiaryInput & { record_id: string; employment_id: string; version: number; status: "active" | "deleted" };
export type DiaryEdit = Omit<Partial<DiaryInput>, "kind" | "employment_id" | "covers_from" | "covers_to">;
export type LedgerPoint = {
  expected_pkr: string | null; received_pkr: string; outstanding_pkr: string | null;
  days_worked: number; hours_worked: string; overtime_hours: string;
};
export type Ledger = LedgerPoint & {
  advances_pkr: string; deductions_pkr: string; authorized_deductions_applied_pkr?: string;
  status: "complete" | "incomplete";
  days: { work_date: string; worked: boolean | null; hours: string | null; overtime_hours: string | null; expected_pkr: string | null; received_pkr: string }[];
  missing_inputs: string[];
};
export type Analysis = { has_records: boolean; totals: Ledger; series: (LedgerPoint & { period_start: string })[]; missing_inputs: string[] };
export type WageSummary = { total_received_pkr: string; entry_count: number };
export type Alert = {
  alert_id: string; title: string; message: string; amount_pkr: string | null;
  status: "active" | "read" | "dismissed" | "resolved"; record_ids: string[];
  classification: "contractual_shortfall" | "record_gap" | "information";
};
export type Findings = { ledger: Ledger; findings: Alert[] };
export type ReportKind = "daily_statement" | "weekly_wages" | "monthly_earnings" | "attendance" | "outstanding" | "discrepancies";
export type ReportFormat = "pdf" | "csv";
export type Report = Period & { report_id: string; kind: ReportKind; format: ReportFormat };
export type Receipt = { evidence_id: string; title: string | null; content_type: string; created_at: string };
export type ExtractedPayment = {
  amount_pkr: string | null; payment_date: string | null; period_from: string | null; period_to: string | null;
  payer_name: string | null; description: string | null; confidence: "high" | "medium" | "low"; warnings: string[];
};
type VerificationStatus = "verified" | "unverified" | "superseded" | "withdrawn";
export type Citation = {
  source_id: string; title: string; jurisdiction: Jurisdiction; verification_status: VerificationStatus;
  official_url?: string | null; section_ref?: string | null; effective_date?: string | null; last_verified?: string | null;
};
export type LegalSource = Citation & { issuing_authority: string; verification_note?: string | null };
export type MinimumWage = {
  monthly_pkr: string | null; daily_pkr: string | null; hourly_pkr: string | null;
  applies_to: string; effective_from: string; effective_to: string | null; citation: Citation;
};
export type ClaimKind = "verified_provision" | "user_term" | "potential_concern" | "missing_information" | "general_guidance";
export type RightsAnswer = { claims: { kind: ClaimKind; text: string; citations: Citation[] }[]; disclaimer: string; jurisdiction: Jurisdiction | null };
export type RightsResponse = {
  status: string; message: string;
  results: { status: string; error_code: string | null; data: { answer?: RightsAnswer; emergency_numbers?: { police?: string; rescue?: string } }; next_action?: string | null }[];
};
export type Authority = {
  authority_id: string; name: string; name_ur: string | null; jurisdiction: Jurisdiction; verification_status: VerificationStatus;
  portal_url: string | null; phone: string | null; source_url: string | null; last_verified: string | null; emergency: boolean;
};
export type ProtectionIssue = "unpaid_wages" | "unfair_deductions" | "unsafe_conditions" | "harassment" | "threats" | "forced_labour" | "other";
export type LocalizedLabels = Record<string, string>;
export type Protection = {
  urgent: boolean; referrals: Authority[]; questions: string[]; options: string[]; documentation_tips: string[];
  question_text: LocalizedLabels; option_text: LocalizedLabels; documentation_tip_text: LocalizedLabels;
};
export type Assessment = {
  assessment_id: string; missing: string[]; next_actions: string[];
  concerns: { concern_id: string; message_key: string; basis: "contractual" | "legal_requirement" | "record_gap"; amount_pkr: string | null; citations: Citation[] }[];
  citations: Citation[]; concern_text: LocalizedLabels; missing_text: LocalizedLabels; next_action_text: LocalizedLabels;
};
export type ContractFields = {
  worker_name?: string | null; employer_name?: string | null; job_title?: string | null; occupation?: string | null; employer_address?: string | null;
  work_location?: string | null; pay_arrangement?: PayArrangement | null; rate_pkr?: string | null;
  payment_schedule?: string | null; start_date?: string | null; hours_per_day?: string | null;
  days_per_week?: number | null; duties?: string[] | null; leave_terms?: string | null; additional_terms?: string[] | null;
};
export type Contract = {
  contract_id: string; current_version: number; employment_id: string | null; status: "draft" | "archived";
  versions: { version: number; fields: ContractFields; language: "ur" | "en" }[];
};
export type Tour = { current_index: number; steps: { index: number; title: string; text: string }[]; state: "not_started" | "playing" | "paused" | "completed" | "skipped" };
export type TourAction = "replay" | "previous" | "next" | "skip" | "complete";

const id = encodeURIComponent;
const versionHeader = (version: number) => ({ "If-Match": `"${version}"` });

export const listJobs = (signal?: AbortSignal) => get<Job[]>("/employment", { signal });
export const createJob = (body: EmploymentFields, idempotencyKey: string, signal?: AbortSignal) =>
  post<Job>("/employment", body, { idempotencyKey, signal });
export const editJob = (job: Job, body: EmploymentFields, signal?: AbortSignal) =>
  patch<Job>(`/employment/${id(job.employment_id)}`, body, { headers: versionHeader(job.version), signal });
export const listTerms = (job: string, signal?: AbortSignal) => get<Terms[]>(`/employment/${id(job)}/terms`, { signal });
export const addTerms = (job: string, body: TermsDraft, idempotencyKey: string, signal?: AbortSignal) =>
  post<Terms>(`/employment/${id(job)}/terms`, { ...body, employment_id: job }, { idempotencyKey, signal });

async function recordsAt(path: "/diary/records" | "/attendance", period: Period, cursor?: string, signal?: AbortSignal): Promise<IdPage<DiaryRecord>> {
  const response = await get<Response>(path, { query: { ...period, limit: 20, cursor }, raw: true, signal });
  const envelope: { ok: boolean; data?: DiaryRecord[] } = await response.json();
  if (!envelope.ok || !Array.isArray(envelope.data)) {
    throw new ApiError(502, "INVALID_RESPONSE", "Missing diary record list.", true);
  }
  return { items: envelope.data, next_cursor: response.headers.get("X-Next-Cursor") };
}
export const listDiary = (period: Period, cursor?: string, signal?: AbortSignal) => recordsAt("/diary/records", period, cursor, signal);
export const listAttendance = (period: Period, cursor?: string, signal?: AbortSignal) => recordsAt("/attendance", period, cursor, signal);
export const diaryRecord = (record: string, signal?: AbortSignal) => get<DiaryRecord>(`/diary/records/${id(record)}`, { signal });
export const createDiary = (body: DiaryInput, idempotencyKey: string, signal?: AbortSignal) =>
  post<DiaryRecord>("/diary/records", body, { idempotencyKey, signal });
export const editDiary = (record: DiaryRecord, body: DiaryEdit, signal?: AbortSignal) =>
  patch<DiaryRecord>(`/diary/records/${id(record.record_id)}`, { ...body, base_version: record.version }, { signal });
export const deleteDiary = (record: DiaryRecord, signal?: AbortSignal) =>
  del<DiaryRecord>(`/diary/records/${id(record.record_id)}`, { base_version: record.version }, { signal });
export const analysis = (period: Period, signal?: AbortSignal) =>
  get<Analysis>("/wages/analysis", { query: { ...period, granularity: "week" }, signal });
export const discrepancies = (period: Period, signal?: AbortSignal) =>
  get<Findings>("/wages/discrepancies", { query: period, signal });
export const wageSummary = ({ start, end }: Period, signal?: AbortSignal) =>
  get<WageSummary>("/wages/summary", { query: { start, end }, signal });
export const alerts = (signal?: AbortSignal) => get<Alert[]>("/alerts?status=active&status=read&limit=50", { signal });
export const alert = (alertId: string, signal?: AbortSignal) => get<Alert>(`/alerts/${id(alertId)}`, { signal });
export const resolveAlert = (alertId: string, action: "read" | "dismiss", signal?: AbortSignal) =>
  post<Alert>(`/alerts/${id(alertId)}/${action}`, undefined, { signal });
export const reports = (cursor?: string, signal?: AbortSignal) =>
  get<IdPage<Report>>("/reports", { query: { cursor }, signal });
export const generateReport = (body: Period & { kind: ReportKind; language: Language; include_worker_name: boolean }, format: ReportFormat, idempotencyKey: string, signal?: AbortSignal) =>
  post<Report>(body.kind === "attendance" ? "/reports/attendance" : "/reports/wages",
    { ...body, script: "native" }, { query: { format }, idempotencyKey, signal });
export const downloadReport = (report: string, signal?: AbortSignal) =>
  get<Response>(`/reports/${id(report)}/download`, { raw: true, signal });
export const uploadReceipt = (form: FormData, idempotencyKey: string, signal?: AbortSignal) =>
  api<Receipt>("POST", "/evidence", { form, idempotencyKey, signal });
export const receipts = (cursor?: string, signal?: AbortSignal) =>
  get<IdPage<Receipt>>("/evidence", { query: { cursor, category: "salary_receipt", limit: 20 }, signal });
export const extractReceipt = (receipt: string, signal?: AbortSignal) =>
  post<{ payment: ExtractedPayment }>(`/evidence/${id(receipt)}/extract`, undefined, { signal });
export const receiptLink = (receipt: string, signal?: AbortSignal) =>
  get<{ url: string }>(`/evidence/${id(receipt)}/url`, { signal });
export const downloadReceipt = (receipt: string, token: string, signal?: AbortSignal) =>
  get<Response>(`/evidence/${id(receipt)}/download`, { query: { token }, raw: true, signal });

export const startSession = (key: string, signal?: AbortSignal) =>
  post<{ session_id: string }>("/sessions", {}, { idempotencyKey: key, signal });
export const askRights = (session_id: string, text: string, client_language: Language, source: "text" | "voice_transcript", signal?: AbortSignal) =>
  post<RightsResponse>("/rights/ask", { session_id, text, source, client_language, client_script: "native" }, { signal });
export const legalSources = (jurisdiction: Jurisdiction | undefined, include_unverified: boolean, offset: number, signal?: AbortSignal) =>
  get<OffsetPage<LegalSource>>("/rights/sources", { query: { jurisdiction, include_unverified, offset, limit: 20 }, signal });
export const minimumWage = (jurisdiction: Jurisdiction, on_date: string, signal?: AbortSignal) =>
  get<MinimumWage | null>("/rights/minimum-wage", { query: { jurisdiction, on_date }, signal });
export const previewAssessment = (period: Period, language: Language, signal?: AbortSignal) =>
  get<Assessment>("/rights/check", { query: { ...period, language, script: "native" }, signal });
export const saveAssessment = (period: Period, language: Language, idempotencyKey: string, signal?: AbortSignal) =>
  post<Assessment>("/rights/check", { ...period, language, script: "native" }, { idempotencyKey, signal });
export const protectionResources = (jurisdiction: Jurisdiction | undefined, offset: number, signal?: AbortSignal) =>
  get<OffsetPage<Authority>>("/protection/resources", { query: { jurisdiction, offset, limit: 20 }, signal });
export const assessProtection = (issue: ProtectionIssue, flags: { immediate_danger: boolean; documents_withheld: boolean; movement_restricted: boolean; debt_to_employer: boolean; debt_used_to_compel_work: boolean }, jurisdiction: Jurisdiction | undefined, language: Language, signal?: AbortSignal) =>
  post<Protection>("/protection/assess", { issues: [issue], ...flags, jurisdiction, language, script: "native" }, { signal });
export const contracts = (signal?: AbortSignal) => get<Contract[]>("/contracts", { signal });
export const contract = (contractId: string, signal?: AbortSignal) => get<Contract>(`/contracts/${id(contractId)}`, { signal });
export const generateContract = (fields: ContractFields, language: "ur" | "en", employment_id: string | undefined, idempotencyKey: string, signal?: AbortSignal) =>
  post<Contract>("/contracts/generate", { fields, language, employment_id }, { idempotencyKey, signal });
export const editContract = (current: Contract, fields: ContractFields, language: "ur" | "en", signal?: AbortSignal) =>
  patch<Contract>(`/contracts/${id(current.contract_id)}`, { fields, language, base_version: current.current_version }, { signal });
export const contractPdf = (contractId: string, version: number, signal?: AbortSignal) =>
  get<Response>(`/contracts/${id(contractId)}/pdf`, { query: { version }, raw: true, signal });
export const explainContract = (contractId: string, version: number, language: Language, signal?: AbortSignal) =>
  get<{ text: string }>(`/contracts/${id(contractId)}/explanation`, { query: { version, language, script: "native" }, signal });

export const profile = (signal?: AbortSignal) => get<Profile>("/profile", { signal });
export const saveProfile = (display_name: string | null, version: number | undefined, signal?: AbortSignal) =>
  patch<Profile>("/profile", { display_name }, { headers: version === undefined ? undefined : versionHeader(version), signal });
export const saveConsents = (consents: Partial<Record<Consent, boolean>>, signal?: AbortSignal) =>
  patch<Profile>("/profile/consents", { consents }, { signal });
export const preferences = (signal?: AbortSignal) => get<PreferencesView>("/preferences", { signal });
export const savePreferences = (body: Partial<Preferences>, signal?: AbortSignal) =>
  patch<PreferencesView>("/preferences", body, { signal });
export const voicePreferences = (signal?: AbortSignal) => get<VoicePreferences>("/voice/preferences", { signal });
export const saveVoicePreferences = (body: Partial<VoiceOptions & Preferences>, signal?: AbortSignal) =>
  patch<VoicePreferences>("/voice/preferences", body, { signal });
export const tour = (signal?: AbortSignal) => get<Tour>("/assistant/tour", { signal });
export const tourProgress = (action: TourAction, index: number | undefined, signal?: AbortSignal) =>
  post<Tour>("/assistant/tour/progress", { action, index }, { signal });
export const exportJson = (signal?: AbortSignal) => get<Record<string, unknown>>("/account/export", { signal });
export const exportZip = (signal?: AbortSignal) => get<Response>("/account/export", { raw: true, query: { format: "zip" }, signal });
export const accountPhrase = "DELETE MY ACCOUNT";
export const deleteAccount = (confirmation: string, signal?: AbortSignal) =>
  del<{ auth_account_deleted: boolean; deleted_collections: string[] }>("/account", { confirmation }, { signal });
export const logoutAll = (signal?: AbortSignal) => post<{ revoked: boolean }>("/account/logout-all", undefined, { signal });

export const contractToEvidence = (contractId: string, version: number, idempotencyKey: string, signal?: AbortSignal) =>
  post<{ evidence_id: string }>(`/contracts/${id(contractId)}/to-evidence`, undefined, { query: { version }, idempotencyKey, signal });

export async function optionalProfile(signal?: AbortSignal) {
  try {
    return await profile(signal);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

type MoneyChange = "diary" | "profile" | "employment" | "preferences" | "alerts";
const listeners = new Set<(change: MoneyChange) => void>();
export function subscribeMoneyRefresh(listener: (change: MoneyChange) => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}
export function refreshMoney(change: MoneyChange) {
  for (const listener of listeners) listener(change);
}
