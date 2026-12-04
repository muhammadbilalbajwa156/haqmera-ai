import { useEffect, useRef } from "react";
import { Platform } from "react-native";
import type { Screen } from "./model";
import type { Locale } from "./locale";

const screens = new Set<Screen>([
  "welcome",
  "onboarding",
  "home",
  "assistant",
  "diary",
  "rights",
  "cases",
  "maps",
  "settings",
]);
type PreviewState = {
  screen: Screen;
  locale: Locale;
  canGoBack: boolean;
  hasOverlay: boolean;
};
type Controls = {
  navigate: (screen: Screen) => void;
  language: (locale: Locale) => void;
  back?: () => void;
};

export function isPreviewFrame() {
  return (
    Platform.OS === "web" &&
    typeof window !== "undefined" &&
    window.parent !== window &&
    (window.name === "haqmera-preview" ||
      new URLSearchParams(window.location.search).get("previewHost") === "1")
  );
}

// Opt-in, same-origin preview controls. Only route/language UI metadata crosses
// the frame boundary; profiles, records, documents and credentials never do.
export function usePreviewBridge(
  state: PreviewState,
  controls: Controls,
  enabled = true,
) {
  const current = useRef({ state, controls });
  current.current = { state, controls };
  const channel = useRef<string | null>(null);
  const active = enabled && isPreviewFrame();
  function post(type: string) {
    if (active)
      window.parent.postMessage(
        {
          type,
          version: 1,
          channel: channel.current,
          ...current.current.state,
        },
        window.origin === "null" ? "*" : window.origin,
      );
  }
  useEffect(() => {
    if (!active) return;
    const listener = (event: MessageEvent) => {
      if (event.source !== window.parent || event.origin !== window.origin)
        return;
      const data = event.data;
      if (
        !data ||
        typeof data !== "object" ||
        data.type !== "haqmera:command" ||
        data.version !== 1 ||
        typeof data.channel !== "string" ||
        data.channel.length < 16 ||
        data.channel.length > 80
      )
        return;
      if (data.command === "hello") {
        channel.current = data.channel;
        post("haqmera:state");
        return;
      }
      if (data.channel !== channel.current) return;
      const c = current.current.controls;
      if (data.command === "navigate" && screens.has(data.screen))
        c.navigate(data.screen);
      else if (
        data.command === "language" &&
        (data.locale === "en" || data.locale === "ur" || data.locale === "pa")
      )
        c.language(data.locale);
      else if (data.command === "back") c.back?.();
    };
    window.addEventListener("message", listener);
    post("haqmera:ready");
    return () => {
      window.removeEventListener("message", listener);
      channel.current = null;
    };
  }, [active]);
  useEffect(() => {
    if (channel.current) post("haqmera:state");
  }, [state.screen, state.locale, state.canGoBack, state.hasOverlay]);
}
