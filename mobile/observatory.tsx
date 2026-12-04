import React from "react";
import { StyleSheet, View } from "react-native";
import { ApiError } from "./api/client";
import { getAggregates, getTraces } from "./api/shell";
import { isolateNumber, translate, useLocale, type Locale } from "./locale";
import { HeroFrame, ShellCard, ShellError, ShellTitle } from "./screens";
import { Label } from "./ui";
import { useRemote } from "./workspace";

export type ObservatoryProps = {
  height: number;
  onBack: () => void;
  allowed?: boolean;
};

export function hasObservatoryClaim(token: string): boolean {
  // Firebase custom claims decide whether to show the link. The server authorizes every read.
  try {
    const claims = token.split(".")[1];
    if (!claims || typeof atob !== "function") return false;
    const decoded = JSON.parse(
      atob(claims.replace(/-/g, "+").replace(/_/g, "/")),
    );
    return decoded.developer === true || decoded.judge === true;
  } catch {
    return false;
  }
}

// Native review is pending for the Urdu and Shahmukhi metric labels.
const metricNames: Record<string, readonly [en: string, ur: string, pa: string]> = {
  ProfileAgent: ["Profile assistant", "پروفائل کا معاون", "پروفائل دا مددگار"],
  WageAgent: ["Wage assistant", "اجرت کا معاون", "مزدوری دا مددگار"],
  RightsAgent: ["Rights assistant", "حقوق کا معاون", "حقاں دا مددگار"],
  EvidenceAgent: ["Evidence assistant", "ثبوت کا معاون", "ثبوت دا مددگار"],
  ComplaintAgent: ["Complaint assistant", "شکایت کا معاون", "شکایت دا مددگار"],
  NavigationAgent: ["Navigation assistant", "رہنمائی کا معاون", "راہ دسن والا مددگار"],
  SafetyAgent: ["Safety assistant", "حفاظت کا معاون", "راکھی دا مددگار"],
  PersonalAssistantAgent: ["Personal assistant", "ذاتی معاون", "ذاتی مددگار"],
  HaqMeraCore: ["HaqMera core", "حق میرا کا مرکزی معاون", "حق میرا دا مُکھ مددگار"],
  LANGUAGE_SELECTION: ["Language selection", "زبان کا انتخاب", "بولی دی چُون"],
  ONBOARDING: ["Profile setup", "پروفائل کا اندراج", "پروفائل دا اندراج"],
  PROFILE_UPDATE: ["Profile update", "پروفائل میں تبدیلی", "پروفائل وچ تبدیلی"],
  APP_TOUR: ["App tour", "ایپ کا تعارف", "ایپ دا تعارف"],
  DAILY_WAGE_RECORD: ["Daily wage record", "روزانہ اجرت کا ریکارڈ", "دیہاڑی دا ریکارڈ"],
  ATTENDANCE_RECORD: ["Attendance record", "حاضری کا ریکارڈ", "حاضری دا ریکارڈ"],
  WAGE_HISTORY: ["Wage history", "اجرت کا پچھلا ریکارڈ", "مزدوری دا پچھلا ریکارڈ"],
  WAGE_ANALYSIS: ["Wage analysis", "اجرت کا تجزیہ", "مزدوری دی پڑتال"],
  OVERTIME_ANALYSIS: ["Overtime analysis", "اوور ٹائم کا تجزیہ", "اوور ٹائم دی پڑتال"],
  EMPLOYMENT_CONTRACT: ["Employment contract", "ملازمت کا معاہدہ", "نوکری دا معاہدہ"],
  LABOUR_RIGHTS: ["Labour rights", "مزدوروں کے حقوق", "مزدوراں دے حق"],
  EVIDENCE_UPLOAD: ["Evidence upload", "ثبوت کی منتقلی", "ثبوت دا اپ لوڈ"],
  EVIDENCE_ANALYSIS: ["Evidence review", "ثبوت کا جائزہ", "ثبوت دی پڑتال"],
  COMPLAINT_PREPARATION: ["Complaint preparation", "شکایت کی تیاری", "شکایت دی تیاری"],
  COMPLAINT_TRACKING: ["Complaint tracking", "شکایت کی پیش رفت", "شکایت دی پیش رفت"],
  SUPPORT_CENTRE_SEARCH: ["Help centre search", "مدد کے مرکز کی تلاش", "مدد دا مرکز لبھنا"],
  NAVIGATION: ["Navigation", "رہنمائی", "راہ دسنا"],
  WORKER_SAFETY: ["Worker safety", "مزدوروں کی حفاظت", "مزدوراں دی راکھی"],
  GENERAL_HELP: ["General help", "عام مدد", "عام مدد"],
  CLARIFICATION_REQUIRED: ["Clarification required", "مزید وضاحت درکار", "ہور وضاحت چاہیدی اے"],
  UNSUPPORTED_REQUEST: ["Unsupported request", "درخواست دستیاب نہیں", "درخواست دی سہولت نئیں"],
  TIMEOUT: ["Timed out", "وقت کی حد ختم", "ویلا مک گیا"],
  EXECUTION_FAILED: ["Execution failed", "کارروائی ناکام", "کارروائی پوری نئیں ہوئی"],
  prepare_profile: ["Prepare profile", "پروفائل تیار کرنا", "پروفائل تیار کرنا"],
  prepare_wage: ["Prepare wage record", "اجرت کا ریکارڈ تیار کرنا", "مزدوری دا ریکارڈ تیار کرنا"],
  compare_wage: ["Compare wages", "اجرت کا موازنہ", "مزدوری دا موازنہ"],
  get_wage_history: ["Load wage history", "پچھلی اجرت کا ریکارڈ", "پچھلی مزدوری دا ریکارڈ"],
  wage_summary: ["Wage summary", "اجرت کا خلاصہ", "مزدوری دا خلاصہ"],
  ok: ["Successful", "کامیاب", "کامیاب"],
  success: ["Successful", "کامیاب", "کامیاب"],
  failed: ["Failed", "ناکام", "ناکام"],
  input: ["Input", "ان پٹ", "ان پٹ"],
  output: ["Output", "آؤٹ پٹ", "آؤٹ پٹ"],
};

function metricName(value: string, locale: Locale) {
  return (Object.hasOwn(metricNames, value) ? metricNames[value]?.[locale === "en" ? 0 : locale === "ur" ? 1 : 2] : undefined)
    ?? translate(value, locale);
}

function Metric({
  label,
  value,
  numeric = false,
}: {
  label: string;
  value: string | number | null;
  numeric?: boolean;
}) {
  const { locale } = useLocale();
  return (
    <View style={styles.metric}>
      <Label style={styles.metricLabel}>{label}</Label>
      <Label translateContent={value === null} style={styles.metricValue}>
        {numeric && value !== null && locale !== "en" ? isolateNumber(String(value)) : value ?? "Unavailable"}
      </Label>
    </View>
  );
}

function counts(values: Record<string, number | string>, locale: Locale) {
  const pairs = Object.entries(values);
  return pairs.length
    ? pairs.map(([key, value]) =>
        `${metricName(key, locale)} · ${typeof value === "string" ? metricName(value, locale) : value}`,
      ).join("\n")
    : null;
}

function rate(count: number | undefined, total: number) {
  return total > 0 ? `${(((count ?? 0) / total) * 100).toFixed(1)}%` : null;
}

export function ObservatoryPage({ height, onBack, allowed = false }: ObservatoryProps) {
  const { locale } = useLocale();
  const summary = useRemote(getAggregates, allowed);
  const traces = useRemote(getTraces, allowed);
  const denied =
    !allowed ||
    [summary.error, traces.error].some(
      (error) => error instanceof ApiError && error.status === 403,
    );

  return (
    <HeroFrame
      title="Agent Observatory"
      subtitle="Metrics cover recent executions on the serving instance."
      icon="chart-box-outline"
      minHeight={height}
      onBack={onBack}
    >
      {denied ? (
        <ShellCard>
          <ShellError label="Access denied." />
        </ShellCard>
      ) : (
        <>
          <ShellTitle>Execution metrics</ShellTitle>
          {summary.state === "loading" && (
            <Label accessibilityLiveRegion="polite">Loading…</Label>
          )}
          {summary.state === "error" && <ShellError retry={summary.refresh} />}
          {summary.data?.length === 0 && <Label>No recent metrics.</Label>}
          {summary.data?.map((row, index) => (
            <ShellCard key={`${row.agent}-${row.intent}-${index}`}>
              <ShellTitle>
                {metricName(row.agent ?? row.intent ?? "All executions", locale)}
              </ShellTitle>
              {row.agent && row.intent && (
                <Label translateContent={false}>{metricName(row.intent, locale)}</Label>
              )}
              <View style={[styles.grid, locale !== "en" && styles.reverse]}>
              <Metric label="Requests" value={row.count} />
              <Metric
                numeric
                label="Latency (p50 / p95)"
                value={`${row.p50_ms} / ${row.p95_ms} ms`}
              />
              <Metric label="Model calls" value={row.model_calls} />
              <Metric label="Tool calls" value={row.tool_calls} />
              <Metric label="Outcomes" value={counts(row.statuses, locale)} />
              <Metric
                label="Success rate"
                value={rate(row.statuses.success, row.count)}
              />
              <Metric
                label="Failure rate"
                value={rate(row.statuses.failed, row.count)}
              />
              <Metric label="Tokens" value={counts(row.tokens, locale)} />
              <Metric label="Estimated cost (USD)" value={row.est_cost_usd} />
              <Metric label="Error counts" value={counts(row.errors, locale)} />
              </View>
            </ShellCard>
          ))}
          <ShellTitle>Recent executions</ShellTitle>
          {traces.state === "loading" && (
            <Label accessibilityLiveRegion="polite">Loading…</Label>
          )}
          {traces.state === "error" && <ShellError retry={traces.refresh} />}
          {traces.data?.length === 0 && <Label>No recent executions.</Label>}
          {traces.data?.map((row) => (
            <ShellCard key={row.request_id}>
              <ShellTitle>
                {row.agents.map(agent => metricName(agent, locale)).join(" · ") || "Core Orchestrator"}
              </ShellTitle>
              <View style={[styles.grid, locale !== "en" && styles.reverse]}>
              <Metric label="Outcome" value={metricName(row.status, locale)} />
              <Metric label="Latency" numeric value={`${row.duration_ms} ms`} />
              <Metric
                label="Models used"
                value={row.models_used.join(", ") || null}
              />
              <Metric
                label="Tools used"
                value={
                  counts(row.tool_statuses, locale) ??
                  (row.tools_used.map(tool => metricName(tool, locale)).join(", ") || null)
                }
              />
              <Metric
                label="Recent errors"
                value={row.errors.map(error => metricName(error, locale)).join(", ") || null}
              />
              </View>
            </ShellCard>
          ))}
        </>
      )}
    </HeroFrame>
  );
}

const styles = StyleSheet.create({
  grid: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  reverse: { flexDirection: "row-reverse" },
  metric: {
    width: "48%",
    flexGrow: 1,
    borderRadius: 13,
    backgroundColor: "#f3f8ea",
    paddingHorizontal: 10,
    paddingVertical: 8,
    gap: 3,
  },
  metricLabel: { fontFamily: "Inter_600SemiBold", fontSize: 11, color: "#4d5a50" },
  metricValue: { fontFamily: "Inter_700Bold", fontSize: 14, color: "#032d1d" },
});
