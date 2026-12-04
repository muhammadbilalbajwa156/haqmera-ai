// The owner-approved Home and Personal Onboarding screens (design commit 54af53d), bound to live API data.
import React, { useCallback, useEffect, useRef, useState } from "react";
import { Image, Platform, Pressable, ScrollView, StyleSheet, View } from "react-native";
import { LinearGradient } from "expo-linear-gradient";
import {
  getAlerts,
  getAnalysis,
  getCaseUpdates,
  getRecentDiary,
  getRecentWages,
  type Answer,
  type Consent,
  type Consents,
  type Greeting,
  type OnboardingStep,
  type OnboardingTurn,
} from "./api/shell";
import { listTerms, type Terms } from "./api/money";
import { caseIssueKey, occupationLabel, placeLabel } from "./copy";
import { formatDate, formatNumber, isolateNumber as ltr, rupeeLabel, translate, useLocale, type Locale } from "./locale";
import { amount, localToday, normalizeDigits, validDate, type Screen } from "./model";
import type { PageAction } from "./pages";
import {
  ShellButton,
  ShellCard,
  ShellError,
  ShellInput,
  ShellTitle,
  SpeechButton,
  useAutomaticVoiceReplies,
} from "./screens";
import {
  ConversationAlternative,
  ConversationBubble,
  ConversationMic,
  useOnboardingVoice,
  speak,
  type ConversationReply,
  type ConversationResult,
  type OnboardingRecording,
} from "./onboardingVoice";
import { Icon, Label, Tap, type IconName } from "./ui";
import { useRemote, useWorkspace } from "./workspace";

const ink = "#032d1d";
const lime = "#cdff36";
const orange = "#ff623f";
const medium = "Inter_500Medium";
const semibold = "Inter_600SemiBold";
const bold = "Inter_700Bold";
const artwork = {
  workers: require("./assets/workers.png"),
  avatar: require("./assets/avatar.png"),
  calendar: require("./assets/calendar.png"),
};
const webOnly = (hidden: boolean) =>
  Platform.OS === "web" ? ({ inert: hidden, "aria-hidden": hidden } as object) : {};

function Waves({ footer = false, compact = false }: { footer?: boolean; compact?: boolean }) {
  return (
    <View
      pointerEvents="none"
      style={[s.waves, footer ? s.footerWaves : s.heroWaves, compact && { height: 28 }]}
    >
      <LinearGradient
        colors={["#f5a967", "#ffd6ae"]}
        start={{ x: 0, y: 0 }}
        end={{ x: 1, y: 1 }}
        style={[s.wave, footer ? s.footerOrange : s.heroOrange]}
      />
      <LinearGradient
        colors={["#b7d39a", "#087132"]}
        start={{ x: 0, y: 0 }}
        end={{ x: 1, y: 0.7 }}
        style={[s.wave, footer ? s.footerGreen : s.heroGreen]}
      />
      {!footer && <View style={[s.wave, s.heroPale]} />}
    </View>
  );
}
export function Background({ home }: { home: boolean }) {
  return (
    <View pointerEvents="none" style={StyleSheet.absoluteFill}>
      <LinearGradient colors={["#fbf5ef", "#faf7f3", "#f8f4ee"]} style={StyleSheet.absoluteFill} />
      <LinearGradient
        colors={["#c8e6f2", "#dbe8e980", "#fbf6f000"]}
        start={{ x: 1, y: 0 }}
        end={{ x: 0.2, y: 1 }}
        style={s.sky}
      />
      <LinearGradient
        colors={["#fff2e240", "#fff9e920", "#fcf7f100"]}
        start={{ x: 0, y: 0 }}
        end={{ x: 1, y: 1 }}
        style={[s.sun, home && { height: 220 }]}
      />
      <LinearGradient colors={["#faf6f000", "#faf6f0"]} style={s.sky} />
      <View style={home ? { marginTop: -49 } : undefined}>
        <Waves compact={home} />
      </View>
      {!home && <Waves footer />}
    </View>
  );
}

/** A bottom sheet drawn inside the fixed 390-point canvas; the screen behind it leaves the accessibility tree. */
function Sheet({
  title,
  onClose,
  children,
  height,
  scrollToStart,
  footer,
}: {
  title: string;
  onClose: () => void;
  children: React.ReactNode;
  height: number;
  scrollToStart?: object | false;
  footer?: React.ReactNode;
}) {
  const { locale } = useLocale();
  const scroll = useRef<React.ComponentRef<typeof ScrollView>>(null);
  useEffect(() => {
    if (scrollToStart) scroll.current?.scrollTo({ y: 0, animated: false });
  }, [scrollToStart]);
  return (
    <View style={{ position: "absolute", top: 0, left: 0, right: 0, height, zIndex: 20 }}>
      <Pressable
        accessibilityLabel={translate("Close dialog", locale)}
        accessibilityRole="button"
        onPress={onClose}
        style={[StyleSheet.absoluteFill, { backgroundColor: "#032d1d66" }]}
      />
      <View
        accessibilityViewIsModal
        {...(Platform.OS === "web" ? { role: "dialog", "aria-modal": true } : {})}
        style={[s.sheet, { maxHeight: height * 0.86 }]}
      >
        <View style={[s.sheetHeader, locale !== "en" && { flexDirection: "row-reverse" }]}>
          <Label accessibilityRole="header" style={s.sheetTitle}>
            {title}
          </Label>
          <Tap label="Close" onPress={onClose} style={s.sheetClose}>
            <Icon name="close" size={20} />
          </Tap>
        </View>
        <ScrollView ref={scroll} keyboardShouldPersistTaps="handled" style={{ flexShrink: 1 }} contentContainerStyle={s.sheetContent}>
          {children}
        </ScrollView>
        {footer}
      </View>
    </View>
  );
}

// ------------------------------------------------------------------ onboarding

export const onboardingSteps: Record<Exclude<OnboardingStep, "review">, string> = {
  language: "Language",
  name: "Full Name",
  occupation: "Occupation",
  province: "Province",
  district: "District",
  employment_type: "Employment type",
  start_date: "Start date (YYYY-MM-DD)",
  wage: "Wage amount (PKR)",
  hours: "Working Hours",
  payment_schedule: "Payment Schedule",
  weekly_holidays: "Weekly days off",
  employer: "Employer",
};
type Step = Exclude<OnboardingStep, "review">;
// The backend summary is keyed by its localized field labels (Urdu, Roman Urdu, Shahmukhi, English).
const summaryLabels: Record<Step, string[]> = {
  language: ["زبان", "Zaban", "بولی", "Language"],
  name: ["نام", "Naam", "ناں", "Name"],
  occupation: ["کام", "Kaam", "کم", "Work"],
  province: ["صوبہ", "Soobah", "Province"],
  district: ["ضلع", "Zila", "District"],
  employment_type: ["کام یا اجرت کی قسم", "Kaam ya ujrat ki qisam", "کم یا مزدوری دی قسم", "Work or pay type"],
  start_date: ["کام شروع کرنے کی تاریخ", "Kaam shuru karne ki tareekh", "کم شروع کرن دی تاریخ", "Work start date"],
  wage: ["طے شدہ اجرت", "Tay shuda ujrat", "طے شدہ مزدوری", "Agreed pay"],
  hours: ["روزانہ کام کے گھنٹے", "Rozana kaam ke ghantay", "روز دے کم دے گھنٹے", "Hours per day"],
  payment_schedule: ["ادائیگی کا شیڈول", "Adaigi ka schedule", "ادائیگی دا شیڈول", "Pay schedule"],
  weekly_holidays: ["ہفتہ وار چھٹی", "Hafta-war chutti", "ہفتے دی چھٹی", "Weekly day off"],
  employer: ["آجر", "Aajir", "کم دین والا", "Employer"],
};
function summaryValues(summary: Record<string, unknown>) {
  const values: Partial<Record<Step, string>> = {};
  for (const [label, value] of Object.entries(summary)) {
    const step = (Object.keys(summaryLabels) as Step[]).find((key) =>
      summaryLabels[key].includes(label),
    );
    if (step) values[step] = displayAnswer(value);
  }
  return values;
}
const consentLabels: Record<Consent, string> = {
  store_profile_details: "Allow storing profile details",
  store_employment_details: "Allow storing employment details",
  store_wage_records: "Allow storing wage records",
  store_conversation_history: "Allow storing conversation history",
};
const initialConsents: Consents = {
  store_profile_details: false,
  store_employment_details: false,
  store_wage_records: false,
  store_conversation_history: false,
};
const periods = ["daily", "weekly", "monthly"] as const;
function displayAnswer(value: unknown): string {
  if (Array.isArray(value)) return value.map(displayAnswer).join(", ");
  if (value && typeof value === "object") return Object.values(value).map(displayAnswer).join(" ");
  return value == null ? "" : String(value);
}

const profileFields: { label: string; icon: IconName; step: Step }[] = [
  { label: "Full Name", icon: "account-outline", step: "name" },
  { label: "Occupation", icon: "briefcase-outline", step: "occupation" },
  { label: "Location", icon: "map-marker-outline", step: "district" },
  { label: "Daily Wage", icon: "database-outline", step: "wage" },
  { label: "Working Hours", icon: "clock-outline", step: "hours" },
  { label: "Payment Schedule", icon: "calendar-month-outline", step: "payment_schedule" },
];

const reviewConsent = "May I save your profile and employment details? Say yes to give permission, or tell me what to change.";

function reviewLines(turn: OnboardingTurn) {
  return [
    turn.acknowledgement ?? "",
    turn.error ?? "",
    ...Object.entries(turn.summary).map(([key, value]) => `${key}. ${displayAnswer(value)}.`),
    translate(reviewConsent, turn.localisation.language),
  ].filter(Boolean);
}

export function onboardingReply(turn: OnboardingTurn, useExactText = false): ConversationReply {
  const locale = turn.localisation.language;
  if (turn.status === "awaiting_confirmation") return { text: reviewLines(turn).join(" "), locale };
  return {
    text: turn.speak_text || [turn.acknowledgement, turn.error, turn.question].filter(Boolean).join(" "),
    locale,
    source: useExactText ? undefined : "onboarding_question",
  };
}

type SheetMode = { kind: "question" } | { kind: "edit"; step: Step } | { kind: "list" };

export function Onboarding({
  turn,
  generation,
  languageReset,
  voiceSelection,
  greeting,
  issue,
  busy,
  height,
  viewportHeight,
  scrollToTop,
  onBack,
  onAnswer,
  onRecording,
  onConfirm,
}: {
  turn: OnboardingTurn;
  generation: number;
  languageReset: number;
  voiceSelection: boolean;
  greeting?: Greeting;
  issue: string;
  busy: boolean;
  height: number;
  viewportHeight: number;
  scrollToTop: () => void;
  onBack: () => void;
  onAnswer: (answer: Answer) => Promise<OnboardingTurn | undefined>;
  onRecording: (recording: OnboardingRecording, signal: AbortSignal) => Promise<ConversationResult>;
  onConfirm: (approved: boolean, consents: Consents) => void;
}) {
  const { locale } = useLocale();
  const urdu = locale !== "en";
  const autoSpeak = useAutomaticVoiceReplies();
  const conversation = useOnboardingVoice({ autoSpeak, onRecording });
  useEffect(() => { conversation.stop(); }, [conversation.stop, languageReset]);
  const review = turn.status === "awaiting_confirmation";
  const spokenPrompt = onboardingReply(turn);
  const voiceLines = review ? reviewLines(turn)
    : turn.error ? [turn.speak_text || turn.error]
    : [turn.acknowledgement ?? "", translate(turn.question, locale)];
  const [mode, setMode] = useState<SheetMode | undefined>(() =>
    voiceSelection && turn.step === "language" ? { kind: "question" } : undefined,
  );
  const sheetOpen = !!mode;
  useEffect(() => { if (sheetOpen) scrollToTop(); }, [sheetOpen, scrollToTop]);
  const [manual, setManual] = useState(false);
  function closeSheet() {
    fieldSpeech.current?.abort();
    conversation.stop();
    conversation.clearFeedback();
    setMode(undefined);
    setManual(false);
  }
  function talk() {
    setManual(false);
    setMode({ kind: "question" });
    if (conversation.available && !busy) void conversation.start(spokenPrompt);
  }
  const seen = useRef(generation);
  useEffect(() => {
    if (seen.current === generation) return;
    seen.current = generation;
    setMode((current) => current?.kind === "edit" ? undefined : current);
  }, [generation]);

  const values = summaryValues(turn.summary);
  const fieldValue = (step: Step) => {
    if (step === "district")
      return [values.district, values.province].filter((place): place is string => !!place)
        .map(place => placeLabel(place, locale)).join(urdu ? "، " : ", ") || undefined;
    if (step === "hours" && values.hours)
      return translate(`${values.hours} hours / day`, locale);
    if (step === "occupation" && values.occupation) return occupationLabel(values.occupation, locale);
    if (step === "payment_schedule" && values.payment_schedule) return translate(values.payment_schedule, locale);
    if (step === "wage" && values.wage) return translate(values.wage, locale);
    return values[step];
  };
  const fieldSpeech = useRef<AbortController | null>(null);
  useEffect(() => () => fieldSpeech.current?.abort(), []);
  function saySaved(step: Step) {
    const value = fieldValue(step);
    fieldSpeech.current?.abort();
    fieldSpeech.current = null;
    if (!value || !autoSpeak) return;
    conversation.stop();
    const label = translate(onboardingSteps[step], locale);
    const text = {
      ur: `جی، آپ کا ${label} «${value}» محفوظ ہے۔ بدلنا ہو تو نیا جواب دیں، ورنہ بتائیں میں اور کیا مدد کروں۔`,
      pa: `جی، تہاڈا ${label} «${value}» محفوظ اے۔ بدلنا ہووے تے نواں جواب دیو، نہیں تے دسو میں ہور کی مدد کراں۔`,
      en: `Your ${label.toLowerCase()} is saved as ${value}. Give a new answer to change it, or tell me what else I can help with.`,
    }[locale];
    fieldSpeech.current = speak(text, locale);
  }
  function openField(step: Step) {
    saySaved(step);
    setManual(true);
    if (step === "district" && (turn.step === "province" || turn.step === "district") && !review)
      return setMode({ kind: "question" });
    if (step === turn.step && !review) return setMode({ kind: "question" });
    setMode({ kind: "edit", step });
  }
  const dots = Math.min(3, Math.floor((turn.answered / Math.max(1, turn.total)) * 4));
  const progress = `${formatNumber(turn.answered, locale)} / ${formatNumber(turn.total, locale)}`;
  const sheetTitle =
    mode?.kind === "list"
      ? "Edit Information"
      : mode?.kind === "edit"
        ? onboardingSteps[mode.step]
        : "Personal Onboarding";

  return (
    <View style={{ width: 390, height }}>
      <View style={StyleSheet.absoluteFill} {...webOnly(!!mode)}>
        <Background home={false} />
        <Image source={artwork.workers} style={s.onboardingHero} resizeMode="contain" />
        <View style={s.tourHeader}>
          <Tap label="Go back" onPress={onBack} style={s.back}>
            <Icon name={urdu ? "arrow-right" : "arrow-left"} size={21} color="#111" />
          </Tap>
          <View
            accessibilityLabel={translate("Onboarding progress", locale)}
            style={s.steps}
          >
            {[0, 1, 2, 3].map((i) => (
              <View
                key={i}
                style={[s.step, i < dots && s.doneStep, i === dots && s.activeStep]}
              />
            ))}
          </View>
          <View
            accessibilityLabel={`${translate("Onboarding progress", locale)} ${progress}`}
            style={s.skip}
          >
            <Label translateContent={false} style={s.skipLabel}>
              {ltr(progress)}
            </Label>
          </View>
        </View>

        <View style={s.onboardingIntro}>
          <View style={s.badge}>
            <View style={s.badgeIcon}>
              <Icon name="account" color="#eff6ce" size={19} />
            </View>
            <Label style={s.badgeLabel}>Personal Onboarding</Label>
          </View>
          <View style={s.profileHeading}>
            <Label
              accessibilityRole="header"
              style={[s.profileTitle, urdu && { fontSize: 21 }]}
              numberOfLines={1}
            >
              Set up your profile
            </Label>
            <View style={s.underlineOne} />
            <View style={s.underlineTwo} />
          </View>
          <Label style={[s.profileSubtitle, urdu && { width: 160, fontSize: 10.6 }]}>
            Tell us about your work so we can{"\n"}protect your rights and wages.
          </Label>
        </View>

        <Tap
          label={conversation.available ? "Talk" : "Type or choose instead"}
          onPress={talk}
          style={s.assistant}
        >
          <LinearGradient
            colors={["#ffffffb5", "#fcf7f1b8", "#fffaf7d9"]}
            start={{ x: 0.2, y: 0 }}
            end={{ x: 1, y: 1 }}
            style={StyleSheet.absoluteFill}
          />
          <View style={s.assistantPeach} />
          <Image source={artwork.avatar} style={s.assistantAvatar} />
          <View style={s.voiceBadge}>
            <Icon name="waveform" size={20} color="white" />
          </View>
          <View style={s.assistantCopy}>
            <View style={[s.assistantName, urdu && s.reverse]}>
              <View style={s.liveHalo}>
                <View style={s.liveDot} />
              </View>
              <Label style={s.assistantNameText}>HaqMera Assistant</Label>
            </View>
            <Label style={[s.assistantTitle, urdu && { fontSize: 15 }]} numberOfLines={1}>
              {conversation.available ? "Talk" : "Type or choose instead"}
            </Label>
            <Label style={s.assistantSubtitle}>Just talk and I’ll fill everything for you.</Label>
          </View>
          <View style={s.soundWave}>
            {[5, 10, 16, 23, 16, 11, 5].map((h, i) => (
              <View key={i} style={[s.soundBar, { height: h }]} />
            ))}
          </View>
          <View style={s.assistantMic}>
            <Icon name={conversation.available ? "microphone" : "keyboard-outline"} color="white" size={26} />
          </View>
        </Tap>

        <View style={s.divider}>
          <View style={s.rule} />
          <Label style={s.dividerText}>Or fill quickly</Label>
          <View style={s.rule} />
        </View>
        <View style={[s.fields, urdu && s.reverse]}>
          {profileFields.map((field) => {
            const value = fieldValue(field.step);
            return (
              <Tap
                key={field.step}
                label={`Edit ${field.label}`}
                onPress={() => openField(field.step)}
                style={[s.field, urdu && s.reverse]}
              >
                <View style={s.fieldIcon}>
                  <Icon name={field.icon} size={22} />
                </View>
                <View style={[s.fieldCopy, urdu && { marginLeft: 0, marginRight: 6 }]}>
                  <Label style={s.fieldLabel}>{field.label}</Label>
                  <Label
                    translateContent={!value}
                    numberOfLines={1}
                    style={[s.fieldValue, !value && { color: "#7a7f78", fontFamily: medium }]}
                  >
                    {value || "Add details"}
                  </Label>
                </View>
                <Icon name={urdu ? "chevron-left" : "chevron-right"} size={18} color="#202723" />
              </Tap>
            );
          })}
        </View>

        <View style={s.helpCard}>
          <LinearGradient
            colors={["#ffe3c5", "#fff0e3", "#ffe9df"]}
            start={{ x: 0, y: 1 }}
            end={{ x: 1, y: 0 }}
            style={StyleSheet.absoluteFill}
          />
          <Image source={artwork.calendar} style={s.calendarArt} resizeMode="contain" />
          <View style={s.helpSeparator} />
          <View style={[s.helpCopy, urdu && { right: 12, top: 9 }]}>
            <Label style={s.helpTitle}>Your details help us:</Label>
            <Label style={[s.helpText, urdu && { fontSize: 10 }]}>
              Track your wages, spot short payments,{"\n"}and get support if needed.
            </Label>
          </View>
        </View>
        <View style={[s.onboardingActions, urdu && s.reverse]}>
          <Tap label="Edit Information" onPress={() => setMode({ kind: "list" })} style={[s.editButton, urdu && s.reverse]}>
            <Icon name="pencil-outline" size={22} />
            <Label style={[s.editButtonLabel, urdu && { fontSize: 11 }]} numberOfLines={1}>
              Edit Information
            </Label>
          </Tap>
          <Tap
            label="Confirm & Continue"
            onPress={() => { setManual(false); setMode({ kind: "question" }); }}
            style={[s.continueButton, urdu && s.reverse]}
          >
            <LinearGradient
              colors={["#087d36", "#025323", "#00321b"]}
              start={{ x: 0.2, y: 0 }}
              end={{ x: 0.7, y: 1 }}
              style={StyleSheet.absoluteFill}
            />
            <Label style={[s.continueLabel, urdu && { fontSize: 11 }]} numberOfLines={1}>
              Confirm & Continue
            </Label>
            <Icon name={urdu ? "arrow-left" : "arrow-right"} size={21} color="white" />
          </Tap>
        </View>
      </View>
      {mode && (
        <Sheet title={sheetTitle} height={viewportHeight} onClose={closeSheet} scrollToStart={mode.kind === "question" && turn}
          footer={mode.kind === "question" && conversation.available && (
            <View style={s.sheetControls}>
              {!manual && <ConversationMic conversation={conversation} prompt={spokenPrompt} disabled={busy} />}
              <ConversationAlternative manual={manual} onPress={() => {
                conversation.stop();
                conversation.clearFeedback();
                setManual(!manual);
              }} />
            </View>
          )}
        >
          {mode.kind === "list" ? (
            (Object.keys(onboardingSteps) as Step[]).map((key) => (
              <ShellButton
                key={key}
                label={onboardingSteps[key]}
                disabled={busy}
                onPress={() => setMode({ kind: "edit", step: key })}
              />
            ))
          ) : (
            <>
              {mode.kind === "question" && (
                <ShellCard>
                  <Label
                    translateContent={false}
                    accessibilityLabel={`${translate("Onboarding progress", locale)} ${progress}`}
                    style={s.progressText}
                  >
                    {ltr(progress)}
                  </Label>
                  {greeting?.reason === "onboarding_required" && turn.answered === 0 && turn.step === "language" &&
                    (manual || !conversation.available) && (
                    <Label translateContent={false}>{greeting.text}</Label>
                  )}
                  {!!turn.heard && <ConversationBubble heard lines={[turn.heard]} />}
                  <ConversationBubble lines={conversation.available && !manual
                    ? voiceLines
                    : [turn.acknowledgement ?? "", translate(turn.question, locale)]}
                  />
                  {!!turn.error && (manual || !conversation.available) &&
                    <Label translateContent={false} accessibilityRole="alert" style={{ color: "#9d2019" }}>{turn.error}</Label>}
                  {!!issue && <ShellError label={issue} />}
                  {!!conversation.feedback && <ConversationBubble lines={[conversation.feedback]} />}
                </ShellCard>
              )}
              {(mode.kind === "edit" || manual || !conversation.available) && (
                <OnboardingForm
                  key={`${generation}:${mode.kind === "edit" ? mode.step : turn.step}`}
                  turn={turn}
                  editing={mode.kind === "edit" ? mode.step : undefined}
                  busy={busy}
                  issue={mode.kind === "edit" ? issue : ""}
                  onAnswer={(answer) => void onAnswer(answer)}
                  onConfirm={onConfirm}
                  onEditList={() => setMode({ kind: "list" })}
                  onCancelEdit={() => {
                    if (review) { setManual(true); setMode({ kind: "question" }); }
                    else closeSheet();
                  }}
                />
              )}
            </>
          )}
        </Sheet>
      )}
    </View>
  );
}

function OnboardingForm({
  turn,
  editing,
  issue,
  busy,
  onAnswer,
  onConfirm,
  onEditList,
  onCancelEdit,
}: {
  turn: OnboardingTurn;
  editing?: Step;
  issue: string;
  busy: boolean;
  onAnswer: (answer: Answer) => void;
  onConfirm: (approved: boolean, consents: Consents) => void;
  onEditList: () => void;
  onCancelEdit: () => void;
}) {
  const { locale } = useLocale();
  const [draft, setDraft] = useState("");
  const [period, setPeriod] = useState<(typeof periods)[number]>("daily");
  const [choices, setChoices] = useState<string[]>([]);
  const [consents, setConsents] = useState<Consents>(initialConsents);
  const [inputError, setInputError] = useState("");
  const review = turn.status === "awaiting_confirmation" && !editing;
  const step = editing ?? turn.step;
  const amountInput = step === "wage" && !editing;
  const dateInput = step === "start_date" && !editing;
  const editable = editing || ["text", "number", "date", "money"].includes(turn.input_kind);
  const options = editing ? [] : turn.options;
  const label = step !== "review" ? onboardingSteps[step] : "Answer";

  function submitDraft() {
    if (step === "review") return;
    setInputError("");
    const value = normalizeDigits(draft.trim());
    if (!value) return setInputError("Enter an answer.");
    if (dateInput && !validDate(value)) return setInputError("Enter a valid date (YYYY-MM-DD).");
    if (amountInput) {
      const normalized = amount(value);
      if (normalized === null || normalized <= 0 || normalized > 1000000000)
        return setInputError("Enter a valid wage in PKR.");
      onAnswer({ step, value: { amount: value, period } });
    } else if (turn.input_kind === "number" || dateInput) onAnswer({ step, value });
    else onAnswer({ step, text: value });
  }

  return (
    <ShellCard>
      {editing && <ShellTitle>{label}</ShellTitle>}
      {editing && !!turn.error && <ShellError label={turn.error} />}
      {Object.keys(turn.understood).length > 0 && (
        <Label accessibilityLiveRegion="polite">
          {translate("Understood", locale)} ·{" "}
          {Object.entries(turn.understood)
            .map(([field, value]) =>
              field === "occupation" && typeof value === "string"
                ? occupationLabel(value, locale)
                : displayAnswer(value),
            )
            .join(" · ")}
        </Label>
      )}
      {!!issue && <ShellError label={issue} />}
      {!review ? (
        <>
          {(!amountInput ? options : []).map((option) => (
            <ShellButton
              key={option.value}
              label={option.label}
              disabled={busy}
              selected={turn.input_kind === "multi_choice" ? choices.includes(option.value) : undefined}
              onPress={() => {
                setInputError("");
                if (turn.input_kind === "multi_choice") {
                  setChoices((old) =>
                    old.includes(option.value)
                      ? old.filter((value) => value !== option.value)
                      : [...old, option.value],
                  );
                } else onAnswer({ step, value: option.value });
              }}
            />
          ))}
          {turn.input_kind === "multi_choice" && !editing && (
            <ShellButton
              label="Save selected days"
              primary
              disabled={busy}
              onPress={() => onAnswer({ step, value: choices })}
            />
          )}
          {editable && (
            <>
              <ShellInput
                label={label}
                value={draft}
                onChangeText={setDraft}
                editable={!busy}
                maxLength={500}
                keyboardType={amountInput || turn.input_kind === "number" ? "decimal-pad" : "default"}
                onSubmitEditing={submitDraft}
              />
              {amountInput &&
                periods.map((value) => (
                  <ShellButton
                    key={value}
                    label={turn.options.find((option) => option.value === value)?.label ?? value}
                    onPress={() => setPeriod(value)}
                    selected={period === value}
                    disabled={busy}
                  />
                ))}
              {!!inputError && <ShellError label={inputError} />}
              <ShellButton label="Save answer" primary disabled={busy} onPress={submitDraft} />
            </>
          )}
          {turn.optional && !editing && (
            <ShellButton
              label="Skip question"
              disabled={busy}
              onPress={() => onAnswer({ step, skip: true })}
            />
          )}
          {editing && <ShellButton label="Cancel" disabled={busy} onPress={onCancelEdit} />}
        </>
      ) : (
        <>
          {Object.entries(turn.summary).map(([key, value]) => (
            <View key={key} style={s.summaryRow}>
              <Label translateContent={false} style={s.summaryKey}>
                {key}
              </Label>
              <Label translateContent={false} style={s.summaryValue}>
                {displayAnswer(value)}
              </Label>
            </View>
          ))}
          <ShellButton label="Edit Information" disabled={busy} onPress={onEditList} />
          <ShellButton
            label="Review from the name question"
            disabled={busy}
            onPress={() => onConfirm(false, {})}
          />
          <ShellTitle>Consent and privacy</ShellTitle>
          <Label>
            Profile and employment permission are required. The other choices are optional.
          </Label>
          {(Object.entries(consentLabels) as [Consent, string][]).map(([key, text]) => (
            <ShellButton
              key={key}
              label={text}
              selected={!!consents[key]}
              disabled={busy}
              onPress={() => setConsents((old) => ({ ...old, [key]: !old[key] }))}
            />
          ))}
          <ShellButton
            label="Confirm & Continue"
            primary
            disabled={busy || !consents.store_profile_details || !consents.store_employment_details}
            onPress={() => onConfirm(true, consents)}
          />
        </>
      )}
      {busy && <Label accessibilityLiveRegion="polite">Saving…</Label>}
    </ShellCard>
  );
}

// ------------------------------------------------------------------ dashboard

const tools: { label: string; icon: IconName; action: string }[] = [
  { label: "My rights", icon: "scale-balance", action: "rights" },
  { label: "Contract", icon: "file-document-outline", action: "contract" },
  { label: "Documents", icon: "folder-outline", action: "documents" },
  { label: "More", icon: "dots-grid", action: "more" },
];
const navigation: { label: string; icon: IconName; screen: Screen | "speak" }[] = [
  { label: "Home", icon: "home", screen: "home" },
  { label: "Diary", icon: "calendar-month-outline", screen: "diary" },
  { label: "Speak", icon: "microphone", screen: "speak" },
  { label: "Cases", icon: "clipboard-text-outline", screen: "cases" },
  { label: "Maps", icon: "map-marker-path", screen: "maps" },
  { label: "Profile", icon: "account-hard-hat-outline", screen: "settings" },
];
const caseStatuses: Record<string, string> = {
  open: "Open",
  awaiting_user: "Waiting for your action",
  waiting_authority: "Waiting for the authority",
  resolved: "Resolved",
  closed: "Closed",
  not_submitted: "Not submitted",
  submission_confirmed: "Submission confirmed",
  reference_received: "Reference received",
  under_review: "Under review",
};
const recordKinds: Record<string, string> = {
  work_day: "Work day",
  payment: "Payment",
  advance: "Advance",
  deduction: "Deduction",
  overtime: "Overtime",
  holiday: "Holiday",
  absence: "Absence",
  note: "Note",
};
const weekdays = ["sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday"];

function greetingPreview(text: string) {
  const first = text.match(/^.*?[.!?۔؟](?=\s|$)/u)?.[0] ?? text;
  if (first.length <= 90) return first;
  return first.slice(0, 86).replace(/\s+\S*$/u, "") + "…";
}
const rupees = (value: string | null | undefined, locale: Locale) => rupeeLabel(formatNumber(value, locale), locale);

/** Expected working days this month from the job's current terms; undefined when the terms do not say. */
function expectedWorkingDays(terms: Terms[] | undefined, month: string) {
  const current = terms?.find((item) => !item.effective_to) ?? terms?.[terms.length - 1];
  if (!current) return undefined;
  if (current.working_days_per_month) return current.working_days_per_month;
  const holidays = (current as Terms & { weekly_holidays?: string[] }).weekly_holidays;
  if (!holidays) return undefined;
  const [year, monthIndex] = month.split("-").map(Number) as [number, number];
  const total = new Date(Date.UTC(year, monthIndex, 0)).getUTCDate();
  let count = 0;
  for (let day = 1; day <= total; day++) {
    const weekday = weekdays[new Date(Date.UTC(year, monthIndex - 1, day)).getUTCDay()]!;
    if (!holidays.includes(weekday)) count++;
  }
  return count;
}

const alertCopy = {
  found: { en: "PATTERN DETECTED", ur: "اجرت کا انتباہ", pa: "مزدوری دی خبرداری" },
  idle: { en: "WAGE ALERTS", ur: "اجرت کے انتباہات", pa: "مزدوری دیاں خبرداریاں" },
};
function relativeTime(iso: string, locale: Locale) {
  const minutes = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 60000));
  if (!Number.isFinite(minutes)) return "";
  const [value, unit] =
    minutes < 60 ? [Math.max(1, minutes), "min"] : minutes < 1440 ? [Math.round(minutes / 60), "h"] : [Math.round(minutes / 1440), "d"];
  if (locale === "en") return `${value} ${unit === "min" ? "MIN" : unit === "h" ? "H" : value === 1 ? "DAY" : "DAYS"} AGO`;
  const word = unit === "min" ? "منٹ" : unit === "h" ? "گھنٹے" : "دن";
  return locale === "pa" ? `${formatNumber(value, locale)} ${word} پہلاں` : `${formatNumber(value, locale)} ${word} پہلے`;
}

export function Dashboard({
  greeting,
  greetingError,
  retryGreeting,
  refreshToken,
  canvasHeight,
  onOpen,
  onTool,
  onAction,
  onLanguage,
  onRead,
  allowed,
}: {
  greeting?: Greeting;
  greetingError: boolean;
  retryGreeting: () => void;
  refreshToken: number;
  canvasHeight: number;
  onOpen: (screen: Screen, id?: string) => void;
  onTool: (action: string, jobId?: string) => void;
  onAction: (action: PageAction) => void;
  onLanguage: () => void;
  onRead: (text: string) => void;
  allowed: boolean;
}) {
  const { locale } = useLocale();
  const urdu = locale !== "en";
  const { profile, preferenceValue, worker, jobs } = useWorkspace();
  const [today, setToday] = useState(localToday);
  const [jobId, selectJob] = useState<string>();
  const [more, setMore] = useState(false);
  const [expandedGreeting, setExpandedGreeting] = useState<string>();
  const greetingText = greeting?.text.trim() ?? "";
  const preview = greetingPreview(greetingText);
  const details = greetingText.startsWith(preview)
    ? greetingText.slice(preview.length).trimStart()
    : greetingText;
  const expanded = expandedGreeting === greetingText;
  const employment = jobId ?? jobs.data?.find((job) => job.is_primary)?.employment_id;

  const month = useRemote(
    useCallback(
      (signal: AbortSignal) => getAnalysis(today.slice(0, 7) + "-01", today, signal, jobId),
      [today, jobId],
    ),
  );
  const daily = useRemote(
    useCallback((signal: AbortSignal) => getAnalysis(today, today, signal, jobId), [today, jobId]),
  );
  const terms = useRemote(
    useCallback(
      (signal: AbortSignal) => (employment ? listTerms(employment, signal) : Promise.resolve([])),
      [employment],
    ),
  );
  const history = useRemote(getRecentDiary);
  const legacy = useRemote(getRecentWages);
  const linked = new Set(history.data?.map((item) => item.linked_wage_entry_id));
  const alerts = useRemote(useCallback((signal: AbortSignal) => getAlerts(signal, true), []), true, locale);
  const cases = useRemote(getCaseUpdates);

  function refresh() {
    setToday(localToday());
    month.refresh();
    daily.refresh();
    terms.refresh();
    history.refresh();
    legacy.refresh();
    alerts.refresh();
    cases.refresh();
  }
  const revision = useRef(refreshToken);
  useEffect(() => {
    if (revision.current !== refreshToken) {
      revision.current = refreshToken;
      refresh();
    }
  }, [refreshToken]);

  const date = (value: string) => formatDate(value, locale, { day: "numeric", month: "short" });
  const noon = new Date(today + "T12:00:00Z");
  const headerDate = locale === "en"
    ? `${formatDate(today, locale, { weekday: "short" }).toUpperCase()} · ${date(today).toUpperCase()}`
    : formatDate(today, locale, { weekday: "long", day: "numeric", month: "long" });
  const monthName = formatDate(today, locale, { month: "long" });
  const firstName = profile.fullName.trim().split(/\s+/)[0] || "Worker";
  const title = greeting ? preview : translate(`Salam, ${firstName}.`, locale);
  const longTitle = title.length > 18;

  const totals = month.data?.has_records ? month.data.totals : undefined;
  const owed = month.state === "ready" ? (totals?.outstanding_pkr ?? null) : undefined;
  const recorded = (month.data?.series ?? [])
    .filter((day) => day.period_start <= today)
    .filter((day) => (day as { days_worked?: number }).days_worked || Number(day.received_pkr) > 0)
    .sort((a, b) => a.period_start.localeCompare(b.period_start))
    .map((day) =>
      day.underpaid_days > 0 ? "under" : day.outstanding_pkr === null ? "unknown" : "paid",
    );
  const daysWorked = totals?.days_worked ?? (month.state === "ready" ? 0 : undefined);
  const expectedDays = expectedWorkingDays(terms.data, today.slice(0, 7));
  const daysInMonth = new Date(Date.UTC(noon.getUTCFullYear(), noon.getUTCMonth() + 1, 0)).getUTCDate();
  const slots = Math.min(31, Math.max(recorded.length, expectedDays ?? daysInMonth));
  const bars = [...recorded, ...Array(Math.max(0, slots - recorded.length)).fill("future")] as string[];
  // Native review: count recorded days even when there is no agreed monthly total.
  const dayCount =
    daysWorked == null && expectedDays == null ? "—" : locale === "en"
      ? `${daysWorked ?? "—"}${expectedDays == null ? "" : ` / ${expectedDays}`} ${(expectedDays ?? daysWorked) === 1 ? "DAY" : "DAYS"}`
      : expectedDays == null
        ? locale === "pa"
          ? `${ltr(formatNumber(daysWorked, locale))} دن کم کیتا`
          : `${ltr(formatNumber(daysWorked, locale))} دن کام کیا`
        : locale === "pa"
          ? `${ltr(formatNumber(expectedDays, locale))} وچوں ${ltr(formatNumber(daysWorked, locale))} دن`
          : `${ltr(formatNumber(expectedDays, locale))} میں سے ${ltr(formatNumber(daysWorked, locale))} دن`;
  const todayTotals = daily.data?.has_records ? daily.data.totals : undefined;
  const shortfall =
    todayTotals && todayTotals.expected_pkr != null
      ? Number(todayTotals.expected_pkr) - Number(todayTotals.received_pkr)
      : 0;
  const activeAlert = alerts.data?.[0];
  const quiet = !!preferenceValue?.quiet_mode;

  const tap = (action: string) => {
    if (action === "more") setMore(true);
    else if (action === "contract" || action === "documents") onAction(action);
    else onTool(action);
  };
  const lowerTop = Math.max(650, canvasHeight - 84);

  const briefing =
    greetingError ||
    (!!greeting &&
      (!!details ||
        (greeting.speak && !quiet) ||
        greeting.recommendations.some(({ action }) =>
          ["record_wage", "wage_check", "open_tour", "review_pending"].includes(action),
        )));

  return (
    <View style={{ width: 390, height: canvasHeight }}>
      <View style={StyleSheet.absoluteFill} {...webOnly(more)}>
        <ScrollView
          style={[StyleSheet.absoluteFill, { bottom: 78 }]}
          contentContainerStyle={{ paddingBottom: 14 }}
          showsVerticalScrollIndicator={false}
        >
          <View style={{ height: lowerTop }}>
            <Background home />
            <Image source={artwork.workers} style={s.dashboardHero} resizeMode="contain" />
            <View style={s.homeHeader}>
              <Tap label="Open profile" onPress={() => onOpen("settings")} style={s.profileButton}>
                <View style={s.smallAvatar}>
                  <Image source={artwork.avatar} style={s.smallAvatarArt} resizeMode="contain" />
                </View>
                {worker.state === "ready" && (
                  <View accessibilityLabel={translate("Online", locale)} style={s.avatarPresence} />
                )}
              </Tap>
              <View style={s.headerIdentity}>
                <Label translateContent={false} numberOfLines={1} style={s.date}>
                  {headerDate}
                </Label>
                <Label translateContent={false} numberOfLines={1} style={s.occupation}>
                  {[occupationLabel(profile.occupation, locale), placeLabel(profile.location.split(",")[0] ?? "", locale)]
                    .filter(Boolean)
                    .join(" · ") || "—"}
                </Label>
              </View>
              <Tap label="Change language" onPress={onLanguage} style={s.language}>
                <Label translateContent={false} style={s.urdu}>
                  {locale === "en" ? "EN" : locale === "pa" ? "پنجابی" : "اردو"}
                </Label>
                <Icon name="chevron-down" size={18} color="#111" />
              </Tap>
              <Tap label="Notifications" onPress={() => onOpen("notifications")} style={s.notification}>
                <Icon name="bell-outline" size={23} color="#111" />
                {!!activeAlert && <View style={s.notificationDot} />}
              </Tap>
            </View>
            <View style={[s.greeting, urdu && { right: 168, alignItems: "flex-end" }]}>
              <Label
                translateContent={false}
                numberOfLines={2}
                style={[
                  s.greetingTitle,
                  { maxWidth: urdu ? 220 : 205 },
                  longTitle && { fontSize: urdu ? 16 : 19, lineHeight: urdu ? 22 : 23 },
                ]}
              >
                {title}
              </Label>
              <View style={{ alignSelf: urdu ? "flex-end" : "flex-start" }}>
                <Label style={[s.owed, urdu && { fontSize: 13.5 }]}>
                  You’re owed{" "}
                  <Label translateContent={false} style={s.owedAmount}>
                    {owed === undefined ? "…" : urdu ? rupees(owed, locale) : `${rupees(owed, locale)}${owed === null ? "" : "."}`}
                  </Label>
                </Label>
                <View style={s.owedUnderline} />
              </View>
            </View>

            <View style={[s.monthCard, urdu && { paddingTop: 8 }]}>
              <LinearGradient
                colors={["#003923", "#002519", "#00271c"]}
                start={{ x: 0, y: 0 }}
                end={{ x: 1, y: 1 }}
                style={StyleSheet.absoluteFill}
              />
              <View style={[s.monthHeading, urdu && s.reverse]}>
                <Label translateContent={false} style={s.monthLabel}>
                  {locale === "en"
                    ? `Received in ${monthName}`
                    : locale === "pa"
                      ? `${monthName} وچ ملی مزدوری`
                      : `${monthName} میں وصول شدہ اجرت`}
                </Label>
                <Label translateContent={false} style={s.monthDays}>
                  {dayCount}
                </Label>
              </View>
              <View style={[s.monthTotal, urdu && s.reverse]}>
                <Label translateContent={false} style={s.received} accessibilityLabel={translate("Received this month", locale) + " " + formatNumber(totals?.received_pkr, locale)}>
                  {month.state === "loading" ? "…" : formatNumber(totals?.received_pkr, locale)}
                </Label>
                <Label translateContent={false} style={s.expectedTotal}>
                  {locale === "en"
                    ? `/ ${formatNumber(totals?.expected_pkr, locale)} PKR`
                    : `\u200f/ ${rupees(totals?.expected_pkr, locale)}`}
                </Label>
              </View>
              {month.state === "error" ? (
                <View style={[s.paymentBars, { alignItems: "center", gap: 10 }]}>
                  <Label style={[s.legendLabel, { flex: 1 }]}>Monthly wages unavailable.</Label>
                  <Tap label="Retry monthly wages" onPress={month.refresh} style={s.cardRetry}>
                    <Label style={s.cardRetryLabel}>Retry</Label>
                  </Tap>
                </View>
              ) : (
                <View
                  accessibilityLabel={translate("Daily wage chart", locale)}
                  style={[s.paymentBars, urdu && { marginTop: 4 }]}
                >
                  {bars.map((day, i) => (
                    <View
                      key={i}
                      style={[
                        s.paymentBar,
                        {
                          backgroundColor:
                            day === "paid" ? lime : day === "under" ? orange : day === "unknown" ? "#a7b8ad" : "#385347",
                          height: day === "future" ? 10 : day === "under" ? 19 : 24,
                        },
                      ]}
                    />
                  ))}
                </View>
              )}
              <View style={[s.legend, urdu && { marginTop: 4 }]}>
                {month.data && !month.data.has_records ? (
                  <Label style={s.legendLabel}>No wage records this month.</Label>
                ) : month.data?.status === "incomplete" ? (
                  <Label style={s.legendLabel}>Some totals need more work or pay details.</Label>
                ) : (
                  <>
                    <View style={[s.legendSwatch, { backgroundColor: lime }]} />
                    <Label style={s.legendLabel}>Paid in full</Label>
                    <View style={[s.legendSwatch, { backgroundColor: orange, marginLeft: 14 }]} />
                    <Label style={s.legendLabel}>Underpaid</Label>
                  </>
                )}
              </View>
              <View style={[s.monthRule, urdu && { marginTop: 6 }]} />
              <View style={[s.todayRow, urdu && s.reverse, urdu && { marginTop: 4 }]}>
                <View style={s.todayColumn}>
                  <Label style={s.todayLabel}>Today</Label>
                  <Label translateContent={false} style={[s.todayAmount, urdu && { textAlign: "right" }]}>
                    {daily.state === "loading" ? "…" : rupees(todayTotals?.received_pkr, locale)}
                  </Label>
                  {daily.state === "error" ? (
                    <Tap label="Retry today’s wages" onPress={daily.refresh}>
                      <Label style={[s.perDay, { textDecorationLine: "underline" }]}>Today’s wages unavailable.</Label>
                    </Tap>
                  ) : daily.data && !daily.data.has_records ? (
                    <Label numberOfLines={1} style={s.perDay}>No wage recorded yet.</Label>
                  ) : shortfall > 0 ? (
                    <Label translateContent={false} style={[s.shortfall, urdu && { textAlign: "right" }]}>
                      {ltr(`- ${formatNumber(shortfall, locale)}`)}
                    </Label>
                  ) : null}
                </View>
                <View style={[s.todaySeparator, urdu && { marginRight: 0, marginLeft: 29 }]} />
                <View style={s.expectedColumn}>
                  <Label style={s.todayLabel}>Expected</Label>
                  <Label translateContent={false} style={[s.todayAmount, urdu && { textAlign: "right" }]}>
                    {rupees(todayTotals?.expected_pkr ?? profileWage(jobs.data, employment), locale)}
                  </Label>
                  <Label style={s.perDay}>/ day</Label>
                </View>
              </View>
            </View>

            <Tap label="Speak to HaqMera" onPress={() => onOpen("assistant")} style={[s.speakCard, urdu && s.reverse]}>
              <LinearGradient
                colors={["#d9ff56", "#caff38", "#ccff49"]}
                start={{ x: 0, y: 0 }}
                end={{ x: 1, y: 1 }}
                style={StyleSheet.absoluteFill}
              />
              <View style={s.micCircle}>
                <Icon name="microphone" color={lime} size={28} />
              </View>
              <View style={s.speakCopy}>
                <Label style={[s.speakTitle, urdu && { fontSize: 14.5 }]} numberOfLines={1}>
                  Speak to HaqMera
                </Label>
                <Label style={s.speakQuote}>“Aaj 1,200 mile, 1,500 tay thay”</Label>
              </View>
              <Icon name={urdu ? "arrow-left" : "arrow-right"} size={21} color="#111" />
            </Tap>

            <View style={s.patternCard}>
              {activeAlert && (
                <View pointerEvents="none" style={s.sparkline}>
                  <LinearGradient colors={["#ffd1bd80", "#fffaf800"]} style={StyleSheet.absoluteFill} />
                  <View style={[s.sparkCurve, { left: 0, top: 13, transform: [{ rotate: "18deg" }] }]} />
                  <View style={[s.sparkCurve, { left: 20, top: 5, transform: [{ rotate: "-22deg" }] }]} />
                  <View style={[s.sparkCurve, { left: 40, top: 8, transform: [{ rotate: "25deg" }] }]} />
                </View>
              )}
              <View style={s.patternHeading}>
                <View style={[s.patternDot, !activeAlert && { backgroundColor: "#4c9a2a" }]} />
                <Label
                  translateContent={false}
                  style={[s.patternEyebrow, !activeAlert && { color: "#3f7d25" }, urdu && { fontSize: 9.5 }]}
                >
                  {activeAlert
                    ? `${alertCopy.found[locale]} · ${relativeTime(activeAlert.created_at, locale)}`
                    : alertCopy.idle[locale]}
                </Label>
              </View>
              {activeAlert ? (
                <Tap label="View alert" onPress={() => onOpen("notifications", activeAlert.alert_id)}>
                  <Label
                    translateContent={false}
                    numberOfLines={1}
                    style={[s.patternTitle, urdu && { fontSize: 16, marginTop: 3 }]}
                  >
                    {translate(activeAlert.title, locale)}
                  </Label>
                  <Label
                    translateContent={false}
                    numberOfLines={1}
                    style={[s.patternDescription, urdu && { fontSize: 11 }]}
                  >
                    {translate(activeAlert.message, locale)}
                  </Label>
                </Tap>
              ) : (
                <>
                  <Label numberOfLines={1} style={[s.patternTitle, urdu && { fontSize: 16, marginTop: 3 }]}>
                    {alerts.state === "loading"
                      ? "Loading…"
                      : alerts.state === "error"
                        ? "Alerts unavailable."
                        : "No active alerts."}
                  </Label>
                  {alerts.state === "error" ? (
                    <Tap label="Retry" onPress={alerts.refresh}>
                      <Label style={[s.patternDescription, { textDecorationLine: "underline" }]}>Retry</Label>
                    </Tap>
                  ) : (
                    <Label numberOfLines={1} style={[s.patternDescription, urdu && { fontSize: 11 }]}>
                      Underpayment patterns will appear here.
                    </Label>
                  )}
                </>
              )}
              <View style={[s.patternActions, urdu && { marginTop: 5 }]}>
                <Tap label="Prepare complaint" onPress={() => onOpen("complaints")} style={[s.complaintButton, urdu && s.reverse]}>
                  <Label style={s.complaintLabel}>Prepare complaint</Label>
                  <Icon name={urdu ? "arrow-left" : "arrow-right"} size={18} color="white" />
                </Tap>
                {activeAlert && !quiet && (
                  <Tap
                    label="Read underpayment alert aloud"
                    onPress={() => onRead(`${translate(activeAlert.title, locale)}. ${translate(activeAlert.message, locale)}`)}
                    style={s.listenButton}
                  >
                    <Icon name="volume-high" size={23} color="#080c08" />
                  </Tap>
                )}
              </View>
            </View>

            <View style={[s.quickActions, urdu && s.reverse]}>
              <Tap label="Record wage" onPress={() => onTool("record_wage", jobId)} style={s.quickButton}>
                <Icon name="receipt-text-outline" size={24} color="#090d09" />
                <Label style={s.quickLabel}>Record wage</Label>
              </Tap>
              <Tap label="Attendance" onPress={() => onTool("attendance")} style={s.quickButton}>
                <Icon name="calendar-blank-outline" size={24} color="#090d09" />
                <Label style={s.quickLabel}>Attendance</Label>
              </Tap>
            </View>
            <View style={[s.toolRow, urdu && s.reverse]}>
              {tools.map((tool, i) => (
                <Tap key={tool.label} label={tool.label} onPress={() => tap(tool.action)} style={s.tool}>
                  <Icon name={tool.icon} size={25} color={i === 0 ? "#df5d23" : "#090d09"} />
                  <Label style={s.toolLabel}>{tool.label}</Label>
                </Tap>
              ))}
            </View>
          </View>

          <View style={s.lower}>
            {briefing && (
              <View style={s.lowerCard}>
                <Label accessibilityRole="header" style={s.lowerTitle}>Today’s briefing</Label>
                {greetingError ? (
                  <ShellError label="Greeting unavailable." retry={retryGreeting} />
                ) : (
                  greeting && (
                    <>
                      {!!details && (
                        <Tap
                          label={expanded ? "Less greeting" : "More greeting"}
                          expanded={expanded}
                          onPress={() => setExpandedGreeting(expanded ? undefined : greetingText)}
                          style={s.greetingToggle}
                        >
                          <Label style={s.lowerLink}>{expanded ? "Less greeting" : "More greeting"}</Label>
                          <Icon name="chevron-down" size={15} />
                        </Tap>
                      )}
                      {expanded && <Label translateContent={false} style={s.lowerText}>{details}</Label>}
                      {greeting.speak && !quiet && (
                        <SpeechButton source="greeting" label={greeting.fallback_prompt || "Listen"} fallbackText={greeting.text} />
                      )}
                      {greeting.recommendations
                        .filter(({ action }) =>
                          ["record_wage", "wage_check", "open_tour", "review_pending"].includes(action),
                        )
                        .map(({ action, label }) => (
                          <ShellButton key={action} label={label} onPress={() => onTool(action, jobId)} />
                        ))}
                    </>
                  )
                )}
              </View>
            )}
            {worker.state === "error" && <ShellError label="Profile unavailable." retry={worker.refresh} />}
            {(jobs.data?.length ?? 0) > 1 && (
              <View style={s.lowerCard}>
                <Label accessibilityRole="header" style={s.lowerTitle}>Job</Label>
                <View style={s.chips}>
                  {jobs.data?.map((job) => {
                    const selected = jobId ? job.employment_id === jobId : job.is_primary;
                    return (
                      <Tap
                        key={job.employment_id}
                        label={occupationLabel(job.occupation ?? "", locale) || (job.is_primary ? "Primary job" : "Other job")}
                        selected={selected}
                        onPress={() => selectJob(job.employment_id)}
                        style={[s.chip, selected && s.chipSelected]}
                      >
                        <Label translateContent={false} style={[s.chipLabel, selected && { color: "white" }]}>
                          {occupationLabel(job.occupation ?? "", locale) ||
                            translate(job.is_primary ? "Primary job" : "Other job", locale)}
                        </Label>
                      </Tap>
                    );
                  })}
                </View>
              </View>
            )}
            <View style={s.lowerCard}>
              <View style={[s.lowerHeading, urdu && s.reverse]}>
                <Label accessibilityRole="header" style={[s.lowerTitle, { flex: 1 }]}>Recent activity</Label>
                <Tap label="View All" onPress={() => onTool("records")}>
                  <Label style={s.lowerLink}>View All</Label>
                </Tap>
              </View>
              {(history.state === "loading" || legacy.state === "loading") && (
                <Label accessibilityLiveRegion="polite" style={s.lowerText}>Loading…</Label>
              )}
              {history.state === "error" && (
                <ShellError label="Diary history unavailable." retry={history.refresh} />
              )}
              {legacy.state === "error" && (
                <ShellError label="Past wage history unavailable." retry={legacy.refresh} />
              )}
              {history.data?.length === 0 && legacy.data?.length === 0 && (
                <Label style={s.lowerText}>No recent activity.</Label>
              )}
              {history.data?.map((item) => {
                const when = item.payment_date ?? item.work_date;
                const value = item.amount_pkr == null ? null : (item.cash_received_pkr ?? item.amount_pkr);
                return (
                  <ActivityRow
                    key={item.record_id}
                    date={when}
                    kind={translate(recordKinds[item.kind] ?? "Diary entry", locale)}
                    amount={value}
                    label={[date(when), translate(recordKinds[item.kind] ?? "Diary entry", locale), value == null ? "" : rupees(value, locale)]
                      .filter(Boolean)
                      .join(" · ")}
                    onPress={() => onOpen("diary", item.record_id)}
                  />
                );
              })}
              {legacy.data
                ?.filter((item) => !linked.has(item.entry_id))
                .map((item) => (
                  <ActivityRow
                    key={item.entry_id}
                    date={item.work_date}
                    kind={translate("Past payment", locale)}
                    amount={item.amount_received_pkr}
                    label={`${date(item.work_date)} · ${translate("Past payment", locale)} · ${rupees(item.amount_received_pkr, locale)}`}
                    onPress={() => onOpen("diary", item.entry_id)}
                  />
                ))}
            </View>
            <View style={s.lowerCard}>
              <Label accessibilityRole="header" style={s.lowerTitle}>Case updates</Label>
              {cases.state === "loading" && (
                <Label accessibilityLiveRegion="polite" style={s.lowerText}>Loading…</Label>
              )}
              {cases.state === "error" && <ShellError retry={cases.refresh} />}
              {cases.data?.length === 0 && <Label style={s.lowerText}>No case updates.</Label>}
              {cases.data?.map((item) => (
                <Tap
                  key={item.case_id}
                  label={caseIssueKey(item.category)}
                  onPress={() => onOpen("cases", item.case_id)}
                  style={[s.activityRow, locale !== "en" && s.reverse]}
                >
                  <View style={s.caseIcon}>
                    <Icon name="folder-outline" size={20} color="#078122" />
                  </View>
                  <View style={{ flex: 1, gap: 2 }}>
                    <Label style={s.activityKind}>{caseIssueKey(item.category)}</Label>
                    <Label translateContent={false} style={s.lowerText}>
                      {date(item.updated_at)} · {translate(caseStatuses[item.internal_status] ?? "Unavailable", locale)}
                    </Label>
                    <Label style={[s.lowerText, { color: "#b5532a" }]}>
                      {caseStatuses[item.external_status] ?? "Unavailable"}
                    </Label>
                  </View>
                  <Icon name={locale === "en" ? "chevron-right" : "chevron-left"} size={18} />
                </Tap>
              ))}
            </View>
          </View>
        </ScrollView>

        <View style={[s.bottomNav, urdu && s.reverse, { top: canvasHeight - 78 }]}>
          <LinearGradient
            colors={["#00412c", "#00291d", "#00251a"]}
            start={{ x: 0, y: 0 }}
            end={{ x: 0.5, y: 1 }}
            style={StyleSheet.absoluteFill}
          />
          {navigation.map((item, i) => (
            <Tap
              key={item.label}
              label={item.label}
              selected={item.screen === "home"}
              style={i === 2 ? s.centralNav : s.navItem}
              onPress={() =>
                item.screen === "home"
                  ? undefined
                  : item.screen === "speak"
                    ? onOpen("assistant")
                    : onOpen(item.screen)
              }
            >
              {i === 2 ? (
                <View style={s.centralMic}>
                  <Icon name="microphone" size={31} color="#002b19" />
                </View>
              ) : (
                <>
                  <Icon name={item.icon} size={25} color={i === 0 ? lime : "#f5e584"} />
                  <Label style={s.navLabel} numberOfLines={1}>{item.label}</Label>
                  {i === 0 && <View style={s.navIndicator} />}
                </>
              )}
            </Tap>
          ))}
        </View>
      </View>
      {more && (
        <Sheet title="More" height={canvasHeight} onClose={() => setMore(false)}>
          {(
            [
              ["Work Records", "records", "file-document-outline"],
              ["Find Nearby Help", "help_centres", "map-marker-path"],
              ["App tour", "open_tour", "play-circle-outline"],
            ] as const
          ).map(([label, action, icon]) => (
            <ShellButton
              key={action}
              label={label}
              icon={icon}
              onPress={() => {
                setMore(false);
                onTool(action);
              }}
            />
          ))}
          <ShellButton
            label="Refresh dashboard"
            icon="refresh"
            onPress={() => {
              setMore(false);
              refresh();
            }}
          />
          {allowed && (
            <ShellButton
              label="Agent Observatory"
              icon="chart-box-outline"
              onPress={() => {
                setMore(false);
                onOpen("observatory");
              }}
            />
          )}
        </Sheet>
      )}
    </View>
  );
}

function profileWage(jobs: { employment_id: string; wage_amount_pkr: string | null; wage_period?: string | null }[] | undefined, id?: string) {
  // Only a daily agreed rate is an expected amount per day; other pay periods are not divided on the client.
  const job = jobs?.find((item) => item.employment_id === id);
  return job?.wage_period === "daily" ? job.wage_amount_pkr : null;
}

function ActivityRow({
  date,
  kind,
  amount: value,
  label,
  onPress,
}: {
  date: string;
  kind: string;
  amount: string | null;
  label: string;
  onPress: () => void;
}) {
  const { locale } = useLocale();
  return (
    <Tap label={label} onPress={onPress} style={[s.activityRow, locale !== "en" && s.reverse]}>
      <View style={s.dateBadge}>
        <Label translateContent={false} style={s.dateDay}>
          {formatDate(date, locale, { day: "numeric" })}
        </Label>
        <Label translateContent={false} style={s.dateMonth}>
          {formatDate(date, locale, { month: "short" })}
        </Label>
      </View>
      <Label translateContent={false} style={[s.activityKind, { flex: 1 }]}>
        {kind}
      </Label>
      {value != null && (
        <Label translateContent={false} style={s.activityAmount}>
          {rupees(value, locale)}
        </Label>
      )}
      <Icon name={locale === "en" ? "chevron-right" : "chevron-left"} size={18} />
    </Tap>
  );
}

const s = StyleSheet.create({
  reverse: { flexDirection: "row-reverse" },
  sky: { position: "absolute", top: 0, right: 0, width: 390, height: 230 },
  sun: { position: "absolute", top: 64, left: -40, width: 350, height: 145, borderRadius: 130, opacity: 0.75 },
  waves: { position: "absolute", left: 0, right: 0, overflow: "hidden" },
  heroWaves: { top: 153, height: 43 },
  footerWaves: { bottom: 0, height: 56 },
  wave: { position: "absolute", width: 440, height: 78, borderRadius: 200 },
  heroOrange: { left: 218, top: 29, transform: [{ rotate: "-21deg" }], borderTopWidth: 1, borderColor: "#ffffffde" },
  heroGreen: { left: 92, top: 25, transform: [{ rotate: "-10deg" }], borderTopWidth: 2, borderColor: "#fffdf4" },
  heroPale: { left: -124, top: 39, backgroundColor: "#fbf7f0", transform: [{ rotate: "4deg" }] },
  footerOrange: { left: -490, top: -280, width: 700, height: 700, borderRadius: 350, transform: [{ scaleY: 0.2 }] },
  footerGreen: { left: 160, top: -280, width: 700, height: 700, borderRadius: 350, transform: [{ scaleY: 0.2 }], opacity: 0.83 },
  sheet: {
    position: "absolute",
    left: 0,
    right: 0,
    bottom: 0,
    backgroundColor: "#fffbf4",
    borderTopLeftRadius: 24,
    borderTopRightRadius: 24,
    borderWidth: 0.8,
    borderColor: "#fff",
    boxShadow: "0px -6px 18px #3a2a1a26",
    overflow: "hidden",
  },
  sheetHeader: { flexDirection: "row", alignItems: "center", paddingHorizontal: 18, paddingTop: 14, paddingBottom: 6, gap: 10 },
  sheetTitle: { flex: 1, fontFamily: bold, fontSize: 20, letterSpacing: -0.7, color: ink },
  sheetClose: {
    width: 40,
    height: 40,
    borderRadius: 20,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "#eff3e4",
  },
  sheetContent: { paddingHorizontal: 16, paddingBottom: 12, gap: 12 },
  sheetControls: { paddingHorizontal: 16, paddingBottom: 10 },
  progressText: { fontFamily: semibold, fontSize: 12, color: "#5d6a5f" },
  summaryRow: { gap: 2, paddingVertical: 4, borderBottomWidth: 0.6, borderColor: "#ece6da" },
  summaryKey: { fontFamily: semibold, fontSize: 11.5, color: "#5d6a5f" },
  summaryValue: { fontFamily: semibold, fontSize: 14.5, color: ink },

  onboardingHero: { position: "absolute", right: -8, top: 35, width: 350, height: 173 },
  tourHeader: {
    position: "absolute",
    left: 14,
    right: 14,
    top: 13,
    height: 48,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  back: {
    width: 48,
    height: 48,
    borderRadius: 24,
    backgroundColor: "#ffffffec",
    borderWidth: 0.6,
    borderColor: "#e3dedb",
    alignItems: "center",
    justifyContent: "center",
    boxShadow: "0px 1px 2px #482b1618",
  },
  steps: { position: "absolute", left: 120, top: 20, flexDirection: "row", alignItems: "center", gap: 6 },
  step: { width: 25, height: 5.5, backgroundColor: "#bcc4c7", borderRadius: 5, opacity: 0.8 },
  doneStep: { backgroundColor: "#8fbf3f", opacity: 1 },
  activeStep: { width: 29, height: 7, borderWidth: 1.5, borderColor: "#062c13", backgroundColor: lime, opacity: 1 },
  skip: {
    width: 88,
    height: 28,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "#f8fcffed",
    borderRadius: 20,
    borderWidth: 0.65,
    borderColor: "#fff",
    boxShadow: "0px 2px 4px #49778625",
  },
  skipLabel: { fontFamily: bold, fontSize: 10.5, letterSpacing: -0.35, color: "#080a08" },
  onboardingIntro: { position: "absolute", left: 24, top: 60 },
  badge: {
    flexDirection: "row",
    alignItems: "center",
    alignSelf: "flex-start",
    backgroundColor: "#e8ead5dd",
    height: 22,
    paddingRight: 10,
    borderRadius: 13,
  },
  badgeIcon: {
    width: 22,
    height: 22,
    borderRadius: 11,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: ink,
    marginRight: 6,
  },
  badgeLabel: { fontFamily: bold, fontSize: 10.3, letterSpacing: -0.4 },
  profileHeading: { marginTop: 14, alignSelf: "flex-start" },
  profileTitle: { fontFamily: bold, fontSize: 23.5, letterSpacing: -1.15, lineHeight: 30 },
  underlineOne: {
    position: "absolute",
    bottom: -1,
    left: 31,
    width: 51,
    height: 2,
    backgroundColor: "#ff752c",
    borderRadius: 9,
    transform: [{ rotate: "-2deg" }],
  },
  underlineTwo: {
    position: "absolute",
    bottom: -1,
    left: 108,
    width: 81,
    height: 3,
    backgroundColor: "#ff752c",
    borderTopLeftRadius: 100,
    borderTopRightRadius: 100,
    transform: [{ rotate: "0.4deg" }],
  },
  profileSubtitle: { fontSize: 11.3, lineHeight: 14.5, color: "#566064", marginTop: 11, letterSpacing: -0.32 },
  assistant: {
    position: "absolute",
    top: 196,
    left: 19,
    width: 353,
    height: 108,
    overflow: "hidden",
    borderRadius: 20,
    borderWidth: 0.9,
    borderColor: "#fff",
    boxShadow: "0px 5px 9px #4432231b",
  },
  assistantPeach: {
    position: "absolute",
    width: 135,
    height: 95,
    borderRadius: 80,
    left: -25,
    bottom: -50,
    backgroundColor: "#ffe6c4",
    filter: "blur(17px)",
  },
  assistantAvatar: {
    position: "absolute",
    left: 20,
    top: 13,
    width: 79,
    height: 79,
    borderRadius: 40,
    borderWidth: 1.4,
    borderColor: "#fff",
    boxShadow: "0px 2px 7px #315c3b30",
  },
  voiceBadge: {
    position: "absolute",
    left: 75,
    top: 68,
    width: 26,
    height: 26,
    borderRadius: 14,
    backgroundColor: "#118c24",
    borderWidth: 1,
    borderColor: "#fff",
    alignItems: "center",
    justifyContent: "center",
    boxShadow: "0px 2px 4px #203b242c",
  },
  assistantCopy: { position: "absolute", top: 18, left: 114, right: 73 },
  assistantName: { flexDirection: "row", alignItems: "center", gap: 2 },
  liveHalo: {
    width: 14,
    height: 14,
    borderRadius: 7,
    backgroundColor: "#deedc5",
    alignItems: "center",
    justifyContent: "center",
  },
  liveDot: { width: 6, height: 6, borderRadius: 3, backgroundColor: "#229c00" },
  assistantNameText: { fontFamily: bold, fontSize: 10.6, letterSpacing: -0.4 },
  assistantTitle: { fontFamily: bold, fontSize: 17, letterSpacing: -0.75, marginTop: 11 },
  assistantSubtitle: { fontSize: 10.65, color: "#596365", marginTop: 4, letterSpacing: -0.3 },
  soundWave: {
    position: "absolute",
    right: 36,
    top: 12,
    flexDirection: "row",
    gap: 5,
    height: 26,
    alignItems: "center",
    opacity: 0.5,
  },
  soundBar: { width: 3, borderRadius: 3, backgroundColor: "#d4e3a6" },
  assistantMic: {
    position: "absolute",
    width: 52,
    height: 52,
    right: 11,
    top: 40,
    borderRadius: 26,
    backgroundColor: "#06622d",
    alignItems: "center",
    justifyContent: "center",
  },
  divider: {
    position: "absolute",
    top: 318,
    left: 19,
    right: 18,
    height: 17,
    flexDirection: "row",
    alignItems: "center",
    gap: 17,
  },
  rule: { flex: 1, height: 0.65, backgroundColor: "#cfcecc" },
  dividerText: { fontSize: 11.3, letterSpacing: -0.4, color: "#60676a" },
  fields: { position: "absolute", left: 18, right: 17, top: 345, flexDirection: "row", flexWrap: "wrap", gap: 10 },
  field: {
    width: 172.5,
    height: 48,
    flexDirection: "row",
    alignItems: "center",
    borderRadius: 14,
    backgroundColor: "#ffffffa6",
    borderWidth: 0.6,
    borderColor: "#dedcd9",
    paddingHorizontal: 8,
    boxShadow: "0px 2px 3px #463b3310",
  },
  fieldIcon: {
    width: 30,
    height: 30,
    backgroundColor: "#eaf3d3",
    borderRadius: 9,
    alignItems: "center",
    justifyContent: "center",
  },
  fieldCopy: { marginLeft: 10, flex: 1, gap: 4, minWidth: 0 },
  fieldLabel: { fontSize: 9.6, color: "#080c08", letterSpacing: -0.3 },
  fieldValue: { fontFamily: semibold, fontSize: 12.2, letterSpacing: -0.5, color: "#0a0b09" },
  helpCard: {
    position: "absolute",
    top: 524,
    left: 15,
    right: 15,
    height: 76,
    overflow: "hidden",
    borderRadius: 18,
    borderWidth: 0.8,
    borderColor: "#fff",
  },
  calendarArt: { position: "absolute", width: 80, height: 72, left: 17, top: 6 },
  helpSeparator: { position: "absolute", left: 105, top: 15, width: 0.7, height: 42, backgroundColor: "#ffbc83" },
  helpCopy: { position: "absolute", left: 119, top: 12 },
  helpTitle: { fontFamily: bold, fontSize: 13.5, letterSpacing: -0.4 },
  helpText: { marginTop: 3, fontSize: 11.1, lineHeight: 14, color: "#465354", letterSpacing: -0.3 },
  onboardingActions: { position: "absolute", left: 16, right: 16, top: 621, flexDirection: "row", gap: 9 },
  editButton: {
    width: 162,
    minHeight: 48,
    borderRadius: 23,
    borderWidth: 0.75,
    borderColor: "#164429",
    backgroundColor: "#ffffffe8",
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 8,
    boxShadow: "0px 2px 5px #24432b0b",
  },
  editButtonLabel: { fontFamily: bold, fontSize: 12.7, letterSpacing: -0.65 },
  continueButton: {
    flex: 1,
    minHeight: 48,
    borderRadius: 23,
    overflow: "hidden",
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 9,
    borderWidth: 0.7,
    borderColor: "#f8fff1",
    boxShadow: "0px 4px 7px #285e2a22",
  },
  continueLabel: { fontFamily: bold, fontSize: 12.8, letterSpacing: -0.65, color: "#fff" },

  dashboardHero: { position: "absolute", right: 19, top: 27, width: 270, height: 138 },
  homeHeader: {
    position: "absolute",
    top: 9,
    left: 21,
    right: 23,
    height: 48,
    flexDirection: "row",
    alignItems: "center",
    zIndex: 2,
  },
  smallAvatar: { width: 35, height: 35, borderRadius: 18, overflow: "hidden", backgroundColor: "#cec2af" },
  smallAvatarArt: { width: 35, height: 35 },
  profileButton: { width: 48, height: 48, alignItems: "center", justifyContent: "center" },
  avatarPresence: {
    position: "absolute",
    right: 6,
    bottom: 6,
    width: 8,
    height: 8,
    borderRadius: 5,
    backgroundColor: "#26b624",
    borderWidth: 1.3,
    borderColor: "#fffaf1",
  },
  headerIdentity: { marginLeft: 8, marginRight: 8, flex: 1, gap: 1, minWidth: 0, overflow: "hidden" },
  date: { fontFamily: semibold, fontSize: 10, color: "#868783", letterSpacing: -0.3 },
  occupation: { fontFamily: semibold, fontSize: 11.2, color: "#080b08", letterSpacing: -0.45 },
  language: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    minWidth: 54,
    paddingHorizontal: 7,
    height: 48,
    borderRadius: 18,
    backgroundColor: "#ffffffeb",
    gap: 3,
    borderWidth: 0.6,
    borderColor: "#fff",
    boxShadow: "0px 1px 1px #667b7d12",
  },
  urdu: { fontSize: 12.5, fontWeight: "700", color: "#080b08" },
  notification: {
    width: 48,
    height: 48,
    borderRadius: 24,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "#fffffff2",
    marginLeft: 10,
  },
  notificationDot: {
    position: "absolute",
    right: 2,
    top: 1,
    width: 7,
    height: 7,
    borderRadius: 4,
    backgroundColor: orange,
    borderWidth: 0.5,
    borderColor: "#fff",
  },
  greeting: { position: "absolute", left: 24, top: 60 },
  greetingTitle: { fontFamily: bold, fontSize: 23.6, letterSpacing: -1.05, lineHeight: 29 },
  owed: { fontFamily: semibold, fontSize: 18.1, letterSpacing: -0.7, lineHeight: 24 },
  owedAmount: { fontFamily: medium, color: orange, fontStyle: "italic" },
  owedUnderline: {
    position: "absolute",
    bottom: -3,
    right: 3,
    width: 74,
    height: 1.8,
    borderTopLeftRadius: 90,
    borderTopRightRadius: 90,
    backgroundColor: "#174c28",
    transform: [{ rotate: "-3deg" }],
  },
  monthCard: {
    position: "absolute",
    left: 21,
    right: 20,
    top: 135,
    height: 178,
    overflow: "hidden",
    borderRadius: 16,
    paddingHorizontal: 16,
    paddingTop: 9,
  },
  monthHeading: { flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
  monthLabel: { fontFamily: medium, fontSize: 11.6, color: "#f1f7f1", letterSpacing: -0.25 },
  monthDays: { fontFamily: semibold, fontSize: 11.1, color: "#f1f7f1", letterSpacing: -0.4 },
  monthTotal: { flexDirection: "row", alignItems: "baseline", gap: 7, marginTop: 1 },
  received: { fontFamily: bold, fontSize: 32, color: "#fff", letterSpacing: -1.2, lineHeight: 38 },
  expectedTotal: { fontFamily: medium, fontSize: 15, color: "#bccac3", letterSpacing: -0.4 },
  paymentBars: { flexDirection: "row", gap: 3, height: 25, alignItems: "flex-end", marginTop: 6 },
  paymentBar: { flex: 1, borderRadius: 2.2 },
  legend: { flexDirection: "row", alignItems: "center", marginTop: 6, gap: 5, minHeight: 12 },
  legendSwatch: { width: 9, height: 9, borderRadius: 2 },
  legendLabel: { fontSize: 9.5, color: "#f5f8f0", letterSpacing: -0.15 },
  cardRetry: {
    paddingHorizontal: 12,
    height: 24,
    borderRadius: 12,
    backgroundColor: lime,
    alignItems: "center",
    justifyContent: "center",
  },
  cardRetryLabel: { fontFamily: semibold, fontSize: 11, color: ink },
  monthRule: { height: 0.75, backgroundColor: "#98ada16b", marginTop: 9 },
  todayRow: { flexDirection: "row", marginTop: 6 },
  todayColumn: { flex: 1, minWidth: 0 },
  todayLabel: { fontFamily: medium, fontSize: 11.5, color: "#c2cec6", lineHeight: 14 },
  todayAmount: { textAlign: "left", fontFamily: semibold, fontSize: 17, color: "#f6f9f5", letterSpacing: -0.5, lineHeight: 22 },
  shortfall: { textAlign: "left", color: orange, fontFamily: semibold, fontSize: 12.1, lineHeight: 14 },
  todaySeparator: { width: 0.8, height: 32, marginTop: 4, backgroundColor: "#9aad9f66", marginRight: 29 },
  expectedColumn: { width: 132 },
  perDay: { color: "#c2cec6", fontFamily: medium, fontSize: 11.5, lineHeight: 14 },
  speakCard: {
    position: "absolute",
    left: 21,
    right: 20,
    top: 325,
    height: 56,
    overflow: "hidden",
    borderRadius: 16,
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 14,
    gap: 18,
  },
  micCircle: {
    width: 43,
    height: 43,
    borderRadius: 24,
    backgroundColor: "#002c1e",
    alignItems: "center",
    justifyContent: "center",
  },
  speakCopy: { flex: 1, gap: 3 },
  speakTitle: { fontFamily: bold, fontSize: 16, letterSpacing: -0.65, color: "#080f02" },
  speakQuote: { fontFamily: medium, fontSize: 11.9, letterSpacing: -0.45, color: "#101600" },
  patternCard: {
    position: "absolute",
    left: 21,
    right: 20,
    top: 392,
    height: 115,
    overflow: "hidden",
    borderRadius: 16,
    backgroundColor: "#ffffffb9",
    borderWidth: 0.65,
    borderColor: "#dfddd9",
    paddingHorizontal: 16,
    paddingTop: 10,
  },
  sparkline: { position: "absolute", right: 11, top: 9, width: 67, height: 30, opacity: 0.85, overflow: "hidden" },
  sparkCurve: { position: "absolute", width: 29, height: 15, borderTopWidth: 1.6, borderColor: "#ff774e", borderRadius: 13 },
  patternHeading: { flexDirection: "row", alignItems: "center", gap: 6 },
  patternDot: { width: 7, height: 7, borderRadius: 4, backgroundColor: orange },
  patternEyebrow: { fontFamily: semibold, fontSize: 10.5, color: orange, letterSpacing: 0.05 },
  patternTitle: { marginTop: 4, fontFamily: bold, fontSize: 17, color: "#080c08", letterSpacing: -0.8, lineHeight: 22 },
  patternDescription: { fontFamily: medium, fontSize: 12.3, color: "#7a7a76", letterSpacing: -0.35 },
  patternActions: { flexDirection: "row", alignItems: "center", gap: 8, marginTop: 10 },
  complaintButton: {
    minHeight: 48,
    flex: 1,
    borderRadius: 20,
    backgroundColor: "#002f20",
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 12,
  },
  complaintLabel: { fontFamily: semibold, fontSize: 13.2, color: "#fff", letterSpacing: -0.4 },
  listenButton: {
    width: 51,
    minHeight: 48,
    borderRadius: 20,
    borderWidth: 0.8,
    borderColor: "#dfddd9",
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "#fffaf5",
  },
  quickActions: { position: "absolute", left: 21, right: 20, top: 517, flexDirection: "row", gap: 10 },
  quickButton: {
    flex: 1,
    minHeight: 48,
    borderRadius: 16,
    backgroundColor: "#ffffffad",
    borderWidth: 0.65,
    borderColor: "#dedbd7",
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 13,
  },
  quickLabel: { fontFamily: semibold, fontSize: 13.3, letterSpacing: -0.65, color: "#090d09" },
  toolRow: { position: "absolute", left: 21, right: 20, top: 572, flexDirection: "row", gap: 12 },
  tool: {
    height: 60,
    flex: 1,
    borderRadius: 16,
    backgroundColor: "#ffffff80",
    borderWidth: 0.6,
    borderColor: "#e5e1db",
    alignItems: "center",
    justifyContent: "center",
    gap: 5,
  },
  toolLabel: { fontFamily: semibold, fontSize: 10.7, color: "#090d09", letterSpacing: -0.4 },
  bottomNav: {
    position: "absolute",
    left: 10,
    right: 10,
    height: 60,
    borderRadius: 32,
    overflow: "hidden",
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: 8,
    zIndex: 5,
  },
  navItem: { flex: 1, alignItems: "center", justifyContent: "center", gap: 1, height: 54 },
  navLabel: { fontFamily: medium, fontSize: 11.1, color: "#e5e8dc", letterSpacing: -0.5 },
  navIndicator: { width: 24, height: 3, borderRadius: 2, backgroundColor: lime, marginTop: 2 },
  centralNav: { flex: 1.15, alignItems: "center", justifyContent: "center" },
  centralMic: {
    width: 49,
    height: 49,
    borderRadius: 26,
    backgroundColor: "#d9ff43",
    alignItems: "center",
    justifyContent: "center",
  },

  lower: { paddingHorizontal: 21, gap: 12 },
  lowerCard: {
    borderRadius: 16,
    backgroundColor: "#ffffffb9",
    borderWidth: 0.65,
    borderColor: "#dfddd9",
    padding: 14,
    gap: 8,
  },
  lowerHeading: { flexDirection: "row", alignItems: "center", gap: 8 },
  lowerTitle: { fontFamily: bold, fontSize: 15, letterSpacing: -0.5, color: "#080c08" },
  lowerText: { fontFamily: medium, fontSize: 12.3, color: "#5f655f", letterSpacing: -0.3 },
  lowerLink: { fontFamily: bold, fontSize: 12, color: "#0a7a2f" },
  greetingToggle: { flexDirection: "row", alignItems: "center", gap: 4, minHeight: 36 },
  chips: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  chip: {
    paddingHorizontal: 14,
    minHeight: 36,
    borderRadius: 18,
    borderWidth: 0.75,
    borderColor: "#164429",
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: "#ffffffe8",
  },
  chipSelected: { backgroundColor: "#075731", borderColor: "#075731" },
  chipLabel: { fontFamily: semibold, fontSize: 12.5, color: ink },
  activityRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    minHeight: 48,
    paddingVertical: 6,
    borderTopWidth: 0.6,
    borderColor: "#ece6da",
  },
  dateBadge: {
    width: 42,
    height: 36,
    borderRadius: 9,
    backgroundColor: "#e4f2d4",
    alignItems: "center",
    justifyContent: "center",
  },
  dateDay: { fontFamily: bold, fontSize: 13, color: ink, lineHeight: 15 },
  dateMonth: { fontFamily: medium, fontSize: 9, color: "#45594b", lineHeight: 11 },
  activityKind: { fontFamily: semibold, fontSize: 13, color: "#080c08", letterSpacing: -0.4 },
  activityAmount: { fontFamily: semibold, fontSize: 13, color: "#0a5c2a" },
  caseIcon: {
    width: 36,
    height: 36,
    borderRadius: 10,
    backgroundColor: "#e4f2d4",
    alignItems: "center",
    justifyContent: "center",
  },
});
