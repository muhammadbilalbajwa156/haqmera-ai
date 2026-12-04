import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
} from "react";
import { ApiError } from "./api/client";
import { subscribeMoneyRefresh } from "./api/money";
import { AuthProvider, useAuth } from "./api/session";
import {
  getJobs,
  getPreferences,
  getProfile,
  updatePreferences,
  type PreferencesPatch,
  type ServerPreferences,
} from "./api/shell";
import { forgetFiles } from "./device";
import type { Locale } from "./locale";
import {
  emptyProfile,
  initialPreferences,
  localToday,
  type Attachment,
  type CaseFile,
  type Preferences,
  type WageEntry,
} from "./model";

type Remote<T> =
  | { state: "loading" | "error"; data?: undefined; error?: unknown }
  | { state: "ready"; data: T; error?: undefined };

/** Screen-scoped reads discard in-flight responses on refresh, navigation or account change. */
export function useRemote<T>(
  load: (signal: AbortSignal) => Promise<T>,
  enabled = true,
  scope?: string,
) {
  const [result, setResult] = useState<{ scope?: string; remote: Remote<T> }>();
  const [revision, setRevision] = useState(0);
  const active = useRef<AbortController | undefined>(undefined);
  const refresh = useCallback(() => {
    active.current?.abort();
    setRevision((value) => value + 1);
  }, []);
  const replace = useCallback((data: T) => {
    active.current?.abort();
    setResult({ scope, remote: { state: "ready", data } });
  }, [scope]);
  useEffect(() => {
    if (!enabled) return;
    const request = new AbortController();
    active.current = request;
    setResult(undefined);
    load(request.signal).then(
      (data) => {
        if (!request.signal.aborted) setResult({ scope, remote: { state: "ready", data } });
      },
      (error: unknown) => {
        if (!request.signal.aborted) setResult({ scope, remote: { state: "error", error } });
      },
    );
    return () => {
      request.abort();
      if (active.current === request) active.current = undefined;
    };
  }, [load, enabled, revision, scope]);
  const remote = enabled && result?.scope === scope ? result?.remote : undefined;
  return { ...(remote ?? { state: "loading" as const }), refresh, replace };
}

function clientPreferences(value: ServerPreferences): Preferences {
  return {
    quiet: value.quiet_mode,
    greetings: value.auto_greeting && value.greeting_frequency !== "off",
    voice: value.assistant_voice,
    reader: value.accessibility_mode === "screen_reader",
    contrast: false,
  };
}

function useWorkspaceState() {
  const { status, logout } = useAuth();
  const signedIn = status === "signed_in";
  const worker = useRemote(asyncReadProfile, signedIn);
  const jobs = useRemote(getJobs, signedIn);
  const serverPreferences = useRemote(getPreferences, signedIn);
  const { refresh: refreshWorker } = worker;
  const { refresh: refreshJobs } = jobs;
  const { refresh: refreshPreferences, replace: replacePreferences } = serverPreferences;
  useEffect(() => {
    if (!signedIn) return;
    return subscribeMoneyRefresh((change) => {
      if (change === "profile") refreshWorker();
      if (change === "employment") refreshJobs();
      if (change === "preferences") refreshPreferences();
    });
  }, [signedIn, refreshWorker, refreshJobs, refreshPreferences]);
  const [preferenceWrite, setPreferenceWrite] = useState<{
    base: ServerPreferences | undefined;
    saved: ServerPreferences;
  }>();
  const readPreferences = useRef(serverPreferences.data?.preferences);
  readPreferences.current = serverPreferences.data?.preferences ?? readPreferences.current;
  const preferenceValue =
    preferenceWrite?.base === readPreferences.current
      ? (preferenceWrite?.saved ?? readPreferences.current)
      : readPreferences.current;
  const preferences = preferenceValue
    ? clientPreferences(preferenceValue)
    : initialPreferences;
  const [preferenceError, setPreferenceError] = useState(false);
  const [preferenceBusy, setPreferenceBusy] = useState(false);
  const prefRequest = useRef<AbortController | null>(null);

  const [entries, setEntries] = useState<WageEntry[]>([]);
  const [cases, setCases] = useState<CaseFile[]>([]);
  const [attachments, setAttachments] = useState<Attachment[]>([]);
  const [contract, setContract] = useState("");
  const [month, setMonth] = useState(() => localToday().slice(0, 7));
  const [diaryTab, setDiaryTab] = useState("daily");
  const [caseId, setCaseId] = useState("");
  const [recordId, setRecordId] = useState("");
  const attachmentsRef = useRef(attachments);
  attachmentsRef.current = attachments;
  useEffect(
    () => () => {
      forgetFiles(attachmentsRef.current.map((file) => file.uri));
      prefRequest.current?.abort();
    },
    [],
  );

  const primary = jobs.data?.find((job) => job.is_primary);
  const legacy = worker.data?.employment;
  const profile = {
    ...emptyProfile,
    fullName: worker.data?.display_name ?? "",
    occupation: primary?.occupation ?? legacy?.occupation ?? "",
    location: primary?.district ?? legacy?.city ?? "",
    dailyWage: primary?.wage_amount_pkr ?? legacy?.agreed_rate_pkr ?? "",
    workingHours:
      primary?.hours_per_day ?? legacy?.standard_hours_per_day ?? "",
    paymentSchedule: primary?.payment_schedule ?? "",
  };

  const savePreferences = useCallback(async (patch: PreferencesPatch) => {
    if (prefRequest.current) return false;
    const request = new AbortController();
    prefRequest.current = request;
    setPreferenceBusy(true);
    setPreferenceError(false);
    try {
      const result = await updatePreferences(patch, request.signal);
      if (request.signal.aborted) return false;
      setPreferenceWrite(undefined);
      replacePreferences(result);
      return result.preferences;
    } catch {
      if (!request.signal.aborted) setPreferenceError(true);
      return false;
    } finally {
      prefRequest.current = null;
      if (!request.signal.aborted) setPreferenceBusy(false);
    }
  }, [replacePreferences]);

  const acceptLanguage = useCallback((language: Locale) => {
    const base = readPreferences.current;
    if (base) {
      setPreferenceWrite((previous) => ({
        base,
        saved: {
          ...(previous?.base === base ? previous.saved : base),
          language,
          language_confirmed: true,
          script: "native",
        },
      }));
    }
    refreshPreferences();
  }, [refreshPreferences]);

  // Settings in the other module still consume the workspace-shaped preferences.
  function setPreferences(update: React.SetStateAction<Preferences>) {
    const next = typeof update === "function" ? update(preferences) : update;
    const patch: PreferencesPatch = {};
    if (next.quiet !== preferences.quiet) patch.quiet_mode = next.quiet;
    if (next.greetings !== preferences.greetings) {
      patch.auto_greeting = next.greetings;
      if (next.greetings && preferenceValue?.greeting_frequency === "off")
        patch.greeting_frequency = "once_per_day";
    }
    if (next.reader !== preferences.reader)
      patch.accessibility_mode = next.reader ? "screen_reader" : "standard";
    if (next.voice === "female" || next.voice === "male")
      patch.assistant_voice = next.voice;
    if (Object.keys(patch).length) void savePreferences(patch);
  }

  function reset(_empty = true) {
    const filesCleared = forgetFiles(
      attachmentsRef.current.map((file) => file.uri),
    );
    logout();
    return filesCleared;
  }

  return {
    worker,
    jobs,
    serverPreferences,
    preferenceValue,
    preferenceBusy,
    preferenceError,
    savePreferences,
    acceptLanguage,
    profile,
    preferences,
    setPreferences,
    signedIn,
    setSignedIn: (value: boolean) => {
      if (!value) logout();
    },
    registered: !!worker.data?.onboarding_completed,
    remember: false,
    storageError: false,
    entries,
    setEntries,
    cases,
    setCases,
    attachments,
    setAttachments,
    contract,
    setContract,
    includeExamples: false,
    month,
    setMonth,
    diaryTab,
    setDiaryTab,
    caseId,
    setCaseId,
    recordId,
    setRecordId,
    reset,
  };
}

async function asyncReadProfile(signal: AbortSignal) {
  try {
    return await getProfile(signal);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

type Workspace = ReturnType<typeof useWorkspaceState>;
const Context = createContext<Workspace | null>(null);
function WorkspaceSession({ children }: { children: React.ReactNode }) {
  return (
    <Context.Provider value={useWorkspaceState()}>{children}</Context.Provider>
  );
}

function AccountWorkspace({ revision, children }: { revision: number; children: React.ReactNode }) {
  const { session } = useAuth();
  return <WorkspaceSession key={`${revision}:${session?.uid ?? ""}`}>{children}</WorkspaceSession>;
}

export function WorkspaceProvider({ children, onSignOut }: { children: React.ReactNode; onSignOut: () => void }) {
  const [revision, setRevision] = useState(0);
  const reset = useCallback(() => {
    setRevision((value) => value + 1);
    onSignOut();
  }, [onSignOut]);
  return (
    <AuthProvider onSignOut={reset}>
      <AccountWorkspace revision={revision}>{children}</AccountWorkspace>
    </AuthProvider>
  );
}
export function useWorkspace() {
  const value = useContext(Context);
  if (!value) throw new Error("WorkspaceProvider is required");
  return value;
}
