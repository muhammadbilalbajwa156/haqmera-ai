import React, { useEffect, useRef, useState } from "react";
import { Image, Linking, Modal, Platform, Pressable, ScrollView, StyleSheet, Switch, View } from "react-native";
import { LinearGradient } from "expo-linear-gradient";
import Svg, { Circle, Path, Rect } from "react-native-svg";
import { Brand } from "./screens";
import { speak } from "./onboardingVoice";
import { Icon, Label, Tap, type IconName } from "./ui";
import { formatDate, formatNumber, isolateNumber, localeTag, rupeeLabel, useLocale, translate, type Locale } from "./locale";
import { caseIssueKey, occupationLabel, placeLabel } from "./copy";
import { useWorkspace } from "./workspace";
import { money, monthTotals, type Screen } from "./model";
import * as moneyApi from "./api/money";
import { AlertRow, DiaryRecordRow, JobChoices, recordKindLabel, MoneyPanel, MoneyRead, MoneyText, monthPeriod, pakistanToday, pkr, useMoneyCopy, useMoneyRead } from "./panels";
type MoneyPanelProps = React.ComponentProps<typeof MoneyPanel>;
import * as casesApi from "./api/cases";
import { newIdempotencyKey } from "./api/client";
import {
  ActionState, CaseBody, CaseButton, CaseCard, CaseFrame, CaseInput, CaseTile, frame, CaseLink, CaseRow, CaseText, CaseValue, Choices,
  ComplaintRecord, ComplaintsPage, EvidenceChoices, EvidencePager, EvidenceView, RequestState, VoiceInput,
  caseStyles, dataDirection, phoneUrl, safeHttps, saveDownload, shortDate, useCaseAction, useCaseLocale, useEvidencePages, useResource,
  validCaseDate,
} from "./complaints";

import { VoiceLabel } from "./voice/components";
import { voiceCopy } from "./voice/copy";

const ink = "#06351d",
  bold = "Inter_700Bold";
const art = {
  worker: require("./assets/worker-hero.png"),
  rights: require("./assets/rights-hero.png"),
  cases: require("./assets/cases-hero.png"),
  avatar: require("./assets/avatar.png"),
};
export type PageAction =
  | "month"
  | "records"
  | "addPayment"
  | "editRecord"
  | "uploadReceipt"
  | "downloadWages"
  | "employment"
  | "minimum"
  | "hours"
  | "safety"
  | "contract"
  | "downloadContract"
  | "helpline"
  | "caseList"
  | "openCase"
  | "caseDetails"
  | "evidence"
  | "reference"
  | "followup"
  | "downloadCase"
  | "mapSearch"
  | "mapOpen"
  | "mapDirections"
  | "location"
  | "mapListen"
  | "mapCall"
  | "profile"
  | "language"
  | "voices"
  | "accessibility"
  | "tour"
  | "export"
  | "delete"
  | "logout"
  | "notifications"
  | "documents";
type PageProps = {
  height: number;
  onBack: () => void;
  onVoice: () => void;
  onAction: (action: PageAction, id?: string) => void;
};
const titleFor: Record<string, string> = {
  diary: "HaqDiary",
  rights: "Worker Rights & Employment",
  cases: "My Cases",
  maps: "HaqMera Maps",
  settings: "Profile & Settings",
};
const subtitleFor: Record<string, string> = {
  diary: "Your Wage & Work Record",
  rights: "Know your rights, wages and safe working conditions.",
  cases: "Track your complaints, references and case progress in one place.",
  maps: "Find labour offices, legal aid centres and worker assistance services.",
  settings:
    "Manage your information, language, voice, privacy and app preferences.",
};
function PageFrame({
  kind,
  height,
  onBack,
  onAction,
  children,
  dialog,
}: PageProps & { kind: keyof typeof titleFor; children: React.ReactNode; dialog?: React.ReactNode }) {
  const { locale } = useLocale();
  const h = height / 600;
  const icon: IconName =
    kind === "diary"
      ? "calendar-month-outline"
      : kind === "rights"
        ? "shield-check"
        : kind === "cases"
          ? "folder-outline"
          : kind === "maps"
            ? "map-marker-path"
            : "cog-outline";
  return (
    <>
      <View
        style={StyleSheet.absoluteFill}
        accessibilityElementsHidden={!!dialog}
        importantForAccessibility={dialog ? "no-hide-descendants" : "auto"}
        {...(Platform.OS === "web" ? { inert: !!dialog, "aria-hidden": !!dialog } : {})}
      >
        <LinearGradient
          colors={["#fff4ef", "#fdf8f4", "#fff6f0"]}
          style={StyleSheet.absoluteFill}
        />
        <View
          style={{
            position: "absolute",
            top: 10 * h,
            left: 0,
            right: 0,
            alignItems: "center",
          }}
        >
          <Brand />
        </View>
        <Tap label="Go back" onPress={onBack} style={[p.back, { top: 26 * h }]}>
          <Icon name={locale === "en" ? "arrow-left" : "arrow-right"} size={23} />
        </Tap>
        {kind !== "diary" && kind !== "rights" && (
          <Tap
            label="Notifications"
            onPress={() => onAction("notifications")}
            style={[p.notification, { top: 26 * h }]}
          >
            <Icon name="bell-outline" size={20} />
            <View style={p.notificationDot} />
          </Tap>
        )}
        <View
          pointerEvents="none"
          style={{
            position: "absolute",
            left: -10,
            top: 28 * h,
            width: 179,
            height: 126 * h,
            overflow: "hidden",
          }}
        >
          <Image
            source={
              kind === "rights"
                ? art.rights
                : kind === "cases"
                  ? art.cases
                  : art.worker
            }
            resizeMode="contain"
            style={{
              width: 190,
              height: 195 * h,
              position: "absolute",
              top: 0,
              left: -4,
            }}
          />
        </View>
        <View
          style={{
            position: "absolute",
            left: 164,
            right: 14,
            top: kind === "rights" ? (locale === "en" ? 66 : 54) * h : 65 * h,
          }}
        >
          <View
            style={{
              flexDirection: "row",
              alignItems: "center",
              gap: 6,
            }}
          >
            <Icon name={icon} size={kind === "rights" ? 30 : 32} />
            <Label
              style={[
                p.pageTitle,
                {
                  fontSize:
                    kind === "rights" ? 19 : kind === "settings" ? 18 : 23,
                },
                locale !== "en" && { fontSize: kind === "rights" ? 19 : 22 },
              ]}
            >
              {titleFor[kind]}
            </Label>
          </View>
          <Label style={p.pageSubtitle}>{subtitleFor[kind]}</Label>
        </View>
        <Svg
          pointerEvents="none"
          width={390}
          height={31 * h}
          viewBox="0 0 390 50"
          preserveAspectRatio="none"
          style={{ position: "absolute", top: 128 * h }}
        >
          <Path d="M0 4 Q97 67 221 25 Q324 -8 390 19 V50 H0Z" fill="#dcebc7" />
          <Path
            d="M25 24 Q106 64 229 22 Q326 -5 390 18"
            fill="none"
            stroke="#02853e"
            strokeWidth="5"
          />
          <Path d="M178 50 Q298 13 390 29 V50Z" fill="#ffb152" />
        </Svg>
        <Svg
          pointerEvents="none"
          width={390}
          height={31 * h}
          viewBox="0 0 390 50"
          preserveAspectRatio="none"
          style={{ position: "absolute", bottom: 0 }}
        >
          <Path
            d="M0 2 C90 18 139 70 246 36 C320 10 360 10 390 22 V50 H0Z"
            fill="#ffd7a8"
          />
          <Path d="M0 12 C100 26 128 76 247 45 L247 50 H0Z" fill="#ff982e" />
          <Path d="M168 50 C267 50 291 0 390 16 V50Z" fill="#39aa58" />
          <Path d="M230 50 C309 23 350 22 390 25 V50Z" fill="#008c42" />
        </Svg>
        {children}
      </View>
      {dialog}
    </>
  );
}
function Card({
  children,
  style,
}: {
  children: React.ReactNode;
  style?: object;
}) {
  return <View style={[p.card, style]}>{children}</View>;
}
function Tool({
  label,
  icon,
  onPress,
  selected = false,
  tint = "#eff6e6",
}: {
  label: string;
  icon: IconName;
  onPress: () => void;
  selected?: boolean;
  tint?: string;
}) {
  return (
    <Tap
      label={label}
      onPress={onPress}
      selected={selected}
      style={[p.tool, { backgroundColor: selected ? "#05832f" : tint }]}
    >
      <LinearGradient
        colors={selected ? ["#087b31", "#005c2a"] : ["#fffdfa", tint]}
        start={{ x: 0, y: 0 }}
        end={{ x: 1, y: 1 }}
        style={[StyleSheet.absoluteFill, { borderRadius: 15 }]}
      />
      <Icon name={icon} size={25} color={selected ? "white" : "#078122"} />
      <Label style={[p.toolLabel, { color: selected ? "white" : ink }]}>
        {label}
      </Label>
    </Tap>
  );
}
function MiniAssistant({
  onVoice,
  legal = false,
}: {
  onVoice: () => void;
  legal?: boolean;
}) {
  const { locale: language } = useLocale();
  const rtl = language !== "en";
  const title = voiceCopy(language, legal ? "askRights" : "tapSpeak");
  return (
    <Tap
      label={title}
      onPress={onVoice}
      style={p.miniAssistant}
    >
      <LinearGradient
        colors={["#fffdf9", "#f3f9e9"]}
        style={[StyleSheet.absoluteFill, { borderRadius: 22 }]}
      />
      <View style={[m.row, rtl && m.reverse]}>
        <Image source={legal ? art.cases : art.avatar} resizeMode="contain" style={p.miniPortrait} />
        <View style={{ flex: 1, minWidth: 0 }}>
          <VoiceLabel language={language} style={p.assistantName}>{voiceCopy(language, "assistant")}</VoiceLabel>
          <VoiceLabel language={language} style={p.assistantTitle}>{title}</VoiceLabel>
          <VoiceLabel language={language} style={p.assistantSubtitle}>
            {voiceCopy(language, legal ? "miniRights" : "miniWage")}
          </VoiceLabel>
        </View>
      </View>
      <View style={{ alignItems: "center" }}>
        <View style={p.inline}>
          <Icon name="waveform" size={22} color="#96dc35" />
          <View style={p.miniMic}>
            <Icon name="microphone" size={30} color="white" />
          </View>
          <Icon name="waveform" size={22} color="#96dc35" />
        </View>
        {legal && (
          <VoiceLabel language={language} style={{ fontSize: 9, marginTop: 3 }}>
            {voiceCopy(language, "tapSpeak")}
          </VoiceLabel>
        )}
      </View>
    </Tap>
  );
}
export function DiaryPage(props: PageProps) {
  const { diaryTab: tab, setDiaryTab: setTab, recordId, setRecordId } = useWorkspace() as ReturnType<typeof useWorkspace> & {
    recordId?: string;
    setRecordId?: (id: string) => void;
  };
  const { t, rtl, language } = useMoneyCopy();
  const [month, setMonth] = useState(() => pakistanToday().slice(0, 7));
  const [job, setJob] = useState("");
  const [panel, setPanel] = useState<MoneyPanelProps["panel"]>();
  useEffect(() => {
    if (recordId) {
      setPanel({ kind: "money", section: "record", id: recordId });
      setRecordId?.("");
    }
  }, [recordId, setRecordId]);
  const jobs = useMoneyRead("diary-jobs", moneyApi.listJobs, true, true);
  const employment = job || jobs.data?.find((item) => item.is_primary)?.employment_id;
  const period = monthPeriod(month, employment);
  const key = `${month}:${employment ?? ""}`;
  const ready = !jobs.loading && !jobs.error;
  const ledger = useMoneyRead(key, (signal) => moneyApi.analysis(period, signal), ready, true);
  const records = useMoneyRead(key, (signal) => moneyApi.listDiary(period, undefined, signal), ready, true);
  const attendance = useMoneyRead(key, (signal) => moneyApi.listAttendance(period, undefined, signal), ready && tab === "attendance", true);
  const findings = useMoneyRead(key + ":" + language, (signal) => moneyApi.discrepancies(period, signal), ready && tab === "monthly", true);
  const legacy = useMoneyRead(month, (signal) => moneyApi.wageSummary(period, signal), tab === "monthly", true);
  const alerts = useMoneyRead("diary-alerts:" + language, moneyApi.alerts, true, true);
  const open = (section: MoneyPanelProps["panel"]["section"], id?: string, context?: string) => setPanel({ kind: "money", section, id, context });
  const h = props.height / 600;
  const row = [m.row, rtl && m.reverse];
  return (
    <PageFrame {...props} kind="diary" dialog={panel &&
      <MoneyPanel panel={panel} period={period} onMonth={setMonth} onClose={() => setPanel(undefined)} />
    }>
      <ScrollView style={[m.main, { top: 160 * h }]} contentContainerStyle={m.content} keyboardShouldPersistTaps="handled">
        <View style={row}>
          <Tool label={t("Daily Record")} icon="calendar-month-outline" onPress={() => setTab("daily")} selected={tab === "daily"} />
          <Tool label={t("Attendance")} icon="account" onPress={() => setTab("attendance")} selected={tab === "attendance"} />
          <Tool label={t("Monthly Earnings")} icon="chart-bar" onPress={() => setTab("monthly")} selected={tab === "monthly"} />
        </View>
        <MoneyRead state={jobs}>{(rows) => rows.length > 1 && <Card style={m.card}>
          <JobChoices jobs={rows.filter((item) => !item.is_primary)} value={job} onChange={setJob} />
        </Card>}</MoneyRead>
        <Tap label={t("Choose month")} onPress={() => open("month")} style={[p.card, d.summary, ...row]}>
          <View style={p.summaryColumn}>
            <MoneyText translateContent={false} style={[p.summaryLabel, { textAlign: "center" }]}>{monthTitle(month, language)}</MoneyText>
            <MoneyText translateContent={false} style={[p.summaryBig, { textAlign: "center" }]}>
              {ledger.data?.has_records ? rs(ledger.data.totals.received_pkr, language) : ledger.loading ? "…" : "—"}
            </MoneyText>
          </View>
          {([
            ["Agreed", ledger.data?.totals.expected_pkr, "#e4f2d4", "#101810"],
            ["Received", ledger.data?.totals.received_pkr, "#d9f3ff", "#101810"],
            ["Underpayment", ledger.data?.totals.outstanding_pkr, "transparent", "#bf241f"],
          ] as const).map(([label, value, color, text]) => <View key={label} style={[p.summaryColumn, label === "Underpayment" && p.shortfall]}>
            <MoneyText style={[p.summaryLabel, { color: text, textAlign: "center" }]}>{label}</MoneyText>
            <MoneyText translateContent={false} style={[p.summaryValue, { backgroundColor: color, color: text, textAlign: "center" }]}>
              {ledger.data?.has_records ? rs(value, language) : "—"}
            </MoneyText>
          </View>)}
        </Tap>
        <MoneyRead state={ledger}>{({ has_records, totals, missing_inputs }) => !has_records
          ? <MoneyText style={[m.note, { paddingHorizontal: 4 }]}>No ledger data for this period.</MoneyText>
          : (totals.status === "incomplete" || (missing_inputs?.length ?? 0) > 0) && <LedgerGaps missing={missing_inputs ?? []} />}</MoneyRead>
        {tab === "monthly" ? <>
          <Card style={m.card}>
            <MoneyText style={p.sectionTitle}>Monthly Earnings</MoneyText>
            <MoneyRead state={ledger}>{({ has_records, totals, series }) => has_records ? <>
              <MoneyMetric label="Days worked" value={totals.days_worked} />
              <MoneyMetric label="Hours worked" value={totals.hours_worked} />
              <MoneyMetric label="Overtime hours" value={totals.overtime_hours} />
              <MoneyMetric label="Advances" value={pkr(totals.advances_pkr, language)} />
              <MoneyMetric label="Deductions" value={pkr(totals.deductions_pkr, language)} />
              {series.map((point) => <View key={point.period_start} style={m.rule}>
                <MoneyText style={m.note}>{point.period_start}</MoneyText>
                <MoneyMetric label="Agreed" value={pkr(point.expected_pkr, language)} />
                <MoneyMetric label="Received" value={pkr(point.received_pkr, language)} />
              </View>)}
            </> : <MoneyText style={m.note}>No records for this period.</MoneyText>}</MoneyRead>
            <MoneyRead state={legacy}>{(data) => data.entry_count > 0 && <>
              <MoneyText style={p.sectionTitle}>Older wage entries for all jobs</MoneyText>
              <MoneyMetric label="Received" value={pkr(data.total_received_pkr, language)} />
            </>}</MoneyRead>
          </Card>
          <Card style={m.card}>
            <MoneyText style={p.sectionTitle}>Wage discrepancies</MoneyText>
            <MoneyRead state={findings}>{(result) => result.findings.length ? result.findings.map((alert) =>
              <AlertRow key={alert.alert_id} alert={alert} open={(id) => open("alert", id)} />
            ) : <MoneyText style={m.note}>No discrepancies for this period.</MoneyText>}</MoneyRead>
          </Card>
        </> : <Card style={m.card}>
          <View style={row}>
            <MoneyText style={[p.sectionTitle, { flex: 1 }]}>{tab === "attendance" ? "Attendance" : "Recent Records"}</MoneyText>
            <Tap label={t("View All")} onPress={() => open("records", undefined, tab)} style={m.linkButton}><MoneyText style={m.link}>{t("View All") + (rtl ? "" : " ›")}</MoneyText></Tap>
          </View>
          {tab === "attendance" ? <MoneyRead state={attendance}>{({ items }) => {
            return items.length ? items.slice(0, 7).map((record) => <View key={record.record_id} style={m.rule}>
              <DiaryRecordRow record={record} onPress={() => open("record", record.record_id)} />
              {record.hours_worked != null && <MoneyMetric label="Hours worked" value={record.hours_worked} />}
              {record.overtime_hours != null && <MoneyMetric label="Overtime hours" value={record.overtime_hours} />}
            </View>) : <MoneyText style={m.note}>No records for this period.</MoneyText>;
          }}</MoneyRead> : <MoneyRead state={records}>{(page) => page.items.length ? page.items.slice(0, 3).map((record) =>
            <RecentRecord key={record.record_id} record={record} days={ledger.data?.totals.days}
              onPress={() => open("record", record.record_id)} />
          ) : <MoneyText style={m.note}>No records for this period.</MoneyText>}</MoneyRead>}
        </Card>}
        <MiniAssistant onVoice={props.onVoice} />
        <View style={[...row, { alignItems: "stretch" }]}>
          <Tool label={t(tab === "attendance" ? "Add Attendance" : "Add Payment")} icon="plus-circle"
            onPress={() => open("record", undefined, tab === "attendance" ? "attendance" : undefined)} />
          <Tool label={t("Edit Record")} icon="pencil-outline" onPress={() => open("records")} />
          <Tool label={t("Upload Receipt")} icon="image-outline" onPress={() => open("receipts")} />
          <Tool label={t("Download Report")} icon="download" onPress={() => open("reports")} />
        </View>
        <Card style={m.card}>
          <View style={row}>
            <MoneyText style={[p.sectionTitle, { flex: 1 }]}>Wage alerts</MoneyText>
            <Tap label={t("View All")} onPress={() => open("alerts")} style={m.linkButton}><MoneyText style={m.link}>View All</MoneyText></Tap>
          </View>
          <MoneyRead state={alerts}>{(rows) => {
            const visible = rows.filter(({ status }) => status === "active" || status === "read");
            return visible.length ? visible.slice(0, 3).map((alert) => <AlertRow key={alert.alert_id} alert={alert} open={(id) => open("alert", id)} />)
              : <MoneyText style={m.note}>No active or read wage alerts.</MoneyText>;
          }}</MoneyRead>
        </Card>
      </ScrollView>
    </PageFrame>
  );
}

const rs = (value: string | null | undefined, language: Locale) => {
  if (value == null || !Number.isFinite(Number(value))) return "—";
  return rupeeLabel(formatNumber(value, language), language);
};
const monthTitle = (month: string, language: Locale) =>
  formatDate(month + "-15", language, { month: "long", year: "numeric" });

/** A recent diary record in the approved row style: date badge, work or payment summary and the ledger day's status. */
function RecentRecord({ record, days, onPress }: {
  record: moneyApi.DiaryRecord; days?: moneyApi.Ledger["days"]; onPress: () => void;
}) {
  const { t, rtl, language } = useMoneyCopy();
  const date = record.work_date ?? record.payment_date ?? "";
  const day = days?.find((item) => item.work_date === date);
  const value = record.cash_received_pkr ?? record.amount_pkr;
  const expected = day?.expected_pkr == null ? undefined : Number(day.expected_pkr);
  const received = day ? Number(day.received_pkr) : undefined;
  const status = expected === undefined || received === undefined || !day?.received_pkr ? undefined : received < expected ? "under" : "paid";
  const hours = record.hours_worked;
  // Native review: diary hours and payment summaries.
  const work = record.kind === "work_day"
    ? hours != null ? (language === "en" ? `Work: ${hours} hours` : `${language === "pa" ? "کم" : "کام"}: ${isolateNumber(hours)} گھنٹے`) : t("Work day")
    : t(recordKindLabel(record.kind));
  const paid = record.kind === "work_day" ? (day && day.received_pkr != null && Number(day.received_pkr) > 0 ? day.received_pkr : null) : value;
  const displayDate = formatDate(date, language);
  return (
    <Tap label={`${t("Edit Record")} ${displayDate}`} onPress={onPress} style={[d.recordRow, rtl && { flexDirection: "row-reverse" }]}>
      <View style={p.dateChip}>
        <Label translateContent={false} style={p.day}>{formatDate(date, language, { day: "2-digit" })}</Label>
        <Label translateContent={false} style={p.monthTiny}>
          {formatDate(date, language, { month: "short" })}
        </Label>
      </View>
      <MoneyText translateContent={false} style={[p.workLabel, d.recordText]}>{work}</MoneyText>
      <MoneyText translateContent={false} style={[p.recordPaid, d.recordText, { color: status === "under" ? "#ce2b20" : "#111" }]}>
        {paid == null ? "" : `${t(record.kind === "deduction" ? "Deduction" : "Received")}: ${rs(paid, language)}`}
      </MoneyText>
      <View style={[p.recordStatus, { backgroundColor: status === "under" ? "#ff4036" : status === "paid" ? "#1ba81c" : "transparent" }]}>
        {status && <Icon name={status === "under" ? "exclamation" : "check"} size={12} color="white" />}
      </View>
    </Tap>
  );
}

function LedgerGaps({ missing }: { missing: string[] }) {
  const labels: Record<string, string> = {
    attendance: "Attendance", hours_worked: "Hours worked", overtime_multiplier: "Overtime multiplier",
    working_days_per_month: "Working days per month", working_days_per_week: "Working days per week",
    standard_hours_per_day: "Standard hours per day", possible_duplicate: "Possible duplicate receipts",
    piece_rate_unsupported: "Piece rate", overtime_exceeds_total: "Overtime exceeds total hours",
  };
  const { t } = useMoneyCopy();
  return <>
    <MoneyText style={m.note}>Some inputs are missing. A complete balance is unavailable.</MoneyText>
    {missing.map((key) => {
      const label = labels[key];
      const date = key.startsWith("terms:") ? key.slice("terms:".length) : null;
      return label || date ? <MoneyText key={key} style={m.note}>
        {date ? `${t("Wage agreements")} · ${date}` : label}
      </MoneyText> : null;
    })}
  </>;
}

function MoneyMetric({ label, value }: { label: string; value: number | string }) {
  const { rtl } = useMoneyCopy();
  return <View style={[m.row, m.metric, rtl && m.reverse]}>
    <MoneyText style={p.small}>{label}</MoneyText>
    <MoneyText style={p.small} translateContent={false}>{value}</MoneyText>
  </View>;
}

export function RightsPage(props: PageProps) {
  const { t, rtl } = useMoneyCopy();
  const [panel, setPanel] = useState<MoneyPanelProps["panel"]>();
  const open = (section: MoneyPanelProps["panel"]["section"]) => setPanel({ kind: "money", section });
  const h = props.height / 600;
  const topics = [
    ["Your Employment Rights", "Understand rights related to your work.", "scale-balance", "rights", "#e9f5df"],
    ["Minimum Wage", "Check official wage notifications for your location.", "database-outline", "minimum", "#e2f1fc"],
    ["Working Hours & Overtime", "Know working hours and overtime rules.", "clock-outline", "assessment", "#fff0df"],
    ["Workplace Safety", "Guidance for a safe and healthy workplace.", "hard-hat", "protection", "#fff0f1"],
  ] as const;
  const row = [m.row, rtl && m.reverse];
  return (
    <PageFrame {...props} kind="rights" dialog={panel && <MoneyPanel panel={panel} onClose={() => setPanel(undefined)} />}>
      <ScrollView style={[m.main, { top: 174 * h }]} contentContainerStyle={m.content}>
        <View style={[row, { flexWrap: "wrap" }]}>
          {topics.map(([title, body, icon, section, color]) => <Tap key={section} label={t(title)} onPress={() => open(section)}
            style={[p.topic, { width: "48.5%", backgroundColor: color, minHeight: 76 * h }, rtl && m.reverse]}>
            <View style={[p.topicIcon, { backgroundColor: color }]}><Icon name={icon} size={27} /></View>
            <View style={{ flex: 1 }}><MoneyText style={p.topicTitle}>{title}</MoneyText><MoneyText style={p.topicBody}>{body}</MoneyText></View>
            <Icon name={rtl ? "chevron-left" : "chevron-right"} size={13} />
          </Tap>)}
        </View>
        <MiniAssistant onVoice={props.onVoice} legal />
        <View style={[...row, { alignItems: "stretch" }]}>
          <Tool label={t("Create Employment Contract")} icon="file-document-edit-outline" onPress={() => open("contracts")} />
          <Tool label={t("Download Contract")} icon="download" onPress={() => open("contracts")} />
          <Tool label={t("Contact Helpline")} icon="phone" onPress={() => open("protection")} />
        </View>
      </ScrollView>
    </PageFrame>
  );
}
const internalTransitions: Record<casesApi.InternalStatus, readonly casesApi.InternalStatus[]> = {
  open: ["awaiting_user", "waiting_authority", "resolved"],
  awaiting_user: ["open", "waiting_authority", "resolved"],
  waiting_authority: ["open", "awaiting_user", "resolved"],
  resolved: ["open", "closed"],
  closed: [],
};

function CaseTracking({ id, onRemoved }: { id: string; onRemoved: () => void }) {
  const { text, language } = useCaseLocale();
  const detail = useResource(id, signal => casesApi.getCase(id, signal), true);
  const mutation = useCaseAction();
  const report = useCaseAction();
  const vault = useEvidencePages();
  const [attach, setAttach] = useState<string>();
  const [visibleEvidence, setVisibleEvidence] = useState<string>();
  const [note, setNote] = useState("");
  const [date, setDate] = useState("");
  const [documents, setDocuments] = useState(false);
  const [internal, setInternal] = useState<casesApi.InternalStatus>();
  const [external, setExternal] = useState<"under_review" | "resolved">("under_review");
  const [externalNote, setExternalNote] = useState("");
  const [resolution, setResolution] = useState("");
  const [complaint, setComplaint] = useState(false);
  const [deleteReview, setDeleteReview] = useState(false);
  const followKey = useRef<{ key: string; body: string } | undefined>(undefined);
  const value = detail.value;
  const locked = mutation.busy || report.busy || detail.busy;
  function change(apply: () => void) {
    if (!locked) { mutation.clear(); apply(); }
  }
  function saveFollowUp() {
    if (date && !validCaseDate(date)) { mutation.setError("Check the details and try again."); return; }
    const body = { note: note.trim(), follow_up_date: date || undefined, documents_requested: documents };
    const signature = JSON.stringify(body);
    if (followKey.current?.body !== signature) followKey.current = { key: newIdempotencyKey(), body: signature };
    const { key } = followKey.current;
    void mutation.run(signal => casesApi.addFollowUp(id, body, key, signal), () => {
      followKey.current = undefined; setNote(""); setDate(""); setDocuments(false); detail.refresh();
    }, { retryable: true, conflict: detail.refresh });
  }
  const open = value && value.internal_status !== "resolved" && value.internal_status !== "closed";
  const choices = value ? internalTransitions[value.internal_status] : [];
  return <>
    {value && <CaseProgress record={value} />}
    <CaseCard>
      <CaseText heading>Case details</CaseText>
      <RequestState busy={detail.busy} error={detail.error} retry={detail.refresh} />
      {value && <>
        <CaseValue title="Case reference" value={value.case_id} ltr />
        <CaseValue title="Complaint version" value={value.complaint_version} ltr />
        <CaseValue title="Issue" value={translate(caseIssueKey(value.category), language)} />
        <CaseValue title="Internal status" value={text(value.internal_status)} />
        <CaseValue title="Reported external status" value={text(value.external_status)} />
        <CaseValue title="Reported by" value={text(value.external_status_source)} />
        <CaseValue title="Official reference" value={value.official_reference ?? text("No official reference recorded")} ltr={Boolean(value.official_reference)} />
        <CaseValue title="Next follow-up" value={value.next_follow_up} ltr />
        <CaseValue title="Resolution" value={value.resolution} />
        <CaseRow>
          <CaseButton label="Open linked complaint" selected={complaint} onPress={() => setComplaint(current => !current)} />
          <CaseButton label="Refresh" onPress={detail.refresh} disabled={locked} />
          <CaseButton label="Download case report" icon="download" disabled={locked} onPress={() =>
            void report.run(async signal => saveDownload(await casesApi.caseReport(id, language === "en" ? "en" : "ur", signal),
              "haqmera-case.pdf", signal), detail.refresh, { retryable: true })} />
        </CaseRow>
        <ActionState action={report} />
      </>}
    </CaseCard>
    {value && complaint && <ComplaintRecord key={value.complaint_id} id={value.complaint_id} onUpdate={detail.refresh} />}
    {value && <>
      <CaseCard>
        <CaseText heading>Case timeline</CaseText>
        {value.timeline.length === 0 && <CaseText>No timeline entries yet.</CaseText>}
        {value.timeline.map(event => <View key={event.event_id} style={caseStyles.line}>
          <CaseText heading>{event.kind}</CaseText>
          <CaseText raw ltr={language === "en"}>{shortDate(event.at, language)}</CaseText>
          <CaseText>{event.actor}</CaseText>
          <CaseValue title="Complaint version" value={event.complaint_version} ltr />
          <CaseValue title={event.kind === "external_status_recorded" ? "Reported external status" : "Internal status"}
            value={event.params.status ? text(event.params.status) : undefined} />
          <CaseValue title="Next follow-up" value={event.params.date} date />
          <CaseValue title="Link evidence" value={event.params.evidence_id} ltr />
          {event.params.action && <CaseText>{event.params.action}</CaseText>}
          {event.note && <CaseText raw>{event.note}</CaseText>}
        </View>)}
      </CaseCard>
      <CaseCard>
        <CaseText heading>Case evidence</CaseText>
        {value.evidence_ids.length === 0 && <CaseText>No attached evidence.</CaseText>}
        <CaseRow>{value.evidence_ids.map(evidenceId => <CaseButton raw key={evidenceId}
          label={vault.items.find(item => item.evidence_id === evidenceId)?.title ?? evidenceId}
          selected={visibleEvidence === evidenceId} onPress={() => setVisibleEvidence(existing => existing === evidenceId ? undefined : evidenceId)} />)}</CaseRow>
        {visibleEvidence && <EvidenceView key={visibleEvidence} id={visibleEvidence} />}
        {open && <>
          <EvidenceChoices items={vault.items.filter(item => !value.evidence_ids.includes(item.evidence_id))}
            selected={attach ? [attach] : []} onChange={items => change(() => setAttach(items.at(-1)))} />
          <EvidencePager vault={vault} />
          <CaseButton label="Attach selected evidence" disabled={!attach || locked} onPress={() => {
            if (attach) void mutation.run(signal => casesApi.attachEvidence(id, attach, signal),
              () => { setAttach(undefined); detail.refresh(); }, { retryable: true, conflict: detail.refresh });
          }} />
        </>}
      </CaseCard>
      {open && <CaseCard>
        <CaseText heading>Notes and follow-up</CaseText>
        <CaseInput label="Case note" value={note} multi maxLength={1000} onChange={input => change(() => setNote(input))} />
        <CaseInput label="Follow-up date (YYYY-MM-DD)" value={date} ltr maxLength={10} onChange={input => change(() => setDate(input))} />
        <CaseButton label="Documents were requested" selected={documents} disabled={locked} onPress={() => change(() => setDocuments(!documents))} />
        <CaseButton label="Save note or follow-up" disabled={!note.trim() || locked} onPress={saveFollowUp} />
      </CaseCard>}
      {value.internal_status !== "closed" && value.external_status !== "not_submitted" && <CaseCard>
        <CaseText heading>Authority update</CaseText>
        <Choices options={["under_review", "resolved"] as const} value={external} onChange={input => change(() => setExternal(input))} disabled={locked} />
        <CaseInput label="Authority update note" value={externalNote} multi maxLength={1000} onChange={input => change(() => setExternalNote(input))} />
        <CaseButton label="Record authority update" disabled={locked || !externalNote.trim()} onPress={() =>
          void mutation.run(signal => casesApi.updateExternal(id, { status: external, note: externalNote.trim() }, signal),
            () => { setExternalNote(""); detail.refresh(); }, { conflict: detail.refresh })} />
      </CaseCard>}
      {choices.length > 0 && <CaseCard>
        <CaseText heading>Internal status</CaseText>
        <CaseRow>{choices.map(status => <CaseButton key={status} label={status} disabled={locked} selected={internal === status}
          onPress={() => change(() => setInternal(status))} />)}</CaseRow>
        {internal === "resolved" && <CaseInput label="Resolution details" value={resolution} multi maxLength={1000}
          onChange={input => change(() => setResolution(input))} />}
        <CaseButton label="Save internal status" disabled={locked || !internal || !choices.includes(internal)} onPress={() => {
          if (internal) void mutation.run(signal => casesApi.updateInternal(id,
            { status: internal, ...(internal === "resolved" && resolution.trim() && { resolution: resolution.trim() }) }, signal),
          () => { setInternal(undefined); setResolution(""); detail.refresh(); }, { retryable: true, conflict: detail.refresh });
        }} />
      </CaseCard>}
      <CaseCard>
        {deleteReview ? <>
          <CaseText>Remove this case from My Cases?</CaseText>
          <CaseRow>
            <CaseButton label="Delete case" disabled={locked} onPress={() =>
              void mutation.run(signal => casesApi.deleteCase(id, signal), onRemoved, { retryable: true })} />
            <CaseButton label="Cancel" disabled={locked} onPress={() => change(() => setDeleteReview(false))} />
          </CaseRow>
        </> : <CaseButton label="Remove case" disabled={locked} onPress={() => change(() => setDeleteReview(true))} />}
      </CaseCard>
    </>}
    <ActionState action={mutation} consent />
  </>;
}

type StepState = "done" | "current" | "unrecorded";
// Each milestone is shown only when the case itself records it. Nothing is inferred about the authority.
function caseProgress(record?: casesApi.CaseRecord | casesApi.CaseDetail) {
  const labels = ["Case Opened", "Under Review", "Action Pending", "Awaiting Resolution"];
  if (!record) return labels.map(label => ({ label, state: "unrecorded" as StepState }));
  const events = "timeline" in record ? record.timeline : [];
  const reported = (status: string) => events.some(event => event.kind === "external_status_recorded" && event.params.status === status);
  const internal = (status: string) => events.some(event => event.kind === "status_changed" && event.params.status === status);
  const resolved = record.internal_status === "resolved" || record.internal_status === "closed" || record.external_status === "resolved";
  const recorded = [
    true,
    record.external_status === "under_review" || record.external_status === "resolved" || reported("under_review"),
    record.internal_status === "awaiting_user" || record.internal_status === "waiting_authority" ||
      internal("awaiting_user") || internal("waiting_authority"),
    resolved,
  ];
  const last = recorded.lastIndexOf(true);
  return labels.map((label, index) => ({
    label: index === 3 && resolved ? "Resolved" : label,
    state: (!recorded[index] ? "unrecorded" : index === last && !resolved ? "current" : "done") as StepState,
  }));
}
function casePill(record: casesApi.CaseRecord) {
  if (record.internal_status === "resolved") return { label: "Resolved", color: "#e7f4d9" };
  if (record.internal_status === "closed") return { label: "Closed", color: "#ecebe8" };
  if (record.internal_status === "awaiting_user") return { label: "Action Required", color: "#e1f0fb" };
  if (record.external_status === "not_submitted") return { label: "Draft", color: "#f1ecfa" };
  return { label: "In Progress", color: "#fff0d5" };
}
function caseDate(value: string, language: casesApi.Language) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return { day: "—", month: "" };
  const part = (options: Intl.DateTimeFormatOptions) =>
    new Intl.DateTimeFormat(localeTag(language), { timeZone: "Asia/Karachi", ...options }).format(date);
  return { day: part({ day: "2-digit" }), month: part({ month: "short" }) };
}
function CaseProgress({ record, style }: { record?: casesApi.CaseRecord | casesApi.CaseDetail; style?: object }) {
  const { language, design } = useCaseLocale();
  const steps = caseProgress(record);
  const rtl = language !== "en";
  return <View style={[p.card, { padding: 10, direction: "ltr" }, style]}>
    <View style={[p.inline, { justifyContent: "space-between" }, rtl && { flexDirection: "row-reverse" }]}>
      <Label translateContent={false} accessibilityRole="header" style={p.sectionTitle}>{design("Complaint Progress")}</Label>
      <Label translateContent={false} numberOfLines={1} style={[p.progressReference, { maxWidth: 170, writingDirection: "ltr" }]}>
        {record?.case_id ?? "—"}
      </Label>
    </View>
    <View style={[p.timeline, rtl && m.reverse]}>
      {steps.map((step, i) => {
        const next = steps[i + 1];
        const name = design(step.label) + (step.state === "unrecorded" && record ? " · " + design("Not recorded") : "");
        return <View key={step.label} accessible accessibilityLabel={name} style={{ flex: 1, alignItems: "center" }}>
          {next && <View style={[p.connector, rtl ? { right: "50%" } : { left: "50%" }, { backgroundColor: step.state !== "unrecorded" && next.state !== "unrecorded" ? "#35b31e" : "#d4d7d2" }]} />}
          <View style={[p.milestone, {
            backgroundColor: step.state === "done" ? "#2cb514" : "white",
            borderColor: step.state === "unrecorded" ? "#b4b8b5" : "#07834c",
          }]}>
            {step.state === "done" ? <Icon name="check" size={13} color="white" /> :
              step.state === "current" ? <View style={{ width: 8, height: 8, borderRadius: 5, backgroundColor: "#07834c" }} /> : null}
          </View>
          <Label translateContent={false} style={p.milestoneLabel}>{design(step.label)}</Label>
          {record && step.state === "unrecorded" &&
            <Label translateContent={false} style={p.notRecorded}>{design("Not recorded")}</Label>}
        </View>;
      })}
    </View>
  </View>;
}

export function CasesPage(props: PageProps & { caseId?: string; onComplaint?: () => void }) {
  const { language, text, design } = useCaseLocale();
  const h = props.height / 600;
  const rtl = language !== "en";
  const [filter, setFilter] = useState<casesApi.CaseFilter>("active");
  const [selected, setSelected] = useState(props.caseId);
  const [focus, setFocus] = useState<string>();
  const [centre, setCentre] = useState<{ complaintId?: string } | null>(null);
  const list = useResource(!selected && !centre ? filter : undefined, signal => casesApi.listCases(filter, signal));
  const report = useCaseAction();
  if (centre) return <ComplaintsPage height={props.height} onBack={() => setCentre(null)} onVoice={props.onVoice}
    complaintId={centre.complaintId} />;
  if (selected) return <CaseFrame height={props.height} onBack={() => setSelected(undefined)} art="cases" icon="folder-outline"
    title="My Cases" subtitle="Track your complaints, references and case progress in one place."
    onNotifications={() => props.onAction("notifications")}>
    <CaseBody top={160 * h}>
      <CaseTracking key={selected} id={selected} onRemoved={() => setSelected(undefined)} />
    </CaseBody>
  </CaseFrame>;
  const cases = list.value ?? [];
  const current = cases.find(row => row.case_id === focus) ?? cases[0];
  const open = (id?: string) => { if (id) { setFocus(id); setSelected(id); } };
  const rowHeight = Math.max(30, (118 * h - 48) / 3);
  const reverse = rtl && { flexDirection: "row-reverse" as const };
  return <CaseFrame height={props.height} onBack={props.onBack} art="cases" icon="folder-outline" title="My Cases"
    subtitle="Track your complaints, references and case progress in one place." onNotifications={() => props.onAction("notifications")}>
    <View style={[frame.row, { top: 152 * h, height: 65 * h }, reverse]}>
      <CaseTile label="Active & Resolved Cases" icon="folder-outline" selected={filter === "resolved"}
        onPress={() => setFilter(filter === "active" ? "resolved" : "active")} />
      <CaseTile label="HaqMera Reference Numbers" icon="pound" disabled={!current} onPress={() => open(current?.case_id)} />
      <CaseTile label="Official Complaint References" icon="file-document-check-outline" disabled={!current}
        onPress={() => setCentre({ complaintId: current?.complaint_id })} />
      <CaseTile label="Complaint Progress Timeline" icon="timeline-outline" disabled={!current} onPress={() => open(current?.case_id)} />
      <CaseTile label="Follow-up Reminders" icon="bell-outline" disabled={!current} onPress={() => open(current?.case_id)} />
    </View>
    <View style={[p.card, { position: "absolute", left: 12, right: 12, top: 230 * h, height: 118 * h, padding: 10 }]}>
      <View style={[p.inline, { justifyContent: "space-between", paddingBottom: 6 }, reverse]}>
        <View style={[p.inline, reverse]}>
          <Icon name="layers-outline" size={18} />
          <Label translateContent={false} style={p.sectionTitle}>{design("My Cases")}</Label>
        </View>
        <View style={[p.inline, { gap: 5 }, reverse]}>
          {(["active", "resolved"] as const).map(option => <Pressable key={option} accessibilityRole="button"
            accessibilityLabel={text(option)} accessibilityState={{ selected: filter === option }} aria-pressed={filter === option}
            hitSlop={8} onPress={() => setFilter(option)} style={[p.filter, filter === option && p.filterOn]}>
            <Label translateContent={false} style={[p.viewAll, filter === option && { color: "white" }]}>{text(option)}</Label>
          </Pressable>)}
        </View>
      </View>
      <RequestState busy={list.busy} error={list.error} retry={list.refresh} />
      {list.value?.length === 0 && <Label translateContent={false} style={[p.small, { paddingTop: 8 }]}>{text("No cases in this view.")}</Label>}
      <ScrollView style={{ flex: 1 }}>
        {cases.map(row => {
          const pill = casePill(row);
          const date = caseDate(row.created_at, language);
          const chosen = current?.case_id === row.case_id;
          return <Pressable key={row.case_id} accessibilityRole="button" accessibilityLabel={translate(caseIssueKey(row.category), language) + " · " + row.case_id}
            accessibilityState={{ selected: chosen }} onPress={() => open(row.case_id)}
            style={({ pressed }) => [p.caseRow, reverse, { minHeight: rowHeight }, chosen && { backgroundColor: "#f1f6e9" }, pressed && { opacity: .75 }]}>
            <Label translateContent={false} numberOfLines={2} style={[p.caseStatus, { backgroundColor: pill.color }]}>{design(pill.label)}</Label>
            <Label translateContent={false} numberOfLines={1} style={[p.caseRef, { writingDirection: "ltr", textAlign: rtl ? "right" : "left" }]}>{row.case_id}</Label>
            <Label translateContent={false} numberOfLines={2} style={p.caseTitle}>{translate(caseIssueKey(row.category), language)}</Label>
            <View style={[p.dateChip, { minWidth: 28 }]}>
              <Label translateContent={false} style={{ fontFamily: bold, fontSize: 9 }}>{date.day}</Label>
              <Label translateContent={false} style={{ fontSize: 6.5, lineHeight: 9 }}>{date.month}</Label>
            </View>
            <Icon name={rtl ? "chevron-left" : "chevron-right"} size={14} />
          </Pressable>;
        })}
      </ScrollView>
    </View>
    <CaseProgress record={current} style={{ position: "absolute", left: 12, right: 12, top: 359 * h, height: 82 * h }} />
    <View style={[frame.row, { top: 452 * h, height: 76 * h }, reverse]}>
      <CaseTile label="Open Case" icon="folder-plus-outline" primary onPress={props.onComplaint ?? (() => setCentre({}))} />
      <CaseTile label="Add Evidence" icon="image-plus" tint="#fff1dc" onPress={() => setCentre({})} />
      <CaseTile label="Add Official Reference" icon="file-document-outline" tint="#e5f4ff" disabled={!current}
        onPress={() => setCentre({ complaintId: current?.complaint_id })} />
      <CaseTile label="Prepare Follow-up" icon="calendar-check-outline" tint="#f4eaff" disabled={!current} onPress={() => open(current?.case_id)} />
      <CaseTile label="Download Case Report" icon="download" tint="#eff7e5" disabled={!current || report.busy} onPress={() => {
        const id = current?.case_id;
        if (id) void report.run(async signal => saveDownload(await casesApi.caseReport(id, language === "en" ? "en" : "ur", signal),
          "haqmera-case.pdf", signal), () => undefined, { retryable: true });
      }} />
    </View>
    <View style={[p.card, { position: "absolute", left: 12, right: 12, top: 539 * h, minHeight: 41 * h, paddingHorizontal: 11,
      paddingVertical: 6, flexDirection: "row", alignItems: "center", gap: 8, backgroundColor: "#fff4e9" }]}>
      <Icon name="information" size={23} color="#058318" />
      <View style={{ flex: 1 }}>
        {report.busy || report.error ? <RequestState busy={report.busy} error={report.error} retry={report.retry} /> :
          <Label translateContent={false} style={{ fontSize: 9, lineHeight: 12 }}>
            {design("Keep your case details, evidence and references together and plan timely follow-ups.")}
          </Label>}
      </View>
      <Icon name="gavel" size={27} color="#864620" />
    </View>
  </CaseFrame>;
}

function mapLinks(office?: casesApi.Office) {
  const directions = safeHttps(office?.directions_url);
  if (!directions) return {};
  const url = new URL(directions);
  if (url.hostname !== "www.google.com" || url.pathname !== "/maps/dir/") return {};
  const destination = url.searchParams.get("destination");
  if (!destination) return {};
  const search = new URL("https://www.google.com/maps/search/");
  search.searchParams.set("api", "1");
  search.searchParams.set("query", destination);
  const place = url.searchParams.get("destination_place_id");
  if (place) search.searchParams.set("query_place_id", place);
  // Rebuild both links with the public destination only.
  const route = new URL("https://www.google.com/maps/dir/");
  route.searchParams.set("api", "1");
  route.searchParams.set("destination", destination);
  if (place) route.searchParams.set("destination_place_id", place);
  return { directions: route.href, search: search.href };
}
function DestinationDetails({ office }: { office: casesApi.Office }) {
  const { language, text } = useCaseLocale();
  const maps = mapLinks(office);
  return <CaseCard>
    <CaseText heading>Destination details</CaseText>
    <CaseText heading>{office.name}</CaseText>
    <CaseText raw>{placeLabel(office.address, language)}</CaseText>
    <CaseValue title="District" value={placeLabel(office.district, language)} />
    <CaseValue title="Category" value={text(office.kind)} />
    <CaseValue title="Verified on" value={office.retrieved_on} date />
    <CaseText heading>Verified contacts</CaseText>
    {office.phone ? <CaseLink label={office.phone} raw url={phoneUrl(office.phone)} /> : <CaseText>No verified phone listed.</CaseText>}
    <CaseLink label="Phone source" url={safeHttps(office.phone_source_url)} />
    <CaseLink label="Source" url={safeHttps(office.source_url)} />
    {office.distance_label && <CaseText raw>{office.distance_label}</CaseText>}
    {office.travel_time_seconds != null && <CaseValue title="Estimated drive (minutes)" value={Math.ceil(office.travel_time_seconds / 60)} ltr />}
    <CaseRow>
      <CaseLink label={language === "en" ? office.directions_label || "Directions" : "Get Directions"} url={maps.directions} />
      <CaseLink label="Open in Google Maps" url={maps.search} />
    </CaseRow>
  </CaseCard>;
}
function MapSheet({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  const { language, design } = useCaseLocale();
  return <Modal visible transparent animationType="fade" onRequestClose={onClose}>
    <View style={p.sheetRoot}>
      <Pressable accessibilityRole="button" accessibilityLabel={design("Close dialog")} onPress={onClose} style={StyleSheet.absoluteFill} />
      <View role="dialog" aria-modal accessibilityViewIsModal aria-label={design(title)} style={p.sheet}>
        <LinearGradient colors={["#fffaf5", "#fdf8f1"]} style={[StyleSheet.absoluteFill, { borderRadius: 22 }]} />
        <View style={[p.inline, { justifyContent: "space-between", paddingBottom: 8, direction: language === "en" ? "ltr" : "rtl" }]}>
          <Label translateContent={false} accessibilityRole="header" style={[p.sectionTitle, { fontSize: 15 }]}>{design(title)}</Label>
          <Pressable accessibilityRole="button" accessibilityLabel={design("Close")} onPress={onClose} hitSlop={10} style={[frame.round, { position: "relative" }]}>
            <Icon name="close" size={20} />
          </Pressable>
        </View>
        <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={[{ gap: 10, paddingBottom: 6 },
          { direction: language === "en" ? "ltr" : "rtl" }]}>{children}</ScrollView>
      </View>
    </View>
  </Modal>;
}
const mapKinds = [
  { kind: "labour", label: "Nearby Labour Offices", icon: "map-marker-outline" },
  { kind: "legal_aid", label: "Legal Aid Centres", icon: "scale-balance" },
  { kind: "workers_welfare", label: "Worker Assistance Centres", icon: "account-group-outline" },
] as const;
function MapsSearch({ props }: { props: PageProps & { officeId?: string } }) {
  const { language, text, design } = useCaseLocale();
  const { preferences } = useWorkspace();
  const h = props.height / 600;
  const rtl = language !== "en";
  const [district, setDistrict] = useState("");
  const [kind, setKind] = useState<casesApi.OfficeKind | "">("");
  const [applied, setApplied] = useState({ district: "", kind: "" as casesApi.OfficeKind | "" });
  const [manual, setManual] = useState(false);
  const initial = useResource(manual ? undefined : language, signal => casesApi.getNearby("", "", language, signal));
  const action = useCaseAction();
  const [result, setResult] = useState<{ language: Locale; data: casesApi.HelpNearby }>();
  const [selected, setSelected] = useState(props.officeId);
  const [sheet, setSheet] = useState<"search" | "details">();
  const shown = manual ? (result?.language === language ? result.data : undefined) : initial.value;
  const offices = shown?.offices.filter(office => office.verification_status === "verified") ?? [];
  const office = offices.find(row => row.id === selected) ?? offices[0];
  const emergency = shown?.emergency.filter(value => value.verification_status === "verified") ?? [];
  const maps = mapLinks(office);
  const phone = phoneUrl(office?.phone);
  const geo = useRef<{ cancel: () => void } | null>(null);
  const directionsAudio = useRef<AbortController | null>(null);
  const [audioUnavailable, setAudioUnavailable] = useState(false);
  const [locating, setLocating] = useState(false);
  const [locationError, setLocationError] = useState(false);
  const searchLanguage = useRef(language);
  useEffect(() => () => geo.current?.cancel(), []);
  useEffect(() => () => directionsAudio.current?.abort(), [language, office?.id, preferences.quiet]);

  function fetchNearby(nextDistrict: string, nextKind: casesApi.OfficeKind | "", point?: string) {
    // A geolocation attempt is consumed by one request. Refreshes and retries use the district only.
    void action.run(signal => casesApi.getNearby(nextDistrict, nextKind, language, signal, point),
      data => setResult({ language, data }), { retryable: !point });
  }
  useEffect(() => {
    if (searchLanguage.current === language) return;
    searchLanguage.current = language;
    geo.current?.cancel();
    geo.current = null;
    setLocating(false);
    action.cancel();
    action.clear();
    if (manual) fetchNearby(applied.district, applied.kind);
  }, [language, manual, applied]);

  function search(nextDistrict: string, nextKind: casesApi.OfficeKind | "", point?: string) {
    if (action.busy) return;
    const clean = nextDistrict.trim();
    setApplied({ district: clean, kind: nextKind });
    setKind(nextKind);
    setSelected(undefined);
    setLocationError(false);
    setManual(true);
    setResult(undefined);
    setSheet(undefined);
    fetchNearby(clean, nextKind, point);
  }
  function useLocation() {
    if (action.busy || geo.current) return;
    const geolocation = typeof navigator !== "undefined" ? navigator.geolocation : undefined;
    if (!geolocation) { setLocationError(true); return; }
    let cancelled = false;
    geo.current = { cancel: () => { cancelled = true; } };
    setLocationError(false);
    setLocating(true);
    function complete() {
      if (cancelled) return false;
      geo.current = null;
      setLocating(false);
      return true;
    }
    geolocation.getCurrentPosition(({ coords }) => {
      if (complete()) search(district, kind, coords.latitude.toFixed(2) + "," + coords.longitude.toFixed(2));
    }, () => { if (complete()) setLocationError(true); }, { enableHighAccuracy: false, maximumAge: 0, timeout: 12000 });
  }
  const openUrl = (url?: string) => { if (url) void Linking.openURL(url).catch(() => undefined); };
  const busy = (!manual && initial.busy) || action.busy || locating;
  const failure = manual ? action.error : initial.error;
  const reverse = rtl && { flexDirection: "row-reverse" as const };
  const place = placeLabel(office?.district || applied.district, language);
  const officeName = office ? text(office.name) : "";
  const address = office ? placeLabel(office.address, language) : "";
  const message = shown && (language === "en" || /[\u0600-\u06ff]/.test(shown.message)
    ? shown.message
    : text({
      found: "Verified offices in your district.",
      no_verified_offices: "No verified office found",
      needs_district: "Choose a district to find nearby offices.",
      routes_unavailable: "Map routes are unavailable.",
    }[shown.status]));
  const dialog = sheet === "search" ? <MapSheet title="Search destination" onClose={() => setSheet(undefined)}>
    <CaseCard>
      <CaseInput label="District" value={district} onChange={setDistrict} maxLength={60} />
      <VoiceInput onText={value => setDistrict(value.slice(0, 60))} />
      <CaseText>Category</CaseText>
      <View style={{ alignSelf: "flex-start" }}>
        <CaseButton label="All services" selected={!kind} onPress={() => setKind("")} />
      </View>
      <Choices options={casesApi.officeKinds} value={kind as casesApi.OfficeKind} onChange={setKind} />
      <CaseButton label="Search nearby" icon="magnify" disabled={action.busy || locating} onPress={() => search(district, kind)} />
    </CaseCard>
    <CaseCard>
      <CaseText>If permitted, your rounded location is sent once to Google Maps to estimate driving distance.</CaseText>
      <CaseButton label="Use approximate location once" icon="crosshairs-gps" disabled={action.busy || locating} onPress={useLocation} />
      <RequestState busy={locating} error={locationError ? "Location is unavailable. Search by district or try again." : undefined} />
    </CaseCard>
  </MapSheet> : sheet === "details" && office ? <MapSheet title="Destination Details & Routes" onClose={() => setSheet(undefined)}>
    <DestinationDetails office={office} />
    {offices.length > 1 && <CaseCard>
      <CaseText heading>Other verified destinations</CaseText>
      {offices.map(row => <CaseButton key={row.id} raw label={row.name} selected={row.id === office.id}
        onPress={() => setSelected(row.id)} icon="map-marker-outline" />)}
    </CaseCard>}
    {emergency.length > 0 && <CaseCard>
      <CaseText heading>Emergency contacts</CaseText>
      {emergency.map(value => <View key={value.number} style={caseStyles.line}>
        <CaseLink raw label={value.label + " · " + value.number} url={phoneUrl(value.number)} />
        <CaseLink label="Source" url={safeHttps(value.source_url)} />
      </View>)}
    </CaseCard>}
  </MapSheet> : undefined;
  return <CaseFrame height={props.height} onBack={props.onBack} art="worker" icon="map-marker-path" title="HaqMera Maps"
    subtitle="Find labour offices, legal aid centres and worker assistance services." onNotifications={() => props.onAction("notifications")}
    dialog={dialog}>
    <View style={[frame.row, { top: 152 * h, height: 65 * h }, reverse]}>
      {mapKinds.map(tile => <CaseTile key={tile.kind} label={tile.label} icon={tile.icon} tint="#f4f6e8"
        selected={manual && applied.kind === tile.kind} disabled={busy} onPress={() => search(district, tile.kind)} />)}
      <CaseTile label="Destination Details & Routes" icon="map-marker-path" tint="#f4f6e8" onPress={() => setSheet("search")} />
    </View>
    <View style={[p.card, { position: "absolute", left: 12, right: 12, top: 231 * h, height: 170 * h, overflow: "hidden",
      flexDirection: "row", borderRadius: 18 }]}>
      <View style={{ width: "53%", height: "100%", backgroundColor: "#f1eee8" }}>
        <MapIllustration />
        <Pressable accessibilityRole="button" accessibilityLabel={design("Choose district")} onPress={() => setSheet("search")}
          hitSlop={6} style={p.districtPill}>
          <Icon name="map-marker-outline" size={13} />
          <Label translateContent={false} numberOfLines={1} style={{ fontFamily: bold, fontSize: 9, flexShrink: 1 }}>{design("Choose district")}</Label>
          <Icon name="chevron-down" size={13} />
        </Pressable>
        <Label translateContent={false} numberOfLines={1}
          style={{ position: "absolute", top: 64 * h, left: 12, right: 8, fontFamily: bold, fontSize: place ? 19 : 15, textAlign: rtl ? "right" : "left" }}>
          {place || design("Your district")}
        </Label>
        {message || audioUnavailable ? <View style={[p.mapMessage, { top: 64 * h + 30 }]}>
          <Label translateContent={false} accessibilityLiveRegion="polite" numberOfLines={4}
            style={[{ fontSize: 8.5, lineHeight: 11 }, dataDirection(message)]}>
            {audioUnavailable ? translate("Audio is unavailable. The text is still available.", language) : message}
          </Label>
        </View> : null}
        <View style={p.mapCaption}>
          <Label translateContent={false} style={{ fontSize: 8 }}>{design("Illustrative map")}</Label>
          {shown?.maps_attribution ? <Label translateContent={false} style={{ fontSize: 8, fontFamily: bold }}>{shown.maps_attribution}</Label> : null}
        </View>
      </View>
      <View style={{ flex: 1, padding: 9, justifyContent: "space-around", gap: 3 }}>
        {busy ? <RequestState busy /> : failure ? <RequestState error={failure} retry={manual ? () => {
          if (action.retry) action.retry();
          else search(applied.district, applied.kind);
        } : initial.refresh} /> : office ? <>
          <View>
            <Pressable accessibilityRole="button" accessibilityLabel={officeName} onPress={() => setSheet("details")} style={p.officeName}>
              <Label translateContent={false} numberOfLines={2} style={[{ fontFamily: bold, fontSize: 13 }, dataDirection(officeName)]}>{officeName}</Label>
            </Pressable>
            <Label translateContent={false} numberOfLines={2} style={{ fontSize: 8.2, marginTop: 3 }}>
              {text(office.kind) + " · " + placeLabel(office.district, language)}
            </Label>
            <View style={[p.exampleBadge, p.inline, { gap: 3 }]}>
              <Icon name="check-decagram" size={10} color="#078122" />
              <Label translateContent={false} style={{ fontSize: 8 }}>{design("Verified") + " · "}</Label>
              <Label translateContent={false} style={{ fontSize: 8 }}>{formatDate(office.retrieved_on, language)}</Label>
            </View>
          </View>
          <View style={p.mapDetail}>
            <Icon name="map-marker-outline" size={14} />
            <Label translateContent={false} numberOfLines={2} style={[p.mapDetailText, dataDirection(address)]}>{address}</Label>
          </View>
          <View style={p.mapDetail}>
            <Icon name="clock-outline" size={14} />
            <Label translateContent={false} style={p.mapDetailText}>{design("Opening hours not verified")}</Label>
          </View>
          <View style={p.mapDetail}>
            <Icon name="phone" size={14} />
            <Label translateContent={false} style={[p.mapDetailText, office.phone ? { writingDirection: "ltr", fontFamily: bold } : null]}>
              {office.phone || design("Phone number not verified")}
            </Label>
          </View>
          <Pressable accessibilityRole="button" accessibilityLabel={design("View on Map")} disabled={!maps.search}
            onPress={() => openUrl(maps.search)} style={[p.viewMap, !maps.search && { opacity: .5 }]}>
            <Icon name="map-marker-outline" size={18} />
            <Label translateContent={false} style={{ fontFamily: bold, fontSize: 10 }}>{design("View on Map")}</Label>
          </Pressable>
        </> : shown ? <>
          <Label translateContent={false} style={{ fontFamily: bold, fontSize: 12 }}>{design("No verified office found")}</Label>
          {emergency.map(value => <CaseLink key={value.number} raw label={value.label + " · " + value.number} url={phoneUrl(value.number)} />)}
        </> : <Label translateContent={false} style={{ fontSize: 10 }}>{design("Choose district")}</Label>}
      </View>
    </View>
    <View style={[frame.row, { top: 414 * h, height: 38 * h }]}>
      <Pressable accessibilityRole="button" accessibilityLabel={design("Speak Destination")} onPress={() => setSheet("search")}
        style={[p.mapButton, { backgroundColor: "#087b31" }]}>
        <Icon name="microphone" size={23} color="white" />
        <Label translateContent={false} style={[p.mapButtonText, { color: "white" }]}>{design("Speak Destination")}</Label>
      </Pressable>
      <Pressable accessibilityRole="button" accessibilityLabel={design("Use My Location")} onPress={() => setSheet("search")}
        style={p.mapButton}>
        <Icon name="crosshairs-gps" size={22} />
        <Label translateContent={false} style={p.mapButtonText}>{design("Use My Location")}</Label>
      </Pressable>
    </View>
    <Pressable accessibilityRole="button" accessibilityLabel={design("Get Directions")} disabled={!maps.directions}
      onPress={() => openUrl(maps.directions)}
      style={[p.directions, { top: 464 * h, minHeight: Math.max(48, 36 * h) }, reverse, !maps.directions && { opacity: .55 }]}>
      <Icon name="navigation" size={22} color="white" />
      <Label translateContent={false} style={{ fontFamily: bold, fontSize: 15, color: "white" }}>{design("Get Directions")}</Label>
      <Icon name={rtl ? "chevron-left" : "chevron-right"} size={22} color="white" />
    </Pressable>
    <View style={[frame.row, { top: 513 * h, height: 61 * h }]}>
      <CaseTile label="Listen to Directions" icon="volume-high" disabled={!office || preferences.quiet} onPress={() => {
        if (!office) return;
        setAudioUnavailable(false);
        directionsAudio.current?.abort();
        directionsAudio.current = speak(officeName + ". " + address, language, () => setAudioUnavailable(true));
      }} />
      <CaseTile label="Change language" icon="translate" onPress={() => props.onAction("language")} />
      <CaseTile label="Call Office" icon="phone" disabled={!phone} onPress={() => openUrl(phone)} />
      <CaseTile label="Open in Google Maps" icon="google-maps" disabled={!maps.search} onPress={() => openUrl(maps.search)} />
    </View>
  </CaseFrame>;
}
function MapIllustration() {
  return <Svg width="100%" height="100%" viewBox="0 0 200 200" preserveAspectRatio="none" accessible={false}>
    <Rect width="200" height="200" fill="#f0eeec" />
    {Array.from({ length: 9 }, (_, i) => <Path key={i} d={`M${i * 28 - 20} 0 L${i * 28 + 30} 200 M0 ${i * 26} L200 ${i * 26 + 25}`}
      stroke="white" strokeWidth="4" />)}
    <Path d="M15 0 L74 200 M0 155 L200 61" stroke="#ffd87a" strokeWidth="8" />
    <Path d="M-5 80 L60 103 L78 30 L130 64 L200 25" stroke="#c7e6c0" strokeWidth="9" fill="none" />
    <Path d="M43 164 L84 118 L118 112 L146 61 L175 70" stroke="white" strokeWidth="10" fill="none" />
    <Path d="M43 164 L84 118 L118 112 L146 61 L175 70" stroke="#1680ff" strokeWidth="6" strokeLinejoin="round" fill="none" />
    <Circle cx="43" cy="164" r="10" fill="#1680ff" stroke="white" strokeWidth="3" />
    <Path d="M175 74 C168 61 158 55 158 42 A17 17 0 1 1 192 42 C192 55 182 63 175 74Z" fill="#f1322c" stroke="white" strokeWidth="2" />
    <Circle cx="175" cy="41" r="5" fill="white" />
  </Svg>;
}

export function MapsPage(props: PageProps & { officeId?: string }) {
  return <MapsSearch props={props} />;
}
export function SettingsPage(props: PageProps) {
  const { t, rtl, language } = useMoneyCopy();
  const h = props.height / 600;
  const [panel, setPanel] = useState<MoneyPanelProps["panel"]>();
  const open = (section: MoneyPanelProps["panel"]["section"]) => setPanel({ kind: "money", section });
  const profile = useMoneyRead("settings-profile", moneyApi.optionalProfile, true, true);
  const jobs = useMoneyRead("settings-jobs", moneyApi.listJobs, true, true);
  const preferences = useMoneyRead("settings-preferences", moneyApi.preferences, true, true);
  const settings = [
    ["Personal & Employment Information", "Your profile, job details and work information.", "card-account-details-outline", "profile", "#def7d7"],
    ["Language Preferences", "Choose Urdu, English or Punjabi.", "web", "language", "#e2f2ff"],
    ["Assistant Voice Settings", "Choose the assistant’s voice and playback.", "microphone", "voices", "#efe8ff"],
    ["Automatic Spoken Greetings", "Hear a greeting when you return Home.", "waveform", "greetings", "#fff1d5"],
    ["Accessibility Settings", "Choose text size and accessibility mode.", "human-handsup", "accessibility", "#e3f4d6"],
    ["Privacy & Quiet Mode", "Manage saved-data consents and quiet mode.", "shield-lock-outline", "privacy", "#ffdfdf"],
  ] as const;
  return (
    <PageFrame {...props} kind="settings" dialog={panel && <MoneyPanel panel={panel} onClose={() => setPanel(undefined)} />}>
      <ScrollView style={[m.main, { top: 154 * h }]} contentContainerStyle={m.content}>
        <View style={[p.profileCard, m.profile, rtl && m.reverse]}>
          <LinearGradient colors={["#0a9137", "#00522a", "#003e25"]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={StyleSheet.absoluteFill} />
          <Image source={art.avatar} style={p.profileAvatar} />
          <View style={{ flex: 1 }}>
            <MoneyRead state={profile}>{(data) => data?.display_name
              ? <MoneyText translateContent={false} style={m.name}>{data.display_name}</MoneyText>
              : <MoneyText style={m.name}>No profile saved.</MoneyText>}</MoneyRead>
            <MoneyRead state={jobs}>{(data) => {
              const primary = data.find((item) => item.is_primary);
              return primary ? <MoneyText translateContent={false} style={m.profileJob}>
                {[occupationLabel(primary.occupation ?? "", language), placeLabel(primary.district ?? "", language)].filter(Boolean).join(" · ")}
              </MoneyText> : <MoneyText style={m.profileJob}>No jobs saved.</MoneyText>;
            }}</MoneyRead>
          </View>
          <Tap label={t("Edit Profile")} onPress={() => open("profile")} style={p.editProfile}>
            <Icon name="pencil-outline" size={15} /><MoneyText style={{ fontFamily: bold, fontSize: 10 }}>Edit Profile</MoneyText>
          </Tap>
        </View>
        {settings.map(([title, description, icon, section, color]) => <Tap key={section} label={t(title)}
          onPress={() => open(section)} style={[p.settingsRow, m.settingsRow, rtl && m.reverse]}>
          <View style={[p.settingIcon, { backgroundColor: color }]}><Icon name={icon} size={23} /></View>
          <View style={{ flex: 1 }}><MoneyText style={p.settingTitle}>{title}</MoneyText><MoneyText style={p.settingDescription}>{description}</MoneyText></View>
          {section === "privacy" || section === "greetings" ? (() => {
            const on = !!preferences.data && (section === "privacy" ? preferences.data.preferences.quiet_mode : preferences.data.preferences.auto_greeting);
            return <View accessibilityLabel={t(on ? "On" : "Off")} style={[d.track, on && d.trackOn]}>
              <View style={[d.knob, on && { alignSelf: rtl ? "flex-start" : "flex-end" }, !on && { alignSelf: rtl ? "flex-end" : "flex-start" }]} />
            </View>;
          })() : <Icon name={rtl ? "chevron-left" : "chevron-right"} size={18} />}
        </Tap>)}
        <MoneyRead state={preferences}>{() => null}</MoneyRead>
        <View style={[m.row, rtl && m.reverse]}>
          <Tool label={t("Replay App Tour")} icon="play-circle-outline" tint="#e9f4ff" onPress={() => open("tour")} />
          <Tool label={t("Export My Data")} icon="download" tint="#eff8e7" onPress={() => open("export")} />
          <Tool label={t("Delete My Data")} icon="trash-can-outline" tint="#ffebee" onPress={() => open("delete")} />
        </View>
        <Tap label={t("Log Out")} onPress={() => open("logout")} style={[p.logout, m.logout, rtl && m.reverse]}>
          <Icon name="logout" size={22} color="#ce1f1b" /><MoneyText style={{ fontFamily: bold, fontSize: 18, color: "#ce1f1b" }}>Log Out</MoneyText>
        </Tap>
      </ScrollView>
    </PageFrame>
  );
}

const m = StyleSheet.create({
  main: { position: "absolute", bottom: 25, left: 0, right: 0 },
  content: { paddingHorizontal: 14, paddingBottom: 14, gap: 9 },
  row: { flexDirection: "row", alignItems: "center", gap: 7 },
  reverse: { flexDirection: "row-reverse" },
  card: { padding: 10, gap: 5 },
  link: { color: "#03632c", fontSize: 12, fontFamily: bold, paddingVertical: 8 },
  linkButton: { minWidth: 48, minHeight: 48, justifyContent: "center" },
  note: { fontSize: 12, color: "#34523d" },
  rule: { borderTopWidth: 1, borderTopColor: "#dce9d5", marginTop: 4, paddingTop: 5 },
  metric: { justifyContent: "space-between" },
  profile: { position: "relative", left: 0, right: 0, minHeight: 78, gap: 6 },
  name: { fontSize: 14, fontFamily: bold, color: "white" },
  profileJob: { color: "white", fontSize: 11 },
  settingsRow: { minHeight: 48, gap: 10 },
  logout: { position: "relative", left: 0, right: 0, minHeight: 52 },
});

export function ReaderPage({
  screen,
  onNavigate,
  onAction,
}: {
  screen: Screen;
  onNavigate: (screen: Screen) => void;
  onAction: (action: PageAction) => void;
}) {
  const {
    profile,
    entries,
    month,
    includeExamples,
    preferences,
    setPreferences,
  } = useWorkspace();
  const { locale } = useLocale();
  const totals = monthTotals(entries, month, includeExamples);
  return (
    <View
      style={{
        padding: 22,
        backgroundColor: preferences.contrast ? "white" : "#fffaf4",
        minHeight: "100%",
        gap: 14,
      }}
    >
      <Label style={{ fontFamily: bold, fontSize: 25 }}>Reading mode</Label>
      <Label style={{ fontSize: 20 }}>
        {titleFor[screen] ??
          (screen === "home"
            ? "Home"
            : screen === "onboarding"
              ? "Personal Onboarding"
              : screen === "assistant"
                ? "HaqMera Assistant"
                : "Welcome to")}
      </Label>
      <Label translateContent={false} style={{ fontSize: 21 }}>
        {profile.fullName}
      </Label>
      <Label style={{ fontSize: 20 }}>Screen overview</Label>
      <Label translateContent={false} style={{ fontSize: 19 }}>{monthTitle(month, locale)}</Label>
      <Label translateContent={false} style={{ fontSize: 22 }}>
        {rupeeLabel(`${money(totals.paid)} / ${money(totals.agreed)}`, locale)}
      </Label>
      <Tap
        label="Standard view"
        onPress={() => setPreferences((v) => ({ ...v, reader: false }))}
        style={p.readerButton}
      >
        <Label style={{ fontSize: 19 }}>Standard view</Label>
      </Tap>
      <Tap
        label="Edit Profile"
        onPress={() => onAction("profile")}
        style={p.readerButton}
      >
        <Label style={{ fontSize: 19 }}>Edit Profile</Label>
      </Tap>
      {(
        [
          { screen: "home", title: "Home" },
          { screen: "diary", title: "HaqDiary" },
          { screen: "rights", title: "Worker Rights & Employment" },
          { screen: "cases", title: "My Cases" },
          { screen: "maps", title: "HaqMera Maps" },
          { screen: "settings", title: "Profile & Settings" },
          { screen: "assistant", title: "HaqMera Assistant" },
        ] as const
      ).map((item) => (
        <Tap
          key={item.screen}
          label={item.title}
          onPress={() => onNavigate(item.screen)}
          style={p.readerButton}
        >
          <Label style={{ fontSize: 19 }}>{item.title}</Label>
        </Tap>
      ))}
    </View>
  );
}
const p = StyleSheet.create({
  caseRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    borderTopWidth: 0.6,
    borderColor: "#e5ded8",
    paddingHorizontal: 2,
  },
  caseStatus: {
    fontFamily: bold,
    fontSize: 8,
    lineHeight: 10,
    borderRadius: 7,
    paddingVertical: 4,
    paddingHorizontal: 3,
    width: 65,
    textAlign: "center",
    overflow: "hidden",
  },
  caseRef: { fontFamily: bold, fontSize: 8.5, width: 90 },
  caseTitle: { fontFamily: bold, fontSize: 9.7, flex: 1 },
  filter: { minWidth: 48, minHeight: 48, justifyContent: "center", paddingHorizontal: 8, borderRadius: 10, backgroundColor: "#eef5e3" },
  filterOn: { backgroundColor: "#087b31" },
  progressReference: {
    fontFamily: bold,
    fontSize: 9,
    backgroundColor: "#eaf5d8",
    paddingHorizontal: 7,
    paddingVertical: 4,
    borderRadius: 10,
    overflow: "hidden",
  },
  timeline: { flexDirection: "row", marginTop: 10 },
  connector: { position: "absolute", height: 3, width: "100%", top: 10 },
  milestone: {
    height: 22,
    width: 22,
    borderRadius: 12,
    borderWidth: 2,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "white",
    boxShadow: "0px 1px 3px #55634a30",
  },
  milestoneLabel: { fontSize: 8.7, fontFamily: bold, textAlign: "center", marginTop: 5 },
  notRecorded: { fontSize: 7.5, color: "#7a807a", textAlign: "center" },
  mapCaption: {
    position: "absolute",
    bottom: 7,
    left: 5,
    padding: 4,
    borderRadius: 8,
    backgroundColor: "#ffffffdc",
  },
  mapMessage: { position: "absolute", left: 8, right: 8, padding: 5, borderRadius: 8, backgroundColor: "#ffffffd9" },
  districtPill: {
    position: "absolute",
    top: 8,
    left: 8,
    maxWidth: "88%",
    minHeight: 48,
    flexDirection: "row",
    alignItems: "center",
    gap: 3,
    paddingHorizontal: 7,
    paddingVertical: 4,
    borderRadius: 12,
    backgroundColor: "#ffffffeb",
    boxShadow: "0px 1px 3px #55452d30",
  },
  officeName: { minHeight: 48, justifyContent: "center" },
  mapDetail: { flexDirection: "row", alignItems: "center", gap: 4 },
  mapDetailText: { fontSize: 8.3, flex: 1 },
  viewMap: {
    minHeight: 48,
    borderRadius: 16,
    backgroundColor: "#ddf4ca",
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
  },
  mapButton: {
    flex: 1,
    minHeight: 48,
    backgroundColor: "#fffcf8",
    borderRadius: 20,
    borderWidth: 1,
    borderColor: "white",
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 6,
    boxShadow: "0px 3px 4px #65482d20",
  },
  mapButtonText: { fontFamily: bold, fontSize: 11 },
  directions: {
    position: "absolute",
    left: 13,
    right: 13,
    backgroundColor: "#087b31",
    borderRadius: 23,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 12,
    boxShadow: "0px 3px 4px #65482d20",
  },
  sheetRoot: { flex: 1, justifyContent: "flex-end", backgroundColor: "#0b1f1259", padding: 10 },
  sheet: { maxHeight: "86%", borderRadius: 22, padding: 14, overflow: "hidden", boxShadow: "0px -3px 16px #19361c55" },
  back: {
    position: "absolute",
    zIndex: 1,
    left: 17,
    width: 48,
    height: 48,
    borderRadius: 24,
    backgroundColor: "#fffdfb",
    alignItems: "center",
    justifyContent: "center",
    boxShadow: "0px 2px 4px #68533822",
  },
  notification: {
    position: "absolute",
    zIndex: 1,
    right: 16,
    width: 48,
    height: 48,
    borderRadius: 24,
    backgroundColor: "#fffdfb",
    alignItems: "center",
    justifyContent: "center",
    boxShadow: "0px 2px 4px #68533822",
  },
  notificationDot: {
    position: "absolute",
    top: 0,
    right: 1,
    width: 6,
    height: 6,
    borderRadius: 4,
    backgroundColor: "#ff931d",
  },
  caseHeaderButton: { width: 54, height: 54, borderRadius: 27 },
  pageTitle: { fontFamily: bold, letterSpacing: -0.8, flex: 1 },
  pageSubtitle: {
    fontSize: 10.1,
    lineHeight: 13,
    color: "#343b37",
    marginTop: 5,
  },
  card: {
    borderRadius: 17,
    borderWidth: 0.9,
    borderColor: "white",
    backgroundColor: "#ffffffb5",
    boxShadow: "0px 3px 5px #65482d20",
  },
  row: {
    position: "absolute",
    left: 13,
    right: 13,
    flexDirection: "row",
    gap: 6,
  },
  tool: {
    flex: 1,
    minWidth: 0,
    minHeight: 54,
    borderWidth: 0.9,
    borderColor: "white",
    borderRadius: 16,
    alignItems: "center",
    justifyContent: "center",
    gap: 4,
    paddingHorizontal: 5,
    paddingVertical: 6,
    boxShadow: "0px 3px 5px #65482d18",
  },
  toolLabel: {
    width: "100%",
    fontFamily: bold,
    fontSize: 11,
    textAlign: "center",
    letterSpacing: -0.3,
  },
  summary: {
    position: "absolute",
    left: 14,
    right: 14,
    flexDirection: "row",
    alignItems: "center",
    padding: 7,
    gap: 5,
  },
  summaryColumn: { flex: 1, alignItems: "center", gap: 5 },
  summaryLabel: { fontFamily: bold, fontSize: 8.5 },
  summaryBig: {
    fontFamily: bold,
    fontSize: 14,
    color: "#101810",
    letterSpacing: -0.4,
  },
  summaryValue: {
    fontFamily: bold,
    fontSize: 10.8,
    borderRadius: 8,
    paddingVertical: 5,
    paddingHorizontal: 5,
  },
  shortfall: {
    backgroundColor: "#ffe6e2",
    borderRadius: 9,
    paddingVertical: 4,
  },
  inline: { flexDirection: "row", alignItems: "center", gap: 4 },
  sectionTitle: { fontFamily: bold, fontSize: 13, letterSpacing: -0.5 },
  viewAll: { fontFamily: bold, fontSize: 10, color: "#0b5424" },
  recordRow: {
    flex: 1,
    flexDirection: "row",
    alignItems: "center",
    borderTopWidth: 0.5,
    borderColor: "#e9e0d9",
    gap: 8,
  },
  dateChip: {
    backgroundColor: "#eaf2d7",
    borderRadius: 7,
    minWidth: 43,
    alignItems: "center",
    paddingVertical: 1,
  },
  day: { fontFamily: bold, fontSize: 11 },
  monthTiny: { fontFamily: bold, fontSize: 7 },
  workLabel: { fontFamily: bold, fontSize: 10, flex: 1 },
  recordPaid: { fontSize: 9.5, flex: 1.3 },
  recordStatus: {
    width: 15,
    height: 15,
    borderRadius: 8,
    alignItems: "center",
    justifyContent: "center",
  },
  small: { fontSize: 11, lineHeight: 16 },
  miniAssistant: {
    padding: 12,
    gap: 7,
    borderRadius: 22,
    borderWidth: 1.2,
    borderColor: "white",
    overflow: "hidden",
    boxShadow: "0px 4px 6px #65482d25",
  },
  miniPortrait: {
    width: 68,
    height: 68,
    borderRadius: 44,
    borderWidth: 1.5,
    borderColor: "#239730",
  },
  liveDot: { width: 6, height: 6, borderRadius: 4, backgroundColor: "#37bf13" },
  assistantName: { fontFamily: bold, fontSize: 8.5 },
  assistantTitle: {
    fontFamily: bold,
    fontSize: 15,
    letterSpacing: -0.5,
    marginTop: 4,
  },
  assistantSubtitle: {
    fontSize: 9.4,
    color: "#62675e",
    lineHeight: 13,
    marginTop: 3,
  },
  miniMic: {
    height: 47,
    width: 47,
    borderRadius: 25,
    borderWidth: 2,
    borderColor: "white",
    backgroundColor: "#06942d",
    alignItems: "center",
    justifyContent: "center",
    boxShadow: "0px 0px 5px #9adc4d",
  },
  topic: {
    width: 178.5,
    borderRadius: 16,
    borderWidth: 1.2,
    borderColor: "white",
    boxShadow: "0px 3px 5px #65482d1a",
    flexDirection: "row",
    alignItems: "center",
    gap: 7,
    paddingHorizontal: 7,
  },
  topicIcon: {
    height: 37,
    width: 35,
    borderRadius: 12,
    alignItems: "center",
    justifyContent: "center",
  },
  topicTitle: { fontFamily: bold, fontSize: 11.5, letterSpacing: -0.35 },
  topicBody: { fontSize: 9, lineHeight: 12, color: "#313a34", marginTop: 3 },
  exampleBadge: {
    backgroundColor: "#e7f2d9",
    borderRadius: 8,
    fontSize: 8,
    padding: 4,
    alignSelf: "flex-start",
    marginTop: 5,
  },
  profileCard: {
    position: "absolute",
    left: 12,
    right: 12,
    borderRadius: 18,
    overflow: "hidden",
    borderWidth: 1,
    borderColor: "white",
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 15,
    gap: 12,
    boxShadow: "0px 3px 4px #65482d20",
  },
  profileAvatar: {
    height: 53,
    width: 53,
    borderRadius: 29,
    borderWidth: 1,
    borderColor: "white",
  },
  editProfile: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    paddingHorizontal: 10,
    paddingVertical: 9,
    minHeight: 48,
    borderRadius: 18,
    backgroundColor: "#e5f9d6",
  },
  settingsRow: {
    borderRadius: 13,
    borderWidth: 0.8,
    borderColor: "#e1e0df",
    backgroundColor: "#ffffffcf",
    paddingHorizontal: 10,
    flexDirection: "row",
    alignItems: "center",
    boxShadow: "0px 1px 3px #655b4420",
  },
  settingIcon: {
    width: 33,
    height: 31,
    borderRadius: 10,
    alignItems: "center",
    justifyContent: "center",
  },
  settingTitle: { fontFamily: bold, fontSize: 10.6, letterSpacing: -0.25 },
  settingDescription: {
    fontSize: 8.7,
    lineHeight: 11,
    color: "#3d4540",
    marginTop: 3,
  },
  logout: {
    position: "absolute",
    left: 13,
    right: 13,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 12,
    borderWidth: 1,
    borderColor: "#ed2920",
    borderRadius: 13,
    backgroundColor: "#fff6f3",
  },
  readerButton: {
    padding: 14,
    borderWidth: 1,
    borderColor: "#b8c8af",
    borderRadius: 12,
    backgroundColor: "white",
  },
});

const d = StyleSheet.create({
  summary: { position: "relative", left: 0, right: 0, flexDirection: "row", alignItems: "center", padding: 7, gap: 5, minHeight: 64 },
  recordRow: { flexDirection: "row", alignItems: "center", gap: 8, minHeight: 34, borderTopWidth: 0.5, borderColor: "#e9e0d9", paddingVertical: 3 },
  recordText: { flex: 1 },
  track: { width: 30, height: 17, borderRadius: 9, backgroundColor: "#d5d5d3", padding: 2, justifyContent: "center" },
  trackOn: { backgroundColor: "#0b8a35" },
  knob: { width: 13, height: 13, borderRadius: 7, backgroundColor: "white", boxShadow: "0px 1px 2px #00000033" },
});
