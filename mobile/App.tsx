import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  AppState,
  Linking,
  Modal,
  Platform,
  ScrollView,
  StyleSheet,
  View,
  useWindowDimensions,
} from "react-native";
import MaterialCommunityIcons from "@expo/vector-icons/MaterialCommunityIcons";
import { StatusBar } from "expo-status-bar";
import {
  SafeAreaProvider,
  useSafeAreaInsets,
} from "react-native-safe-area-context";
import { useFonts } from "expo-font";
import { Inter_400Regular } from "@expo-google-fonts/inter/400Regular";
import { Inter_500Medium } from "@expo-google-fonts/inter/500Medium";
import { Inter_600SemiBold } from "@expo-google-fonts/inter/600SemiBold";
import { Inter_700Bold } from "@expo-google-fonts/inter/700Bold";
import * as Speech from "expo-speech";
import { ApiError, newIdempotencyKey } from "./api/client";
import { refreshMoney, subscribeMoneyRefresh } from "./api/money";
import { useAuth } from "./api/session";
import {
  addReceipt,
  answerOnboarding,
  answerOnboardingVoice,
  changeName,
  confirmOnboarding,
  getGreeting,
  getOnboarding,
  getTour,
  progressTour,
  startOnboarding,
  transcribe,
  updateConsents,
  decidePendingChange,
  getPendingChanges,
  selectLanguageByName,
  type Greeting,
  type PendingChange,
  type OnboardingTurn,
  type Tour,
  type TourAction,
} from "./api/shell";
import { useActions } from "./actions";
import { ComplaintsPage } from "./complaints";
import { Dashboard, Onboarding, onboardingReply } from "./home";
import {
  ConversationAlternative,
  ConversationBubble,
  ConversationMic,
  useOnboardingVoice,
  type ConversationResult,
  type OnboardingRecording,
} from "./onboardingVoice";
import {
  LocaleContext,
  formatNumber,
  isolateNumber,
  localeTag,
  useLocale,
  translate,
  type Locale,
} from "./locale";
import { LoadingScreen } from "./LoadingScreen";
import {
  amount,
  localToday,
  type Screen,
} from "./model";
import { NotificationsPage } from "./notifications";
import { ObservatoryPage, hasObservatoryClaim } from "./observatory";
import {
  DiaryPage,
  RightsPage,
  CasesPage,
  MapsPage,
  SettingsPage,
  type PageAction,
} from "./pages";
import { WorkflowPanel } from "./panels";
import { isPreviewFrame, usePreviewBridge } from "./previewBridge";
import {
  Welcome,
  AssistantScreen,
  LoginScreen,
  ShellButton,
  ShellCard,
  ShellError,
  ShellHeader,
  ShellInput,
  ShellTitle,
  SpeechButton,
  useAutomaticVoiceReplies,
} from "./screens";
import { Label } from "./ui";
import { WorkspaceProvider, useRemote, useWorkspace } from "./workspace";

const ink = "#032d1d";
const orange = "#ff623f";
const medium = "Inter_500Medium";
const semibold = "Inter_600SemiBold";
const bold = "Inter_700Bold";
function messageForIssue(error: unknown) {
  if (!(error instanceof ApiError)) return "Service unavailable.";
  if (error.status === 409)
    return "The draft changed. Review the current answers and try again.";
  if (error.code === "CONSENT_REQUIRED")
    return "Permission is required to save this change.";
  if (error.status === 429)
    return "Too many requests. Please wait and try again.";
  if (error.status === 422) return "Check the information and try again.";
  return "Service unavailable.";
}

function TourScreen({
  onClose,
  onAction,
}: {
  onClose: () => void;
  onAction: (action: string) => void;
}) {
  const { locale } = useLocale();
  const remote = useRemote(getTour, true, locale);
  const [latest, setLatest] = useState<Tour>();
  const [busy, setBusy] = useState(false);
  const [issue, setIssue] = useState("");
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);
  const tour = latest ?? remote.data;
  const step = tour?.steps.find((item) => item.index === tour.current_index);

  async function advance(action: TourAction, index?: number) {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setIssue("");
    try {
      const updated = await progressTour(action, controller.signal, index);
      if (controller.signal.aborted) return;
      setLatest(updated);
      if (updated.state === "completed" || updated.state === "skipped")
        onClose();
    } catch (error) {
      if (controller.signal.aborted) return;
      setIssue(messageForIssue(error));
      setLatest(undefined);
      remote.refresh();
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return (
    <View style={{ padding: 18, gap: 12 }}>
      <ShellHeader title="App tour" onBack={onClose} />
      {remote.state === "loading" && (
        <Label accessibilityLiveRegion="polite">Loading…</Label>
      )}
      {remote.state === "error" && <ShellError retry={remote.refresh} />}
      {!!issue && <ShellError label={issue} />}
      {tour && !step && <Label>No tour steps are available.</Label>}
      {!!tour && !!step && (
        <ShellCard>
          <Label translateContent={false}>
            {isolateNumber(`${formatNumber(step.index + 1, locale)} / ${formatNumber(tour.steps.length, locale)}`)}
          </Label>
          <ShellTitle>{step.title}</ShellTitle>
          <Label translateContent={false}>{step.text}</Label>
          {step.action && (
            <ShellButton
              label={step.action.label}
              onPress={() => onAction(step.action!.action)}
              disabled={busy}
            />
          )}
          {tour.state === "playing" ? (
            <ShellButton
              label="Pause tour"
              onPress={() => void advance("pause")}
              disabled={busy}
            />
          ) : (
            <ShellButton
              label="Play tour"
              onPress={() => void advance("play")}
              disabled={busy}
            />
          )}
          {tour.state !== "paused" && (
            <SpeechButton
              key={step.index}
              source="tour_step"
              index={step.index}
              fallbackText={step.text}
            />
          )}
          <ShellButton
            label="Previous"
            onPress={() => void advance("previous")}
            disabled={busy || step.index === 0}
          />
          <ShellButton
            label={
              step.index === tour.steps.length - 1 ? "Finish tour" : "Next"
            }
            onPress={() =>
              void advance(
                step.index === tour.steps.length - 1 ? "complete" : "next",
              )
            }
            primary
            disabled={busy}
          />
          <ShellButton
            label="Replay tour"
            onPress={() => void advance("replay", tour.steps[0]?.index)}
            disabled={busy}
          />
          <ShellButton
            label="Skip App Tour"
            onPress={() => void advance("skip")}
            disabled={busy}
          />
        </ShellCard>
      )}
    </View>
  );
}

function RecordWage({
  onSaved,
  jobId,
}: {
  onSaved: () => void;
  jobId?: string;
}) {
  const { worker } = useWorkspace();
  const [date] = useState(localToday);
  const [value, setValue] = useState("");
  const [wageConsent, setWageConsent] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [issue, setIssue] = useState("");
  const [saved, setSaved] = useState(false);
  const attempt = useRef<{ cents: number; key: string } | undefined>(undefined);
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);
  const allowed = worker.data?.consents.store_wage_records === true;

  async function submit() {
    if (
      request.current ||
      saved ||
      worker.state !== "ready" ||
      (!allowed && !wageConsent)
    )
      return;
    const cents = amount(value);
    if (cents === null || cents <= 0 || cents > 1000000000)
      return setIssue("Enter a valid wage in PKR.");
    if (!confirmed) {
      setConfirmed(true);
      setIssue("");
      return;
    }
    if (attempt.current?.cents !== cents)
      attempt.current = { cents, key: newIdempotencyKey() };
    const active = new AbortController();
    request.current = active;
    setBusy(true);
    setIssue("");
    try {
      if (!allowed) {
        await updateConsents({ store_wage_records: true }, active.signal);
        if (active.signal.aborted) return;
      }
      await addReceipt(
        (cents / 100).toFixed(2),
        date,
        attempt.current.key,
        active.signal,
        jobId,
      );
      if (!active.signal.aborted) {
        setSaved(true);
        worker.refresh();
        onSaved();
      }
    } catch (error) {
      if (!active.signal.aborted) setIssue(messageForIssue(error));
    } finally {
      request.current = null;
      if (!active.signal.aborted) setBusy(false);
    }
  }

  return (
    <View style={{ gap: 10 }}>
      {saved ? (
        <Label accessibilityLiveRegion="polite">Payment recorded.</Label>
      ) : (
        <>
          <Label translateContent={false}>{date}</Label>
          <ShellInput
            label="Amount received (PKR)"
            value={value}
            editable={!busy && !confirmed}
            onChangeText={setValue}
            keyboardType="decimal-pad"
            maxLength={16}
          />
          {worker.state === "loading" && (
            <Label accessibilityLiveRegion="polite">Loading…</Label>
          )}
          {worker.state === "error" && <ShellError retry={worker.refresh} />}
          {worker.state === "ready" && !allowed && (
            <ShellButton
              label="Allow storing wage records"
              selected={wageConsent}
              disabled={busy}
              onPress={() => setWageConsent(!wageConsent)}
            />
          )}
          {!!issue && <ShellError label={issue} />}
          <ShellButton
            label={
              busy
                ? "Saving…"
                : confirmed
                  ? "Confirm payment"
                  : "Review payment"
            }
            primary
            onPress={() => void submit()}
            disabled={
              busy || worker.state !== "ready" || (!allowed && !wageConsent)
            }
          />
          {confirmed && (
            <ShellButton
              label="Edit amount"
              onPress={() => setConfirmed(false)}
              disabled={busy || !!attempt.current}
            />
          )}
        </>
      )}
    </View>
  );
}

type Destination = { screen: Screen; id?: string };
const screenNames: Screen[] = [
  "welcome",
  "login",
  "onboarding",
  "home",
  "assistant",
  "diary",
  "rights",
  "cases",
  "maps",
  "settings",
  "complaints",
  "notifications",
  "observatory",
];
function parseDestination(url: string): {
  destination?: Destination;
  language?: Locale;
} {
  try {
    const parsed = new URL(url);
    const [pathScreen, pathId] = parsed.pathname.split("/").filter(Boolean);
    const screen = parsed.searchParams.get("screen") ?? pathScreen ?? "";
    const recordParam = screen === "cases" ? "caseId"
      : screen === "complaints" ? "complaintId"
      : screen === "maps" ? "officeId"
      : undefined;
    const id =
      parsed.searchParams.get("id") ??
      (recordParam ? parsed.searchParams.get(recordParam) : null) ??
      pathId;
    const language = parsed.searchParams.get("lang");
    return {
      destination: screenNames.includes(screen as Screen)
        ? {
            screen: screen as Screen,
            id: id && /^[A-Za-z0-9_.:-]{3,128}$/.test(id) ? id : undefined,
          }
        : undefined,
      language:
        language === "ur" || language === "en" || language === "pa"
          ? language
          : undefined,
    };
  } catch {
    return {};
  }
}
type RequestedRoute = {
  target?: Destination;
  language?: Locale;
  explicitLanguage?: Locale;
  voice?: boolean;
  register?: boolean;
};

function SignedInShell({
  height,
  intent,
  requestLanguage,
  scrollToTop,
  loginAgain,
}: {
  height: number;
  intent: RequestedRoute;
  requestLanguage: (language: Locale) => void;
  scrollToTop: () => void;
  loginAgain: () => void;
}) {
  const { session, logout } = useAuth();
  const { locale, setLocale } = useLocale();
  const workspace = useWorkspace();
  const [destination, setDestination] = useState<Destination>(() => {
    if (
      !intent.target ||
      intent.target.screen === "welcome" ||
      intent.target.screen === "login"
    )
      return { screen: "home" };
    return intent.target;
  });
  const history = useRef<Destination[]>([]);
  const active = useRef(destination);
  active.current = destination;
  const [panel, setPanel] = useState<
    "wage" | "language" | "logout" | "name" | "pending" | undefined
  >(
    intent.voice && intent.target?.screen !== "onboarding"
      ? "language"
      : undefined,
  );
  const [tour, setTour] = useState(false);
  const [receiptJob, setReceiptJob] = useState<string>();
  const [dashboardRevision, setDashboardRevision] = useState(0);
  const refreshDashboard = useCallback(() => setDashboardRevision((value) => value + 1), []);
  const [turn, setTurn] = useState<OnboardingTurn>();
  const [turnGeneration, setTurnGeneration] = useState(0);
  const [onboardingLanguageReset, setOnboardingLanguageReset] = useState(0);
  const [onboardingError, setOnboardingError] = useState("");
  const [onboardingBusy, setOnboardingBusy] = useState(false);
  const onboardingRequest = useRef<AbortController | null>(null);
  const [briefing, setBriefing] = useState<{ locale: Locale; greeting?: Greeting; error?: boolean }>();
  const greeting = briefing?.locale === locale ? briefing.greeting : undefined;
  const greetingError = briefing?.locale === locale && !!briefing.error;
  const greetingRequest = useRef<AbortController | null>(null);
  const greetingOpened = useRef(false);
  const greetingLocale = useRef<Locale | undefined>(undefined);
  const initialIntent = useRef(intent);
  const languageIntent = useRef<RequestedRoute | undefined>(undefined);
  const [settledLanguageIntent, setSettledLanguageIntent] = useState<RequestedRoute>();
  const [failedLanguageIntent, setFailedLanguageIntent] = useState<RequestedRoute>();
  const [languageRevision, setLanguageRevision] = useState(0);
  const appActions = useActions({
    navigate: (screen) => open(screen),
    edit: () => setPanel("name"),
  });
  const allowed = !!session && hasObservatoryClaim(session.idToken);
  const completed = turn?.status === "completed";
  const onShellAuthFailure = useCallback(
    (error: unknown) => {
      if (error instanceof ApiError && error.status === 401) {
        logout();
        loginAgain();
      }
    },
    [logout, loginAgain],
  );

  const readOnboarding = useCallback(async (signal: AbortSignal) => {
    const status = await getOnboarding(signal);
    if (status.status !== "not_started") return status;
    const { language, voice } = initialIntent.current;
    return startOnboarding(voice ? undefined : language, signal);
  }, []);
  const bootstrap = useRemote(readOnboarding);
  useEffect(() => {
    if (bootstrap.data) {
      setTurn(bootstrap.data);
    }
    if (bootstrap.error) onShellAuthFailure(bootstrap.error);
  }, [bootstrap.data, bootstrap.error, onShellAuthFailure]);

  useEffect(() => {
    if (destination.screen === "cases")
      workspace.setCaseId(destination.id ?? "");
    if (destination.screen === "diary")
      workspace.setRecordId(destination.id ?? "");
    scrollToTop();
  }, [destination, scrollToTop]);

  const confirmedLocale = workspace.preferenceValue?.language;
  const draftLocale = turn?.localisation.language;
  const savedLocale = completed ? confirmedLocale : draftLocale;
  const applyingLanguage = !!intent.explicitLanguage && intent.explicitLanguage !== savedLocale &&
    settledLanguageIntent !== intent;
  useLayoutEffect(() => {
    if (savedLocale && !applyingLanguage) setLocale(savedLocale);
  }, [savedLocale, applyingLanguage, setLocale]);

  const loadGreeting = useCallback(
    (event: "app_open" | "foreground" | "manual_replay", language: Locale) => {
      greetingRequest.current?.abort();
      const request = new AbortController();
      greetingRequest.current = request;
      setBriefing((previous) => previous?.locale === language && !previous.error ? previous : undefined);
      getGreeting(event, request.signal).then(
        (briefing) => {
          if (request.signal.aborted) return;
          if (!briefing.localisation || briefing.localisation.language === language) {
            setBriefing({ locale: language, greeting: briefing });
          } else {
            setBriefing(undefined);
          }
        },
        (error: unknown) => {
          if (request.signal.aborted) return;
          onShellAuthFailure(error);
          setBriefing({ locale: language, error: true });
        },
      );
    },
    [onShellAuthFailure],
  );

  useEffect(() => {
    const language = completed ? confirmedLocale : draftLocale;
    if (!turn || !language || language !== locale ||
        (intent.explicitLanguage && intent.explicitLanguage !== language && settledLanguageIntent !== intent)) return;
    if (!completed && turn.step !== "language") return;
    if (greetingLocale.current === language) return;
    const event = greetingOpened.current ? "foreground" : "app_open";
    greetingOpened.current = true;
    greetingLocale.current = language;
    loadGreeting(event, language);
  }, [turn, completed, confirmedLocale, draftLocale, intent, locale, loadGreeting, settledLanguageIntent]);

  useEffect(() => {
    return subscribeMoneyRefresh((change) => {
      if (change === "diary" || change === "employment" || change === "alerts") refreshDashboard();
    });
  }, [refreshDashboard]);

  useEffect(() => {
    if (Platform.OS !== "web") return;
    window.addEventListener("haqmera:workflow-updated", refreshDashboard);
    return () => window.removeEventListener("haqmera:workflow-updated", refreshDashboard);
  }, [refreshDashboard]);

  useEffect(() => {
    let last = AppState.currentState;
    const subscription = AppState.addEventListener("change", (next) => {
      if (next === "active" && last !== "active" && greetingOpened.current) {
        loadGreeting("foreground", locale);
        refreshDashboard();
      }
      last = next;
    });
    return () => subscription.remove();
  }, [loadGreeting, locale, refreshDashboard]);
  useEffect(
    () => () => {
      onboardingRequest.current?.abort();
      greetingRequest.current?.abort();
      void Speech.stop();
    },
    [],
  );

  async function revise(
    change: (revision: string, signal: AbortSignal) => Promise<OnboardingTurn | undefined>,
    voiceSignal?: AbortSignal,
  ) {
    if (!turn || onboardingRequest.current || voiceSignal?.aborted) return;
    const request = new AbortController();
    const cancel = () => request.abort();
    voiceSignal?.addEventListener("abort", cancel, { once: true });
    onboardingRequest.current = request;
    setOnboardingBusy(true);
    setOnboardingError("");
    try {
      const result = await change(turn.revision, request.signal);
      if (request.signal.aborted || !result) return;
      setTurn(result);
      if (!result.error) setTurnGeneration((value) => value + 1);
      if (result.status === "completed") {
        setPanel(undefined);
        workspace.worker.refresh();
        workspace.jobs.refresh();
        workspace.acceptLanguage(result.localisation.language);
        greetingLocale.current = undefined;
        setTour(true);
      }
      setLocale(result.localisation.language);
      return result;
    } catch (error) {
      if (request.signal.aborted) return;
      onShellAuthFailure(error);
      if (!voiceSignal) setOnboardingError(messageForIssue(error));
      if (
        !(error instanceof ApiError) ||
        error.status === 409 ||
        error.status === 422 ||
        error.status === 0 ||
        error.status >= 500
      ) {
        try {
          const refreshed = await getOnboarding(request.signal);
          if (request.signal.aborted) return;
          setTurn(refreshed);
          if (refreshed.step !== turn.step)
            setTurnGeneration((value) => value + 1);
          if (refreshed.status === "completed") {
            setPanel(undefined);
            workspace.worker.refresh();
            workspace.jobs.refresh();
            workspace.acceptLanguage(refreshed.localisation.language);
            greetingLocale.current = undefined;
            setTour(true);
          }
        } catch (readError) {
          if (!request.signal.aborted) {
            onShellAuthFailure(readError);
            if (!voiceSignal) setTurn(undefined);
          }
        }
      }
    } finally {
      voiceSignal?.removeEventListener("abort", cancel);
      onboardingRequest.current = null;
      if (!request.signal.aborted || voiceSignal?.aborted) setOnboardingBusy(false);
    }
  }

  useEffect(() => {
    const requested = intent.explicitLanguage;
    if (!requested || !turn || languageIntent.current === intent) return;
    if (completed ? !confirmedLocale || workspace.preferenceBusy : onboardingBusy) return;
    languageIntent.current = intent;
    if (requested === (completed ? confirmedLocale : draftLocale) &&
        (!completed || workspace.preferenceValue?.script === "native")) {
      setSettledLanguageIntent(intent);
      return;
    }
    if (!completed) {
      setOnboardingLanguageReset((value) => value + 1);
      void revise((revision, signal) => answerOnboarding({ step: "language", value: requested }, revision, signal))
        .then((result) => {
          if (result?.localisation.language !== requested) setFailedLanguageIntent(intent);
          setSettledLanguageIntent(intent);
        });
    } else {
      void workspace.savePreferences({ language: requested, script: "native" })
        .then((result) => {
          if (!result) setFailedLanguageIntent(intent);
          setSettledLanguageIntent(intent);
        });
    }
  }, [intent, turn, completed, confirmedLocale, draftLocale, workspace.preferenceValue?.script,
    workspace.preferenceBusy, workspace.savePreferences, onboardingBusy, languageRevision]);

  useEffect(() => {
    if (Platform.OS !== "web" || !completed || locale !== confirmedLocale ||
        (intent.explicitLanguage && settledLanguageIntent !== intent) ||
        failedLanguageIntent === intent) return;
    const url = new URL(window.location.href);
    if (url.searchParams.has("lang") && url.searchParams.get("lang") !== locale) {
      url.searchParams.set("lang", locale);
      window.history.replaceState(window.history.state, "", url);
    }
  }, [completed, confirmedLocale, failedLanguageIntent, intent, locale, settledLanguageIntent]);

  async function submitOnboardingAudio(
    { audio, extension }: OnboardingRecording,
    voiceSignal: AbortSignal,
  ): Promise<ConversationResult> {
    if (!turn) return { kind: "error", message: "Profile setup unavailable." };
    const { step } = turn;
    let fallback = false;
    let missed = false;
    const result = await revise(async (revision, signal) => {
      let reply: OnboardingTurn;
      try {
        reply = await answerOnboardingVoice(audio, extension, step, revision, signal);
      } catch (error) {
        if (!(error instanceof ApiError) || error.code === "INVALID_RESPONSE" ||
          (error.status !== 404 && error.status < 500)) throw error;
        fallback = true;
        signal.throwIfAborted();
        const transcript = await transcribe(audio, extension, turn.localisation.language, signal);
        const heard = transcript.text?.trim().slice(0, 500);
        if (transcript.status === "no_speech" || (transcript.status === "ok" && !heard)) {
          missed = true;
          return;
        }
        if (transcript.status !== "ok") throw new Error("TRANSCRIPTION_FAILED");
        reply = { ...await answerOnboarding({ step, text: heard }, revision, signal), heard };
      }

      signal.throwIfAborted();
      if (step === "review" && reply.step === "review" && !reply.error && reply.review_decision === "approve") {
        setTurn(reply);
        return confirmOnboarding(
          true, reply.revision, { store_profile_details: true, store_employment_details: true }, signal,
        );
      }
      return reply;
    }, voiceSignal);

    if (missed) return { kind: "miss" };
    if (fallback && step === "review") {
      return { kind: "error", message: "Please use the choices on screen to give permission and finish your profile." };
    }
    if (!result) return { kind: "error", message: "I couldn't get your answer. Please try again." };
    const reply = onboardingReply(result, true);
    if (result.error && !result.heard) return { kind: "miss", reply };
    return { kind: "reply", reply, done: result.status === "completed" };
  }

  function open(screen: Screen, id?: string) {
    if (screen === "login" || screen === "welcome" || screen === "onboarding")
      return;
    setTour(false);
    const previous = active.current;
    if (previous.screen === screen && previous.id === id) return;
    if (screen === "cases") workspace.setCaseId(id ?? "");
    if (screen === "diary") workspace.setRecordId(id ?? "");
    history.current = [...history.current, previous].slice(-30);
    setDestination({ screen, id });
  }

  useEffect(() => {
    if (!intent.target || intent === initialIntent.current) return;
    open(intent.target.screen, intent.target.id);
  }, [intent]);

  function back() {
    if (panel) return setPanel(undefined);
    if (appActions.workflow) return appActions.setWorkflow(null);
    if (tour) return setTour(false);
    const previous = history.current.pop() ?? { screen: "home" as const };
    if (previous.screen === "diary") workspace.setRecordId(previous.id ?? "");
    if (previous.screen === "cases") workspace.setCaseId(previous.id ?? "");
    setDestination(previous);
  }

  function tool(action: string, jobId?: string) {
    switch (action) {
      case "record_wage":
        setReceiptJob(jobId);
        setPanel("wage");
        break;
      case "open_tour":
        setTour(true);
        break;
      case "attendance":
        workspace.setDiaryTab("attendance");
        open("diary");
        break;
      case "wage_check":
      case "wage_history":
      case "records":
        workspace.setDiaryTab("daily");
        open("diary");
        break;
      case "rights":
        open("rights");
        break;
      case "complaint":
        open("complaints");
        break;
      case "help_centres":
        open("maps");
        break;
      case "review_pending":
        setPanel("pending");
        break;
      case "speak":
        open("assistant");
        break;
    }
  }

  function onAction(action: PageAction, id?: string) {
    switch (action) {
      case "profile":
        setPanel("name");
        break;
      case "addPayment":
        tool("record_wage");
        break;
      case "language":
        setPanel("language");
        break;
      case "notifications":
        open("notifications");
        break;
      case "openCase":
        open(id ? "cases" : "complaints", id);
        break;
      case "tour":
        setTour(true);
        break;
      case "logout":
        setPanel("logout");
        break;
      default:
        appActions.onAction(action, id);
    }
  }

  const { height: legacyHeight, viewportHeight } = useFixedDimensions();
  const pageProps = {
    height: legacyHeight,
    onBack: back,
    onVoice: () => open("assistant"),
    onAction,
  };
  const screen =
    destination.screen === "onboarding" ? "home" : destination.screen;
  usePreviewBridge(
    {
      screen: completed ? screen : "onboarding",
      locale,
      canGoBack: history.current.length > 0,
      hasOverlay: !!panel || !!appActions.workflow || tour,
    },
    { navigate: open, language: requestLanguage, back },
  );
  const fixedLayout =
    !!turn &&
    (!completed ||
      (!tour && !["notifications", "observatory"].includes(screen)));
  let body: React.ReactNode;
  if ((completed && !confirmedLocale && workspace.serverPreferences.state === "loading") ||
      (turn && applyingLanguage && savedLocale && locale !== savedLocale)) {
    body = <Label accessibilityLiveRegion="polite" style={{ padding: 24 }}>Loading…</Label>;
  } else if (!turn) {
    body = (
      <View style={{ padding: 18, gap: 12 }}>
        <ShellHeader title="Personal Onboarding" onBack={logout} />
        {bootstrap.state === "loading" ? (
          <Label accessibilityLiveRegion="polite">Loading…</Label>
        ) : (
          <ShellError
            label={onboardingError || "Profile setup unavailable."}
            retry={bootstrap.refresh}
          />
        )}
        <ShellButton label="Log out" onPress={logout} />
      </View>
    );
  } else if (!completed) {
    body = (
      <Onboarding
        turn={turn}
        generation={turnGeneration}
        languageReset={onboardingLanguageReset}
        height={legacyHeight}
        viewportHeight={viewportHeight}
        scrollToTop={scrollToTop}
        voiceSelection={!!initialIntent.current.voice}
        greeting={greeting}
        busy={onboardingBusy}
        issue={onboardingError}
        onBack={logout}
        onAnswer={(answer) =>
          revise((revision, signal) =>
            answerOnboarding(answer, revision, signal),
          )
        }
        onRecording={submitOnboardingAudio}
        onConfirm={(approved, consents) =>
          void revise((revision, signal) =>
            confirmOnboarding(approved, revision, consents, signal),
          )
        }
      />
    );
  } else if (tour) {
    body = (
      <TourScreen key={locale}
        onClose={() => setTour(false)}
        onAction={(action) => {
          setTour(false);
          tool(action);
        }}
      />
    );
  } else {
    switch (screen) {
      case "assistant":
        body = <AssistantScreen height={legacyHeight} viewportHeight={viewportHeight} onBack={back} />;
        break;
      case "diary":
        body = <DiaryPage {...pageProps} />;
        break;
      case "rights":
        body = <RightsPage {...pageProps} />;
        break;
      case "cases":
        body = (
          <CasesPage
            key={destination.id ?? "cases"}
            {...pageProps}
            caseId={destination.id}
            onComplaint={() => open("complaints")}
          />
        );
        break;
      case "maps":
        body = <MapsPage key={destination.id ?? "maps"} {...pageProps} officeId={destination.id} />;
        break;
      case "settings":
        body = <SettingsPage {...pageProps} />;
        break;
      case "complaints":
        body = (
          <ComplaintsPage
            key={destination.id ?? "complaints"}
            {...pageProps}
            complaintId={destination.id}
          />
        );
        break;
      case "notifications":
        body = (
          <NotificationsPage
            key={destination.id ?? "notifications"}
            {...pageProps}
            alertId={destination.id}
            onOpen={(target, id) => {
              if (screenNames.includes(target as Screen))
                open(target as Screen, id);
            }}
          />
        );
        break;
      case "observatory":
        body = <ObservatoryPage {...pageProps} allowed={allowed} />;
        break;
      default:
        body = (
          <Dashboard
            greeting={greeting}
            greetingError={greetingError}
            retryGreeting={() => loadGreeting("manual_replay", locale)}
            refreshToken={dashboardRevision}
            onOpen={open}
            onTool={tool}
            onAction={onAction}
            onLanguage={() => setPanel("language")}
            onRead={appActions.say}
            canvasHeight={legacyHeight}
            allowed={allowed}
          />
        );
    }
  }

  return (
    <View style={{ minHeight: height }}>
      {failedLanguageIntent === intent && <ShellError
        label="The change could not be verified. Try the action again."
        retry={() => {
          languageIntent.current = undefined;
          setFailedLanguageIntent(undefined);
          setLanguageRevision((value) => value + 1);
        }}
      />}
      {fixedLayout ? <FixedCanvas>{body}</FixedCanvas> : body}
      {panel && (completed || panel === "logout") && (
        <Modal
          visible
          transparent
          animationType="fade"
          onRequestClose={() => setPanel(undefined)}
        >
          <View style={s.modalRoot}>
            <ScrollView
              keyboardShouldPersistTaps="handled"
              style={s.sheet}
              contentContainerStyle={s.sheetContent}
            >
              <ShellHeader
                title={
                  {
                    wage: "Record wage",
                    language: "Change language",
                    logout: "Log out",
                    name: "Edit Profile",
                    pending: "Review pending changes",
                  }[panel]
                }
                onBack={() => setPanel(undefined)}
              />
              {panel === "wage" && (
                <RecordWage
                  jobId={receiptJob}
                  onSaved={() => refreshMoney("diary")}
                />
              )}
              {panel === "language" && (
                <LanguagePreferences onClose={() => setPanel(undefined)} />
              )}
              {panel === "pending" && (
                <PendingChanges
                  onUpdated={refreshDashboard}
                  onSpeak={() => {
                    setPanel(undefined);
                    tool("speak");
                  }}
                />
              )}
              {panel === "name" && (
                <EditName onClose={() => setPanel(undefined)} />
              )}
              {panel === "logout" && (
                <>
                  <Label>Sign out on this device?</Label>
                  <ShellButton label="Log out" primary onPress={logout} />
                  <ShellButton
                    label="Cancel"
                    onPress={() => setPanel(undefined)}
                  />
                </>
              )}
            </ScrollView>
          </View>
        </Modal>
      )}
      {appActions.workflow && (
        <WorkflowPanel
          key={
            appActions.workflow.kind +
            ("id" in appActions.workflow ? appActions.workflow.id || "" : "")
          }
          panel={appActions.workflow}
          destination={appActions.destination}
          onDestination={appActions.setDestination}
          onClose={() => appActions.setWorkflow(null)}
          onAction={onAction}
          onReset={appActions.reset}
        />
      )}
    </View>
  );
}

function LanguagePreferences({
  onClose,
}: {
  onClose: () => void;
}) {
  const { locale } = useLocale();
  const autoSpeak = useAutomaticVoiceReplies();
  const {
    savePreferences,
    preferenceBusy,
    preferenceError,
    serverPreferences,
    acceptLanguage,
  } = useWorkspace();
  const languages = [
    ["ur", "اردو"],
    ["en", "English"],
    ["pa", "پنجابی"],
  ] as const;
  const [heard, setHeard] = useState("");
  const [manual, setManual] = useState(false);
  const [draft, setDraft] = useState("");
  const [saved, setSaved] = useState(false);
  const [reply, setReply] = useState<{ locale: Locale; text: string }>();
  const [issue, setIssue] = useState("");
  const [busy, setBusy] = useState(false);
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  async function applyLanguage(value: string, signal: AbortSignal) {
    const result = await selectLanguageByName(value, locale, signal);
    signal.throwIfAborted();
    const language = result.status === "success" && result.ui_preferences?.language;
    if (language) acceptLanguage(language);
    return { language, message: result.message };
  }

  const conversation = useOnboardingVoice({
    autoSpeak,
    onRecording: async ({ audio, extension }, signal) => {
      setSaved(false);
      setReply(undefined);
      setHeard("");
      const transcript = await transcribe(audio, extension, locale, signal);
      signal.throwIfAborted();
      const text = transcript.text?.trim().slice(0, 80);
      if (transcript.status === "no_speech" || (transcript.status === "ok" && !text)) return { kind: "miss" };
      if (transcript.status !== "ok") {
        return { kind: "error", message: "Speech recognition is unavailable. Try again or type your answer." };
      }
      setHeard(text);
      const { language, message } = await applyLanguage(text, signal);
      const answerLanguage = language || locale;
      const answer = message || translate(language ? "Your language is set." : "Say Urdu, English or Punjabi.", answerLanguage);
      setReply({ locale: answerLanguage, text: answer });
      setSaved(!!language);
      return { kind: "reply", reply: { text: answer, locale: answerLanguage }, done: !!language };
    },
  });

  async function saveTypedLanguage() {
    const value = draft.trim();
    if (!value || request.current || preferenceBusy) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    setIssue("");
    try {
      const { language, message } = await applyLanguage(value, controller.signal);
      if (language) onClose();
      else setIssue(message || "Say Urdu, English or Punjabi.");
    } catch (error) {
      if (!controller.signal.aborted) setIssue(messageForIssue(error));
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return (
    <>
      {serverPreferences.state === "error" && <ShellError retry={serverPreferences.refresh} />}
      {preferenceError && <ShellError label="The change could not be verified. Try the action again." />}
      {!!heard && <ConversationBubble heard lines={[heard]} />}
      <ConversationBubble lines={[reply?.locale === locale ? reply.text : translate("Say Urdu, English or Punjabi.", locale)]} />
      {!!conversation.feedback && <ConversationBubble lines={[conversation.feedback]} />}
      {!!issue && <ShellError label={issue} />}
      {conversation.available && !manual && (!saved || conversation.phase !== "idle") && (
        <ConversationMic conversation={conversation} disabled={busy || preferenceBusy} />
      )}
      {saved && conversation.phase === "idle" && <ShellButton label="Done" onPress={onClose} />}
      {conversation.available && (
        <ConversationAlternative manual={manual} onPress={() => {
          conversation.stop();
          conversation.clearFeedback();
          setManual(!manual);
          if (manual) setSaved(false);
        }} />
      )}
      {(manual || !conversation.available) && (
        <>
          {languages.map(([code, label]) => (
            <ShellButton
              key={code}
              label={label}
              selected={locale === code}
              disabled={preferenceBusy || busy}
              onPress={() =>
                void savePreferences({ language: code, script: "native" }).then((result) => {
                  if (result) onClose();
                })
              }
            />
          ))}
          <ShellInput
            label="Type your language"
            value={draft}
            editable={!busy && !preferenceBusy}
            onChangeText={setDraft}
            maxLength={80}
            onSubmitEditing={() => void saveTypedLanguage()}
          />
          <ShellButton
            label="Save answer"
            primary
            disabled={busy || preferenceBusy || !draft.trim()}
            onPress={() => void saveTypedLanguage()}
          />
        </>
      )}
    </>
  );
}

function PendingChanges({
  onUpdated,
  onSpeak,
}: {
  onUpdated: () => void;
  onSpeak: () => void;
}) {
  const { locale } = useLocale();
  const { acceptLanguage, serverPreferences } = useWorkspace();
  const remote = useRemote(getPendingChanges, true, locale);
  const [issue, setIssue] = useState("");
  const [notice, setNotice] = useState<{ locale: Locale; text: string }>();
  const [busy, setBusy] = useState(false);
  const request = useRef<AbortController | null>(null);
  const keys = useRef(new Map<string, string>());
  useEffect(() => () => request.current?.abort(), []);
  async function decide(change: PendingChange, approved: boolean) {
    if (request.current) return;
    const active = new AbortController();
    request.current = active;
    const item = change.confirmation_id + String(approved);
    const key = keys.current.get(item) ?? newIdempotencyKey();
    keys.current.set(item, key);
    setBusy(true);
    setIssue("");
    setNotice(undefined);
    try {
      const result = await decidePendingChange(
        change,
        approved,
        key,
        active.signal,
      );
      if (active.signal.aborted) return;
      const changedLanguage = approved && change.change.kind === "language_set" && result.status === "success";
      const resultLanguage = changedLanguage ? result.ui_preferences?.language : undefined;
      if (resultLanguage) acceptLanguage(resultLanguage);
      else if (changedLanguage) serverPreferences.refresh();
      setNotice({ locale: resultLanguage ?? locale, text: result.message });
      remote.refresh();
      onUpdated();
    } catch (error) {
      if (active.signal.aborted) return;
      setIssue(
        error instanceof ApiError && error.status === 403
          ? "Open Speak to review a voice change."
          : messageForIssue(error),
      );
      if (
        error instanceof ApiError &&
        (error.status === 404 || error.status === 410)
      )
        remote.refresh();
    } finally {
      request.current = null;
      if (!active.signal.aborted) setBusy(false);
    }
  }
  return (
    <>
      {remote.state === "loading" && (
        <Label accessibilityLiveRegion="polite">Loading…</Label>
      )}
      {remote.state === "error" && <ShellError retry={remote.refresh} />}
      {!!issue && <Label accessibilityLiveRegion="polite">{issue}</Label>}
      {notice?.locale === locale && <Label translateContent={false} accessibilityLiveRegion="polite">{notice.text}</Label>}
      {remote.data?.pending_actions.length === 0 && (
        <Label>No pending changes.</Label>
      )}
      {remote.data?.pending_actions.map((change) => (
        <ShellCard key={change.confirmation_id}>
          <Label translateContent={false}>
            {change.change.summary_for_user}
          </Label>
          <ShellButton
            label="Approve change"
            primary
            disabled={busy}
            onPress={() => void decide(change, true)}
          />
          <ShellButton
            label="Decline change"
            disabled={busy}
            onPress={() => void decide(change, false)}
          />
        </ShellCard>
      ))}
      <ShellButton label="Speak" onPress={onSpeak} />
    </>
  );
}

function EditName({ onClose }: { onClose: () => void }) {
  const { worker } = useWorkspace();
  const [draft, setDraft] = useState(worker.data?.display_name ?? "");
  const [issue, setIssue] = useState("");
  const [busy, setBusy] = useState(false);
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);
  async function save() {
    if (!worker.data || request.current || !draft.trim()) return;
    const active = new AbortController();
    request.current = active;
    setBusy(true);
    setIssue("");
    try {
      await changeName(draft.trim(), worker.data.version, active.signal);
      if (!active.signal.aborted) {
        worker.refresh();
        onClose();
      }
    } catch (error) {
      if (!active.signal.aborted) {
        setIssue(messageForIssue(error));
        if (error instanceof ApiError && error.status === 409) worker.refresh();
      }
    } finally {
      request.current = null;
      if (!active.signal.aborted) setBusy(false);
    }
  }
  return (
    <>
      {worker.state === "loading" && (
        <Label accessibilityLiveRegion="polite">Loading…</Label>
      )}
      {worker.state === "error" && <ShellError retry={worker.refresh} />}
      {worker.data === null && <Label>Profile unavailable.</Label>}
      <ShellInput
        label="Full Name"
        value={draft}
        onChangeText={setDraft}
        editable={!busy}
        maxLength={80}
      />
      {!!issue && <ShellError label={issue} />}
      <ShellButton
        label="Save details"
        primary
        disabled={busy || !worker.data || !draft.trim()}
        onPress={() => void save()}
      />
    </>
  );
}

function useFixedDimensions() {
  const { width, height } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const frameWidth = Math.min(width, 520);
  const scale = frameWidth / 390;
  const viewportHeight = (height - insets.top - insets.bottom) / scale;
  return {
    frameWidth,
    scale,
    viewportHeight,
    height: Math.max(732, viewportHeight),
  };
}

function FixedCanvas({ children }: { children: React.ReactNode }) {
  const { frameWidth, scale, height } = useFixedDimensions();
  return (
    <View
      style={{ width: frameWidth, height: height * scale, overflow: "hidden" }}
    >
      <View
        style={{
          position: "absolute",
          top: 0,
          left: 0,
          width: 390,
          height,
          transform: [{ scale }],
          transformOrigin: "top left",
        }}
      >
        {children}
      </View>
    </View>
  );
}

function AuthenticatedRoutes({
  request,
  setRequest,
  height,
}: {
  request: RequestedRoute;
  setRequest: React.Dispatch<React.SetStateAction<RequestedRoute>>;
  height: number;
}) {
  const { status, session } = useAuth();
  const [showLogin, setShowLogin] = useState(false);
  const { locale, setLocale } = useLocale();
  const scroll = useRef<React.ComponentRef<typeof ScrollView>>(null);
  const scrollToTop = useCallback(
    () => scroll.current?.scrollTo({ y: 0, animated: false }),
    [],
  );
  const loginAgain = useCallback(
    () => setRequest({ target: { screen: "login" } }),
    [setRequest],
  );
  const fixedHeight = useFixedDimensions().height;
  useEffect(() => {
    scrollToTop();
  }, [status, showLogin, scrollToTop]);
  const target = request.target?.screen;
  const needsLogin =
    showLogin || (target !== undefined && target !== "welcome");
  const chooseLanguage = useCallback((language: Locale) => {
    setRequest((old) => ({ ...old, language, explicitLanguage: language, voice: false }));
  }, [setRequest]);
  useLayoutEffect(() => {
    if (status === "signed_out" && request.language) setLocale(request.language);
  }, [status, request.language, setLocale]);
  function returnToWelcome() {
    setShowLogin(false);
    setRequest((old) => ({ language: old.language }));
  }
  usePreviewBridge(
    {
      screen: needsLogin ? "login" : "welcome",
      locale,
      canGoBack: needsLogin,
      hasOverlay: false,
    },
    {
      navigate: (screen) => {
        if (screen === "welcome") returnToWelcome();
        else setRequest((old) => ({ language: old.language, target: { screen } }));
      },
      language: chooseLanguage,
      back: returnToWelcome,
    },
    status === "signed_out",
  );
  function startLogin(register = false, voice = false) {
    setRequest((old) => ({
      ...old,
      register,
      voice,
      language: voice ? undefined : old.language,
      explicitLanguage: voice ? undefined : old.explicitLanguage,
    }));
    setShowLogin(true);
  }

  return (
    <ScrollView
      ref={scroll}
      keyboardShouldPersistTaps="handled"
      bounces={false}
      showsVerticalScrollIndicator={!isPreviewFrame()}
      contentContainerStyle={s.scrollContent}
    >
      <View style={s.canvas}>
        {status === "loading" ? (
          <View style={{ padding: 24 }}>
            <Label accessibilityLiveRegion="polite">Loading…</Label>
          </View>
        ) : status === "signed_in" ? (
          <SignedInShell
            key={session?.uid}
            height={height}
            intent={request}
            requestLanguage={chooseLanguage}
            scrollToTop={scrollToTop}
            loginAgain={loginAgain}
          />
        ) : needsLogin ? (
          <>
            <LoginScreen
              notice={request.voice ? "Sign in to select your language by voice." : undefined}
              minHeight={height}
              registerFirst={!!request.register}
              onBack={returnToWelcome}
            />
          </>
        ) : (
          <FixedCanvas>
            <LocaleContext.Provider value={{ locale, setLocale: chooseLanguage }}>
              <Welcome
                height={fixedHeight}
                onContinue={() => startLogin()}
                onRegister={() => startLogin(true)}
                onVoice={() => startLogin(false, true)}
              />
            </LocaleContext.Provider>
          </FixedCanvas>
        )}
      </View>
    </ScrollView>
  );
}

const languageStorageKey = "haqmera.language.v1";
function storedLanguage(): Locale | undefined {
  try {
    const stored =
      typeof localStorage === "undefined"
        ? null
        : localStorage.getItem(languageStorageKey);
    return stored === "en" || stored === "pa" || stored === "ur"
      ? stored
      : undefined;
  } catch {
    return undefined;
  }
}

function AppFrame({
  request,
  setRequest,
}: {
  request: RequestedRoute;
  setRequest: React.Dispatch<React.SetStateAction<RequestedRoute>>;
}) {
  const insets = useSafeAreaInsets();
  const dimensions = useWindowDimensions();
  const height = Math.max(732, dimensions.height - insets.top - insets.bottom);
  return (
    <View
      style={[
        s.app,
        { paddingTop: insets.top, paddingBottom: insets.bottom },
      ]}
    >
      <StatusBar hidden />
      <AuthenticatedRoutes
        request={request}
        setRequest={setRequest}
        height={height}
      />
    </View>
  );
}

export default function App() {
  const [request, setRequest] = useState<RequestedRoute>(() => {
    const parsed =
      typeof window === "undefined"
        ? {}
        : parseDestination(window.location.href);
    return {
      target: parsed.destination,
      language: parsed.language ?? storedLanguage(),
      explicitLanguage: parsed.language,
    };
  });
  const [locale, updateLocale] = useState<Locale>(
    () => request.language ?? "ur",
  );
  const setLocale = useCallback((next: Locale) => {
    updateLocale(next);
    try {
      if (typeof localStorage !== "undefined")
        localStorage.setItem(languageStorageKey, next);
    } catch {}
  }, []);
  const [loaded, error] = useFonts({
    Inter_400Regular,
    Inter_500Medium,
    Inter_600SemiBold,
    Inter_700Bold,
    NotoNaskhArabic: require("./assets/NotoNaskhArabic.ttf"),
    ...MaterialCommunityIcons.font,
  });
  const onSignOut = useCallback(() => {
    setRequest({});
    if (typeof window !== "undefined") {
      const url = new URL(window.location.href);
      url.pathname = "/";
      url.search = "";
      url.hash = "";
      window.history.replaceState(null, "", url);
    }
  }, []);
  useLayoutEffect(() => {
    if (Platform.OS === "web") {
      document.documentElement.lang = localeTag(locale);
      document.documentElement.dir = locale === "en" ? "ltr" : "rtl";
    }
  }, [locale]);

  useEffect(() => {
    function handle(url: string) {
      const parsed = parseDestination(url);
      setRequest({
        target: parsed.destination,
        language: parsed.language,
        explicitLanguage: parsed.language,
      });
    }
    if (Platform.OS !== "web")
      void Linking.getInitialURL()
        .then((url) => {
          if (url) handle(url);
        })
        .catch(() => undefined);
    else {
      try {
        localStorage.removeItem("haqmera-local-preview-v1");
      } catch {}
    }
    const listener = Linking.addEventListener("url", ({ url }) => handle(url));
    const pop = () => handle(window.location.href);
    if (Platform.OS === "web") window.addEventListener("popstate", pop);
    return () => {
      listener.remove();
      if (Platform.OS === "web") window.removeEventListener("popstate", pop);
    };
  }, []);

  if (!loaded && !error) return <LoadingScreen locale={locale} />;
  return (
    <SafeAreaProvider>
      <LocaleContext.Provider value={{ locale, setLocale }}>
        <WorkspaceProvider onSignOut={onSignOut}>
          <AppFrame request={request} setRequest={setRequest} />
        </WorkspaceProvider>
      </LocaleContext.Provider>
    </SafeAreaProvider>
  );
}

const s = StyleSheet.create({
  app: { flex: 1, backgroundColor: "#f9f5f0" },
  scrollContent: { alignItems: "center" },
  sky: { position: "absolute", top: 0, right: 0, width: 390, height: 230 },
  sun: {
    position: "absolute",
    top: 64,
    left: -40,
    width: 350,
    height: 145,
    borderRadius: 130,
    opacity: 0.75,
  },
  waves: { position: "absolute", left: 0, right: 0, overflow: "hidden" },
  heroWaves: { top: 153, height: 43 },
  footerWaves: { bottom: 0, height: 56 },
  wave: { position: "absolute", width: 440, height: 78, borderRadius: 200 },
  heroOrange: {
    left: 218,
    top: 29,
    transform: [{ rotate: "-21deg" }],
    borderTopWidth: 1,
    borderColor: "#ffffffde",
  },
  heroGreen: {
    left: 92,
    top: 25,
    transform: [{ rotate: "-10deg" }],
    borderTopWidth: 2,
    borderColor: "#fffdf4",
  },
  heroPale: {
    left: -124,
    top: 39,
    backgroundColor: "#fbf7f0",
    transform: [{ rotate: "4deg" }],
  },
  footerOrange: {
    left: -490,
    top: -280,
    width: 700,
    height: 700,
    borderRadius: 350,
    transform: [{ scaleY: 0.2 }],
  },
  footerGreen: {
    left: 160,
    top: -280,
    width: 700,
    height: 700,
    borderRadius: 350,
    transform: [{ scaleY: 0.2 }],
    opacity: 0.83,
  },
  profileTitle: {
    fontFamily: bold,
    fontSize: 23.5,
    letterSpacing: -1.15,
    lineHeight: 30,
  },
  briefing: { flexDirection: "row", alignItems: "center", gap: 10, minHeight: 113 },
  briefingText: { flex: 1, minWidth: 0 },
  briefingArt: { width: "47%", height: 113 },
  homeHeader: {
    zIndex: 2,
    marginTop: 6,
    marginHorizontal: 21,
    minHeight: 44,
    flexDirection: "row",
    alignItems: "center",
  },
  smallAvatar: {
    width: 35,
    height: 35,
    borderRadius: 18,
    overflow: "hidden",
    backgroundColor: "#cec2af",
  },
  smallAvatarArt: {
    width: 35,
    height: 35,
  },
  headerIdentity: { marginHorizontal: 8, flex: 1, minWidth: 0, gap: 1 },
  date: {
    fontFamily: semibold,
    fontSize: 10,
    color: "#868783",
    letterSpacing: -0.3,
  },
  occupation: {
    fontFamily: semibold,
    fontSize: 11.2,
    color: "#080b08",
    letterSpacing: -0.45,
  },
  language: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    width: 54,
    height: 29,
    borderRadius: 18,
    backgroundColor: "#ffffffeb",
    gap: 3,
    borderWidth: 0.6,
    borderColor: "#fff",
    boxShadow: "0px 1px 1px #667b7d12",
  },
  urdu: { fontSize: 12.5, fontWeight: "700", color: "#080b08" },
  notification: {
    width: 31,
    height: 31,
    borderRadius: 17,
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
  greetingTitle: {
    fontFamily: bold,
    fontSize: 19,
    letterSpacing: -0.6,
    lineHeight: 24,
  },
  greetingToggle: { flexDirection: "row", alignItems: "center", gap: 4, minHeight: 44 },
  monthLabel: {
    fontFamily: medium,
    fontSize: 11.6,
    color: "#f1f7f1",
    letterSpacing: -0.25,
  },
  received: {
    fontFamily: bold,
    fontSize: 32,
    color: "#fff",
    letterSpacing: -1.2,
    lineHeight: 38,
  },
  paymentBars: {
    flexDirection: "row",
    gap: 3,
    height: 25,
    alignItems: "flex-end",
    marginTop: 6,
  },
  paymentBar: { flex: 1, borderRadius: 2.2 },
  legend: { flexDirection: "row", alignItems: "center", marginTop: 6, gap: 5 },
  legendSwatch: { width: 9, height: 9, borderRadius: 2 },
  legendLabel: { fontSize: 9.5, color: "#f5f8f0", letterSpacing: -0.15 },
  monthRule: { height: 0.75, backgroundColor: "#98ada16b", marginTop: 9 },
  todayRow: { flexDirection: "row", marginTop: 6 },
  todayColumn: { flex: 1 },
  todayLabel: {
    fontFamily: medium,
    fontSize: 11.5,
    color: "#c2cec6",
    lineHeight: 14,
  },
  todayAmount: {
    fontFamily: semibold,
    fontSize: 17,
    color: "#f6f9f5",
    letterSpacing: -0.5,
    lineHeight: 22,
  },
  micCircle: {
    width: 43,
    height: 43,
    borderRadius: 24,
    backgroundColor: "#002c1e",
    alignItems: "center",
    justifyContent: "center",
  },
  speakTitle: {
    fontFamily: bold,
    fontSize: 16,
    letterSpacing: -0.65,
    color: "#080f02",
  },
  quickButton: {
    flex: 1,
    minWidth: 0,
    minHeight: 46,
    padding: 8,
    borderRadius: 16,
    backgroundColor: "#ffffffad",
    borderWidth: 0.65,
    borderColor: "#dedbd7",
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 13,
  },
  quickLabel: {
    flexShrink: 1,
    fontFamily: semibold,
    fontSize: 13.3,
    letterSpacing: -0.65,
    color: "#090d09",
  },
  tool: {
    minWidth: 0,
    minHeight: 60,
    flex: 1,
    padding: 5,
    borderRadius: 16,
    backgroundColor: "#ffffff80",
    borderWidth: 0.6,
    borderColor: "#e5e1db",
    alignItems: "center",
    justifyContent: "center",
    gap: 5,
  },
  toolLabel: {
    width: "100%",
    fontFamily: semibold,
    fontSize: 10.7,
    color: "#090d09",
    letterSpacing: -0.4,
  },
  navItem: {
    flex: 1,
    alignItems: "center",
    justifyContent: "center",
    gap: 1,
    height: 54,
  },
  navLabel: {
    fontFamily: medium,
    fontSize: 11.1,
    color: "#e5e8dc",
    letterSpacing: -0.5,
  },
  centralNav: { flex: 1.15, alignItems: "center", justifyContent: "center" },
  centralMic: {
    width: 49,
    height: 49,
    borderRadius: 26,
    backgroundColor: "#d9ff43",
    alignItems: "center",
    justifyContent: "center",
  },
  canvas: {
    width: "100%",
    maxWidth: 520,
    position: "relative",
    direction: "ltr",
    backgroundColor: "#faf6f0",
  },
  modalRoot: {
    flex: 1,
    justifyContent: "flex-end",
    backgroundColor: "#032d1d77",
  },
  sheet: {
    flexGrow: 0,
    maxHeight: "88%",
    width: "100%",
    maxWidth: 520,
    alignSelf: "center",
    backgroundColor: "#fffbf4",
    borderTopLeftRadius: 22,
    borderTopRightRadius: 22,
  },
  sheetContent: { padding: 18, gap: 12, paddingBottom: 30 },
  headerTouch: {
    minWidth: 44,
    minHeight: 44,
    alignItems: "center",
    justifyContent: "center",
  },
  ledgerCard: { borderRadius: 16, overflow: "hidden", padding: 16, gap: 5 },
  callout: {
    minHeight: 60,
    overflow: "hidden",
    borderRadius: 16,
    alignItems: "center",
    paddingHorizontal: 14,
    gap: 14,
  },
  actionRow: { gap: 10 },
  tabBar: {
    minHeight: 60,
    borderRadius: 32,
    overflow: "hidden",
    alignItems: "center",
    paddingHorizontal: 8,
  },
});
