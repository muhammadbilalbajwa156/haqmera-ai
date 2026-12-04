import React, { useCallback, useEffect, useRef, useState } from "react";
import { Animated, AppState, Easing, Pressable, StyleSheet, View } from "react-native";
import { newIdempotencyKey } from "./api/client";
import { getSpeech } from "./api/shell";
import { bankClip, bankSentences } from "./voice/bank";
import { endVoice, openVoiceSession, synthesizeVoice, type SpeechAudio } from "./api/voice";
import { translate, useLocale, type Locale } from "./locale";
import { Icon, Label } from "./ui";
import { VoiceAudio } from "./voice/audio";
import { enhancedStream, micConstraints } from "./voice/enhance";

const formats = [
  { mime: "audio/webm;codecs=opus", upload: "audio/webm", extension: "webm" },
  { mime: "audio/ogg;codecs=opus", upload: "audio/ogg", extension: "ogg" },
];
const noSpeech = "No speech heard. Try again or type your answer.";
const retry = "I couldn't get your answer. Please try again.";
const captureFailure = "The recording could not be used. Try again.";

function recordingFormat() {
  if (typeof AudioContext === "undefined" || typeof MediaRecorder === "undefined" ||
    typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) return undefined;
  return formats.find(({ mime }) => MediaRecorder.isTypeSupported(mime));
}

export type OnboardingRecording = { audio: Blob; extension: string };
type Phase = "idle" | "opening" | "listening" | "thinking" | "speaking";
export type ConversationReply = {
  text: string;
  locale: Locale;
  source?: "onboarding_question";
};
export type ConversationResult =
  | { kind: "reply"; reply: ConversationReply; done?: boolean }
  | { kind: "miss"; reply?: ConversationReply }
  | { kind: "error"; message: string };

async function captureAnswer(
  signal: AbortSignal,
  onReady: () => void,
  onLevel: (level: number) => void,
): Promise<OnboardingRecording | null> {
  const format = recordingFormat();
  if (!format) throw new Error("MIC_UNAVAILABLE");
  const context = new AudioContext();
  let stream: MediaStream | undefined;
  let recorder: MediaRecorder | undefined;
  let timer: ReturnType<typeof setInterval> | undefined;
  let unhook: () => void = () => undefined;

  const release = () => {
    clearInterval(timer);
    unhook();
    unhook = () => undefined;
    stream?.getTracks().forEach((track) => track.stop());
    stream = undefined;
  };
  const onCancel = () => {
    release();
    void context.close().catch(() => undefined);
  };
  signal.addEventListener("abort", onCancel, { once: true });
  try {
    const resumed = context.resume().catch(() => undefined);
    stream = await navigator.mediaDevices.getUserMedia({ audio: micConstraints });
    signal.throwIfAborted();
    await Promise.race([resumed, new Promise((done) => setTimeout(done, 300))]);

    const analyser = context.createAnalyser();
    analyser.fftSize = 512;
    // Silence detection listens to the plain microphone; the recording gets the boosted, cleaned voice.
    context.createMediaStreamSource(stream).connect(analyser);
    const samples = new Float32Array(analyser.fftSize);
    let recorded = stream;
    if (context.state === "running") {
      const enhanced = enhancedStream(context, stream);
      recorded = enhanced.stream;
      unhook = enhanced.release;
    }
    const capture = new MediaRecorder(recorded, { mimeType: format.mime, audioBitsPerSecond: 48000 });
    recorder = capture;
    const parts: Blob[] = [];

    return await new Promise<OnboardingRecording | null>((resolve, reject) => {
      let heard = false;
      let lastSpeech = 0;
      const onAbort = () => reject(signal.reason);
      signal.addEventListener("abort", onAbort, { once: true });
      const settle = () => {
        signal.removeEventListener("abort", onAbort);
        release();
      };
      capture.ondataavailable = (event) => parts.push(event.data);
      capture.onerror = () => {
        settle();
        reject(new Error("RECORDING_FAILED"));
      };
      capture.onstop = () => {
        settle();
        const audio = new Blob(parts, { type: format.upload });
        resolve(heard && audio.size ? { audio, extension: format.extension } : null);
      };
      try {
        capture.start();
        onReady();
        const started = performance.now();
        timer = setInterval(() => {
          analyser.getFloatTimeDomainData(samples);
          const rms = Math.sqrt(samples.reduce((sum, sample) => sum + sample * sample, 0) / samples.length);
          onLevel(Math.min(1, rms * 8));
          const now = performance.now();
          if (rms >= 0.018) {
            heard = true;
            lastSpeech = now;
          }
          if (now - started >= 12_000 ||
            (heard ? now - lastSpeech >= 1_200 : now - started >= 6_000)) {
            clearInterval(timer);
            if (capture.state !== "inactive") capture.stop();
            release();
          }
        }, 60);
      } catch (error) {
        settle();
        reject(error);
      }
    });
  } finally {
    signal.removeEventListener("abort", onCancel);
    if (recorder) {
      recorder.ondataavailable = recorder.onerror = recorder.onstop = null;
      if (recorder.state !== "inactive") recorder.stop();
    }
    release();
    if (context.state !== "closed") void context.close().catch(() => undefined);
  }
}

/** Speaks one sentence outside the listening loop; abort the returned controller to stop it. */
export function speak(text: string, locale: Locale, onUnavailable?: () => void) {
  const controller = new AbortController();
  void playReply({ text, locale }, controller.signal).catch(() => {
    if (!controller.signal.aborted) onUnavailable?.();
  });
  return controller;
}

const SYNTHESIS_CHUNK_LIMIT = 230;

export function sentences(text: string, limit = SYNTHESIS_CHUNK_LIMIT): string[] {
  const cleaned = text.replace(/\s+/g, " ").trim();
  if (cleaned.length <= limit) return cleaned ? [cleaned] : [];
  const parts = cleaned.split(/(?<=[۔؟?!.])\s+/u).filter(Boolean);
  const chunks: string[] = [];
  for (const part of parts) {
    const pieces = part.length > limit ? part.match(new RegExp(`.{1,${limit}}(?: |$)|.{1,${limit}}`, "gu")) ?? [] : [part];
    for (const piece of pieces.map((value) => value.trim()).filter(Boolean)) {
      const last = chunks.length - 1;
      // Keep the first sentence on its own so speech starts quickly; join very short later ones.
      if (last > 0 && chunks[last]!.length + piece.length < 80) chunks[last] += ` ${piece}`;
      else chunks.push(piece);
    }
  }
  return chunks;
}

export async function playReply(reply: ConversationReply, signal: AbortSignal) {
  const { text, locale, source } = reply;
  // Keep short questions and review readbacks together, including the consent sentence.
  const full = text.trim();
  if (!full) return;
  const parts = full.length <= SYNTHESIS_CHUNK_LIMIT ? [full] : bankSentences(full);
  const recorded = await Promise.all(parts.map((part) => bankClip(part, locale)));
  if (signal.aborted) return;
  type Item = { url: string; text: string } | { url?: undefined; text: string };
  const items: Item[] = [];
  let pendingText = "";
  const flush = () => {
    for (const chunk of sentences(pendingText)) items.push({ text: chunk });
    pendingText = "";
  };
  parts.forEach((part, index) => {
    const url = recorded[index];
    if (url) {
      flush();
      items.push({ url, text: part });
    } else pendingText = pendingText ? `${pendingText} ${part}` : part;
  });
  flush();

  if (source && items.some((item) => !item.url)) {
    const clip = await getSpeech(source, signal).catch(() => undefined);
    if (await playClip(clip, signal)) return;
    if (signal.aborted) return;
  }

  // For longer replies, prepare the next chunk while the current one plays.
  // The voice synthesis API accepts up to 240 characters per request.
  let session: Promise<Awaited<ReturnType<typeof openVoiceSession>> | undefined> | undefined;
  const prepared = new Map<number, Promise<{ audio?: SpeechAudio | null } | undefined>>();
  const prepare = (index: number) => {
    const item = items[index];
    if (!item || prepared.has(index)) return;
    session ??= openVoiceSession(locale, newIdempotencyKey(), signal).catch(() => undefined);
    prepared.set(index, session.then((opened) => opened
      ? synthesizeVoice(opened.session_id, { text: item.text }, true, signal).catch(() => undefined)
      : undefined));
  };
  let unavailable = false;
  try {
    for (let index = 0; index < items.length; index++) {
      if (signal.aborted) break;
      const item = items[index]!;
      if (!item.url) prepare(index);
      const ahead = items.findIndex((item, position) => position > index && !item.url);
      if (ahead >= 0) prepare(ahead);
      if (item.url && await playClip(undefined, signal, item.url)) continue;
      if (signal.aborted) break;
      prepare(index);
      const current = await prepared.get(index);
      if (!await playClip(current?.audio, signal)) unavailable = true;
    }
  } finally {
    if (session) void session.then((opened) => opened && endVoice(opened.session_id)).catch(() => undefined);
  }
  if (unavailable && !signal.aborted) throw new Error("AUDIO_UNAVAILABLE");
}

async function playClip(
  clip: SpeechAudio | null | undefined,
  signal: AbortSignal,
  url?: string,
) {
  if (signal.aborted || (!url && !clip?.audio_base64)) return false;
  const audio = new VoiceAudio();
  let timer: ReturnType<typeof setTimeout> | undefined;
  let finish: (played: boolean) => void = () => undefined;
  const stop = () => finish(false);
  signal.addEventListener("abort", stop, { once: true });
  try {
    return await new Promise<boolean>((resolve) => {
      finish = resolve;
      timer = setTimeout(stop, 60_000);
      const ended = () => finish(true);
      if (url) void audio.playUrl(url, ended, stop).catch(stop);
      else if (clip?.audio_base64) void audio.playEncoded(clip.audio_base64, clip.mime_type, ended, stop).catch(stop);
    });
  } finally {
    signal.removeEventListener("abort", stop);
    clearTimeout(timer);
    audio.dispose();
  }
}

export function useOnboardingVoice({
  autoSpeak,
  onRecording,
}: {
  autoSpeak: boolean;
  onRecording: (recording: OnboardingRecording, signal: AbortSignal) => Promise<ConversationResult>;
}) {
  const { locale } = useLocale();
  const latest = useRef({ locale, autoSpeak, onRecording });
  latest.current = { locale, autoSpeak, onRecording };
  const active = useRef<AbortController | null>(null);
  const [phase, setPhase] = useState<Phase>("idle");
  const [feedback, setFeedback] = useState("");
  const [level, setLevel] = useState(0);
  const stop = useCallback(() => {
    active.current?.abort();
    active.current = null;
    setPhase("idle");
    setLevel(0);
  }, []);
  useEffect(() => {
    const onHidden = () => { if (document.hidden) stop(); };
    const subscription = AppState.addEventListener("change", (next) => {
      if (next !== "active") stop();
    });
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", onHidden);
      window.addEventListener("pagehide", stop);
    }
    return () => {
      subscription.remove();
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", onHidden);
        window.removeEventListener("pagehide", stop);
      }
      active.current?.abort();
      active.current = null;
    };
  }, [stop]);

  async function start(prompt?: ConversationReply) {
    stop();
    const run = new AbortController();
    active.current = run;
    const { signal } = run;
    setFeedback("");
    let misses = 0;

    async function say(reply: ConversationReply) {
      if (!reply.text || !latest.current.autoSpeak || signal.aborted) return;
      setPhase("speaking");
      try {
        await playReply(reply, signal);
      } catch {
        if (!signal.aborted) setFeedback((message) => message || "Audio is unavailable. The text is still available.");
      }
    }
    async function explain(message: string) {
      const { locale: language } = latest.current;
      const text = translate(message, language);
      setFeedback(message);
      await say({ text, locale: language });
    }

    try {
      if (prompt) await say(prompt);
      while (!signal.aborted) {
        setPhase("opening");
        const recording = await captureAnswer(signal, () => setPhase("listening"), setLevel);
        if (signal.aborted) break;
        setLevel(0);
        setPhase("thinking");
        const result: ConversationResult = recording
          ? await latest.current.onRecording(recording, signal)
          : { kind: "miss" };
        if (signal.aborted) break;
        if (result.kind === "miss") {
          if (result.reply) await say(result.reply);
          else await explain(noSpeech);
          if (++misses === 2) break;
        } else if (result.kind === "error") {
          await explain(result.message);
          break;
        } else {
          misses = 0;
          setFeedback("");
          await say(result.reply);
          if (result.done) break;
        }
      }
    } catch (error) {
      if (!signal.aborted) {
        await explain(messageForError(error));
      }
    } finally {
      if (active.current === run) stop();
    }
  }

  return { available: !!recordingFormat(), phase, level, feedback: translate(feedback, locale), clearFeedback: () => setFeedback(""), start, stop };
}

function messageForError(error: unknown) {
  if (error instanceof Error && error.name === "NotAllowedError") {
    return "Microphone permission was denied. You can type or choose an answer.";
  }
  if (error instanceof Error && ["NotFoundError", "NotReadableError"].includes(error.name)) {
    return "Microphone capture is unavailable. You can type or choose an answer.";
  }
  return error instanceof Error && error.message === "RECORDING_FAILED" ? captureFailure : retry;
}

type Conversation = ReturnType<typeof useOnboardingVoice>;

export function ConversationMic({ conversation, prompt, disabled }: {
  conversation: Conversation;
  prompt?: ConversationReply;
  disabled: boolean;
}) {
  const { locale } = useLocale();
  const { phase, level, start, stop } = conversation;
  const pulse = useRef(new Animated.Value(0)).current;
  const listening = phase === "listening";
  useEffect(() => {
    if (!listening) return;
    const reducedMotion = typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reducedMotion) return;
    const animation = Animated.loop(Animated.timing(pulse, {
      toValue: 1, duration: 1100, easing: Easing.out(Easing.ease), useNativeDriver: false,
    }));
    animation.start();
    return () => { animation.stop(); pulse.setValue(0); };
  }, [listening, pulse]);
  const status = {
    opening: "Waiting for microphone…",
    listening: "Listening…",
    thinking: "Thinking…",
    speaking: "Speaking…",
    idle: "",
  }[phase];
  const cancel = listening || phase === "opening" || phase === "thinking";
  const action = cancel ? "Stop" : "Talk";

  return (
    <View style={styles.controls}>
      <View style={styles.micFrame}>
        {listening && (
          <Animated.View pointerEvents="none" style={[styles.ring, {
            opacity: pulse.interpolate({ inputRange: [0, 1], outputRange: [0.8, 0.22] }),
            transform: [{ scale: pulse.interpolate({ inputRange: [0, 1], outputRange: [1, 1.13] }) }],
          }]} />
        )}
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={translate(action, locale)}
          disabled={disabled && phase === "idle"}
          onPress={() => cancel ? stop() : void start(phase === "idle" ? prompt : undefined)}
          style={({ pressed }) => [styles.mic, (pressed || (disabled && phase === "idle")) && { opacity: 0.7 }]}
        >
          <Icon name={cancel ? "stop" : "microphone"} color="white" size={31} />
        </Pressable>
      </View>
      <Label accessibilityLiveRegion="polite" style={styles.status}>{status || action}</Label>
      {cancel && <Label style={styles.stopLabel}>Stop</Label>}
      {listening && (
        <View aria-hidden style={styles.meter}>
          <View style={[styles.level, { width: `${Math.round(level * 100)}%` }]} />
        </View>
      )}
    </View>
  );
}

export function ConversationBubble({ lines, heard = false }: { lines: string[]; heard?: boolean }) {
  const { locale } = useLocale();
  return (
    <View style={[styles.bubble, heard && styles.heard, {
      alignSelf: heard === (locale === "en") ? "flex-end" : "flex-start",
    }]} accessibilityLiveRegion="polite">
      {lines.filter(Boolean).map((line, index) => (
        <Label key={index} translateContent={false} style={heard ? styles.heardText : styles.replyText}>
          {heard ? `${translate("You said:", locale)} ${line}` : line}
        </Label>
      ))}
    </View>
  );
}

export function ConversationAlternative({ manual, onPress }: { manual: boolean; onPress: () => void }) {
  const { locale } = useLocale();
  const label = manual ? "Answer by voice" : "Type or choose instead";
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={translate(label, locale)}
      accessibilityState={{ expanded: manual }} onPress={onPress} style={styles.alternative}>
      <Label style={styles.link}>{label}</Label>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  controls: { alignItems: "center", gap: 3, paddingVertical: 4 },
  micFrame: { width: 86, height: 86, alignItems: "center", justifyContent: "center" },
  ring: { position: "absolute", width: 80, height: 80, borderRadius: 40, borderWidth: 3, borderColor: "#80b53b" },
  mic: { width: 68, height: 68, borderRadius: 34, backgroundColor: "#06622d", alignItems: "center", justifyContent: "center" },
  status: { fontSize: 16, fontFamily: "Inter_700Bold", textAlign: "center" },
  stopLabel: { fontSize: 13, textAlign: "center" },
  meter: { width: 68, height: 4, borderRadius: 2, backgroundColor: "#deedc5", overflow: "hidden" },
  level: { height: "100%", borderRadius: 2, backgroundColor: "#078122" },
  bubble: { maxWidth: "96%", padding: 12, borderRadius: 16, gap: 5, backgroundColor: "#f2f6e3" },
  heard: { backgroundColor: "#fff0e3" },
  heardText: { fontSize: 15 },
  replyText: { fontSize: 18, lineHeight: 25 },
  alternative: { minHeight: 44, justifyContent: "center", alignItems: "center" },
  link: { color: "#06622d", textDecorationLine: "underline", textAlign: "center" },
});
