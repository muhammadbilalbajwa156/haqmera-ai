export type Screen =
  | "welcome"
  | "onboarding"
  | "home"
  | "assistant"
  | "diary"
  | "rights"
  | "cases"
  | "maps"
  | "settings"
  | "login"
  | "complaints"
  | "notifications"
  | "observatory";
export type Profile = {
  fullName: string;
  occupation: string;
  location: string;
  dailyWage: string;
  workingHours: string;
  paymentSchedule: string;
};
export type WageEntry = {
  id: string;
  date: string;
  hours: string;
  agreed: number;
  paid: number;
  present: boolean;
}; // amounts are integer paisa
export type Attachment = {
  id: string;
  name: string;
  uri: string;
  mimeType: string;
  caseId?: string;
  recordId?: string;
};
export type CaseFile = {
  createdDate: string;
  id: string;
  reference: string;
  title: string;
  details: string;
  status: "resolved" | "review" | "action" | "draft";
  officialReference: string;
  followUp: string;
};
export type Preferences = {
  quiet: boolean;
  greetings: boolean;
  voice: string;
  reader: boolean;
  contrast: boolean;
};
export const emptyProfile: Profile = {
  fullName: "",
  occupation: "",
  location: "",
  dailyWage: "",
  workingHours: "",
  paymentSchedule: "",
};
export const initialPreferences: Preferences = {
  quiet: false,
  greetings: false,
  voice: "",
  reader: false,
  contrast: false,
};
export function monthTotals(
  entries: WageEntry[],
  month: string,
  _includeExamples = false,
) {
  return entries
    .filter((entry) => entry.date.startsWith(month))
    .reduce(
      (sum, entry) => ({
        agreed: sum.agreed + entry.agreed,
        paid: sum.paid + entry.paid,
      }),
      { agreed: 0, paid: 0 },
    );
}
export function money(paisa: number) {
  return (paisa / 100).toLocaleString("en-PK", { maximumFractionDigits: 2 });
}
export function amount(value: string): number | null {
  value = normalizeDigits(value.trim());
  if (!/^\d+(\.\d{1,2})?$/.test(value) || Number(value) > 100000000)
    return null;
  const [whole, decimal = ""] = value.split(".");
  return Number(whole) * 100 + Number(decimal.padEnd(2, "0"));
}
export function validDate(value: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const d = new Date(value + "T12:00:00Z");
  return Number.isFinite(d.getTime()) && d.toISOString().slice(0, 10) === value;
}
export function csvCell(value: string) {
  const safe = /^[=+@\-\t\r]/.test(value) ? "'" + value : value;
  return '"' + safe.replace(/"/g, '""') + '"';
}
export function csv(rows: (string | number)[][]) {
  return (
    "\uFEFF" +
    rows.map((r) => r.map((v) => csvCell(String(v))).join(",")).join("\r\n")
  );
}

export function localToday() {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Karachi",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date());
  return ["year", "month", "day"]
    .map((kind) => parts.find((part) => part.type === kind)?.value)
    .join("-");
}
export function normalizeDigits(value: string) {
  return value.replace(/[۰-۹٠-٩]/g, (c) =>
    String(c.charCodeAt(0) - (c >= "۰" ? 0x6f0 : 0x660)),
  );
}
