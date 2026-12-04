import { useEffect, useRef, useState } from "react";
import { Linking, Platform } from "react-native";
import { useLocale, translate } from "./locale";
import { speak } from "./onboardingVoice";
import { useWorkspace } from "./workspace";
import type { Screen } from "./model";
import { pickFile, downloadText } from "./device";
import { moneyAction, type Workflow } from "./panels";
import { subscribeMoneyRefresh } from "./api/money";
import type { PageAction } from "./pages";

export function useActions({
  navigate,
}: {
  navigate: (s: Screen) => void;
  edit: () => void;
}) {
  type Refreshable = { refresh: () => void };
  const w = useWorkspace() as ReturnType<typeof useWorkspace> & {
    worker?: Refreshable; jobs?: Refreshable; serverPreferences?: Refreshable;
  };
  const refreshProfile = w.worker?.refresh;
  const refreshJobs = w.jobs?.refresh;
  const refreshPreferences = w.serverPreferences?.refresh;
  useEffect(() => subscribeMoneyRefresh((change) => {
    if (change === "profile" || change === "employment") refreshProfile?.();
    if (change === "employment") refreshJobs?.();
    if (change === "preferences") refreshPreferences?.();
  }), [refreshProfile, refreshJobs, refreshPreferences]);
  const { locale } = useLocale();
  const T = (text: string) => translate(text, locale);
  const [workflow, setWorkflow] = useState<Workflow | null>(null);
  const [destination, setDestination] = useState("Labour Office Lahore");
  const [coords, setCoords] = useState<{
    latitude: number;
    longitude: number;
  } | null>(null);
  const playback = useRef<AbortController | null>(null);
  useEffect(() => {
    if (w.preferences.quiet) playback.current?.abort();
  }, [w.preferences.quiet]);
  useEffect(() => () => playback.current?.abort(), [locale]);
  function info(
    title: string,
    body: string | string[],
    action?: PageAction,
    actionLabel?: string,
  ) {
    setWorkflow({ kind: "info", title, body, action, actionLabel });
  }
  function say(text: string) {
    if (w.preferences.quiet) {
      info(
        "Privacy & Quiet Mode",
        "Quiet mode is on. Turn it off in Profile & Settings to play audio.",
      );
      return;
    }
    playback.current?.abort();
    playback.current = speak(text, locale, () => info("Voice service", "Audio is not available on this device."));
  }
  async function open(url: string) {
    try {
      await Linking.openURL(url);
    } catch {
      info("Maps", "External service could not be opened.");
    }
  }
  async function download(name: string, text: string, mime = "text/plain") {
    try {
      await downloadText(name, text, mime);
    } catch {
      info("Download Report", "Download is not available on this device.");
    }
  }
  async function attach(caseId: string) {
    try {
      const file = await pickFile();
      if (!file) return;
      w.setAttachments((v) => [
        ...v,
        {
          id: `file-${Date.now()}`,
          name: file.name,
          uri: file.uri,
          mimeType: file.mimeType ?? "application/octet-stream",
          caseId,
        },
      ]);
      info(
        "Documents",
        "Evidence added to this preview.",
        "documents",
        "Documents",
      );
    } catch {
      info("Documents", "File must be an image or PDF up to 10 MB.");
    }
  }
  function onAction(action: PageAction, id?: string) {
    const money = moneyAction(action, id);
    if (money) {
      setWorkflow(money);
      return;
    }
    const selected =
      w.cases.find((c) => c.id === (id ?? w.caseId)) ?? w.cases[0];
    const needsCase = [
      "caseDetails",
      "evidence",
      "reference",
      "followup",
      "downloadCase",
    ].includes(action);
    if (needsCase && !selected) {
      info("My Cases", "Select a case first.", "openCase", "Open Case");
      return;
    }
    switch (action) {
      case "caseList":
        setWorkflow({ kind: "caseList" });
        break;
      case "openCase":
        navigate("cases");
        setWorkflow({ kind: "caseNew" });
        break;
      case "caseDetails":
        setWorkflow({ kind: "caseDetails", id: selected!.id });
        break;
      case "evidence":
        void attach(selected!.id);
        break;
      case "reference":
        setWorkflow({ kind: "reference", id: selected!.id });
        break;
      case "followup":
        setWorkflow({ kind: "followup", id: selected!.id });
        break;
      case "downloadCase":
        void download(
          `${selected!.reference}.txt`,
          [
            T("Local preview"),
            selected!.reference,
            T(selected!.title),
            T(selected!.details),
            `${T("Official reference")}: ${selected!.officialReference || T("Not provided")}`,
            `${T("Follow-up date")}: ${selected!.followUp || T("Not provided")}`,
            T("Attachments"),
            ...w.attachments
              .filter((a) => a.caseId === selected!.id)
              .map((a) => a.name),
          ].join("\n"),
        );
        break;
      case "mapSearch":
        setWorkflow({ kind: "destination" });
        break;
      case "mapOpen":
        void open(
          `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(destination)}`,
        );
        break;
      case "mapDirections":
        void open(
          `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(destination)}${coords ? `&origin=${coords.latitude},${coords.longitude}` : ""}`,
        );
        break;
      case "location":
        if (Platform.OS === "web" && navigator.geolocation) {
          navigator.geolocation.getCurrentPosition(
            (position) =>
              setCoords({
                latitude: position.coords.latitude,
                longitude: position.coords.longitude,
              }),
            () =>
              info(
                "Use My Location",
                "Location unavailable. You can still choose a destination and open Google Maps.",
              ),
            { enableHighAccuracy: false, timeout: 12000, maximumAge: 60000 },
          );
        } else
          info(
            "Use My Location",
            "Google Maps will request location access when needed.",
            "mapDirections",
            "Get Directions",
          );
        break;
      case "mapListen":
        info(
          "Listen to Directions",
          "Open Google Maps for current routes, travel times and spoken navigation.",
          "mapDirections",
          "Get Directions",
        );
        break;
      case "mapCall":
        info(
          "Call Office",
          "Confirm the office’s phone number on its official website before calling.",
          "helpline",
          "Open official labour website",
        );
        break;
      case "notifications": {
        const reminders = w.cases
          .filter((c) => c.followUp)
          .map((c) => `${c.reference} · ${c.followUp}`);
        info(
          "Notifications",
          [
            ...(reminders.length ? reminders : ["No reminders scheduled."]),
            "Your recent underpayment pattern is shown on Home.",
          ],
        );
        break;
      }
    }
  }
  function reset(empty: boolean) {
    playback.current?.abort();
    const cleared = w.reset(empty);
    setCoords(null);
    setDestination("Labour Office Lahore");
    setWorkflow(null);
    navigate("welcome");
    if (!cleared)
      info(
        "Delete My Data",
        "Some saved data could not be removed. Clear this site’s data in your browser settings.",
      );
  }
  return {
    workflow,
    setWorkflow,
    onAction,
    info,
    say,
    destination,
    setDestination,
    coords,
    reset,
  };
}
