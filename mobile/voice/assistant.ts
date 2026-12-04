import { loadSession, type AuthSession } from "../api/auth";
import { ApiError, newIdempotencyKey } from "../api/client";
import { refreshMoney } from "../api/money";
import {
  createConversation, endVoice, getVoicePreferences, interruptVoice, openVoiceSession, resumeVoiceSession,
  reviewAgentAction, reviewVoiceAction, sendTextTurn, sendVoiceTurn, synthesizeVoice, updateVoicePreferences,
  uploadVoiceDocument, type AgentReply, type FinancialReadback, type ReviewData, type SpeechAudio,
  type UploadFile, type VoiceLanguage, type VoicePreferences, type VoiceScript, type VoiceSession,
} from "../api/voice";
import { makeWav, VoiceAudio } from "./audio";
import { bankAcknowledgement, loadedBankClip, warmVoiceAcknowledgements } from "./bank";
import type { VoiceCopy } from "./copy";
import { LiveVoice, type LiveEvent, type Nearby, type SourceLink } from "./live";

type Mode = "live" | "turn";
type Source = "input" | "output";
type Notice = { key: VoiceCopy; retry?: () => void };
type Status = Extract<VoiceCopy, "idle" | "permission" | "connecting" | "reconnecting" | "connected" |
  "listening" | "recording" | "processing" | "speaking" | "ending">;
type Localisation = { language?: VoiceLanguage; script?: VoiceScript };
export type Line = Localisation & { id: number; source: Source; text: string; links?: SourceLink[] };
export type Review = Localisation & {
  id: string;
  session: string;
  summary: string;
  expires: string;
  amounts: FinancialReadback[];
  voice: boolean;
  needsEmployer?: boolean;
  busy?: boolean;
  decision?: { approved: boolean; key: string };
};
type TextTurn = { text: string; key: string; language: VoiceLanguage };
type AudioTurn = { blob: Blob; key: string; session: string; language: VoiceLanguage };
type Reply = { kind: "pcm"; frames: ArrayBuffer[] } | {
  kind: "encoded";
  session: string;
  id?: string;
  text?: string;
  bankText?: string;
  bankPlayed?: boolean;
  language: VoiceLanguage;
  index: number;
  count: number;
  cache: Map<number, SpeechAudio>;
};
type Document = { file: UploadFile; key: string; error?: VoiceCopy; uploading?: boolean };
export type VoiceState = {
  mode: Mode; status: Status; notice?: Notice; lines: Line[]; draftInput: string; draftOutput: string;
  preferences?: VoicePreferences; preferencesError?: boolean; savingPreferences?: boolean;
  muted: boolean; quiet: boolean; experimental: boolean; experimentalPlaybackBlocked?: boolean; resume: boolean; mic: boolean; busy: boolean;
  review: Review[]; retryRecording: boolean; reply: boolean; more: boolean;
  document?: Document; uploadNotice?: VoiceCopy;
};

export const evidenceTypes = ["application/pdf", "image/jpeg", "image/png", "image/webp", "text/plain",
  "audio/mpeg", "audio/mp4", "audio/x-m4a", "audio/ogg", "audio/wav", "audio/x-wav"];

export const initialVoiceState: VoiceState = {
  mode: "live", status: "idle", lines: [], draftInput: "", draftOutput: "",
  muted: false, quiet: true, experimental: false, resume: false, mic: false, busy: false,
  review: [], retryRecording: false, reply: false, more: false,
};
const ACKNOWLEDGEMENT_DELAY_MS = 700;

function errorCopy(error: unknown, fallback: VoiceCopy = "unavailable"): VoiceCopy {
  if (!(error instanceof ApiError)) return fallback;
  if (error.status === 401) return "signIn";
  if (error.code === "CONSENT_REQUIRED") return "consentRequired";
  if (error.code === "BUDGET_EXCEEDED") return "limit";
  if (error.status === 429) return "rate";
  if (error.status === 0) return "offline";
  return fallback;
}

function resultFailed(reply: AgentReply) {
  return ["failed", "permission_denied", "feature_not_implemented"].includes(reply.status);
}

export class VoiceAssistant {
  private state: VoiceState = initialVoiceState;
  private audio = new VoiceAudio();
  private captureReq?: AbortController;
  private turnReq?: AbortController;
  private playReq?: AbortController;
  private acknowledgement?: AbortController;
  private acknowledgementPlaying = false;
  private prefsReq?: AbortController;
  private uploadReq?: AbortController;
  private endReq?: AbortController;
  private decisions = new Map<string, AbortController>();
  private finishedReviews = new Set<string>();
  private live?: LiveVoice;
  private liveReq?: AbortController;
  private socketQuiet?: boolean;
  private liveFrames: ArrayBuffer[] = [];
  private liveBytes = 0;
  private discardLiveOutput = false;
  private interim = "";
  private input = "";
  private output = "";
  private recording: ArrayBuffer[] = [];
  private recordedBytes = 0;
  private captureTimer?: ReturnType<typeof setTimeout>;
  private voiceSession?: VoiceSession;
  private voiceKey = newIdempotencyKey();
  private conversation?: string;
  private conversationKey = newIdempotencyKey();
  private pendingAudio?: AudioTurn;
  private pendingText?: TextTurn;
  private lastReply?: Reply;
  private nextLine = 0;
  private destroyed = false;

  constructor(private readonly language: VoiceLanguage, private readonly owner: string,
    private readonly session: () => AuthSession | null, private readonly emit: (state: VoiceState) => void) {}

  private patch(delta: Partial<VoiceState>) {
    if (this.destroyed) return;
    this.state = { ...this.state, ...delta };
    this.emit(this.state);
  }

  private notice(key: VoiceCopy, retry?: () => void) {
    this.patch({ notice: { key, retry } });
  }

  private add(source: Source, text?: string, links?: SourceLink[], locale?: Localisation) {
    if (!text?.trim() && !links?.length) return;
    this.patch({ lines: [...this.state.lines.slice(-59), { id: ++this.nextLine, source, text: text ?? "", links, language: locale?.language, script: locale?.script }] });
  }

  private nearby(result: Nearby) {
    this.add("output", result.message);
    for (const office of result.offices ?? []) {
      const links = [
        { url: office.directions_url, title: office.directions_label },
        { url: office.source_url },
        { url: office.phone_source_url === office.source_url ? undefined : office.phone_source_url },
      ].flatMap(({ url, title }) => url ? [{ url, title }] : []);
      this.add("output", [office.name, office.address, office.phone, office.distance_label].filter(Boolean).join(" · "), links);
    }
    this.add("output", result.maps_attribution);
  }

  private showAgent(reply: AgentReply, showMessage = true) {
    if (reply.ui_preferences?.language && reply.ui_preferences.language !== this.language) {
      refreshMoney("preferences");
    }
    if (showMessage) this.add("output", reply.message, undefined, reply);
    for (const result of reply.results ?? []) {
      if (result.data.help_nearby) this.nearby(result.data.help_nearby as Nearby);
      const answer = result.data.answer as {
        claims?: { text: string; citations?: { official_url?: string; section_ref?: string; title?: string;
          verification_status: string }[] }[];
        disclaimer?: string;
      } | undefined;
      for (const claim of answer?.claims ?? []) {
        const links = claim.citations?.flatMap((source) => source.verification_status === "verified" && source.official_url
          ? [{ url: source.official_url, title: source.title, section: source.section_ref }] : []);
        this.add("output", claim.text, links, reply);
      }
      const library = result.data.library as {
        passages?: {
          source_url: string;
          document_title: string;
          section?: string;
          verification_status: string;
        }[];
      } | undefined;
      const sources = library?.passages?.flatMap(passage =>
        passage.verification_status === "verified" && passage.source_url
          ? [{ url: passage.source_url, title: passage.document_title, section: passage.section }]
          : [],
      );
      if (sources?.length) this.add("output", undefined, sources, reply);
      this.add("output", answer?.disclaimer, undefined, reply);
    }
  }

  async preferences(values?: { quiet_mode?: boolean; autoplay?: boolean }) {
    if (this.destroyed) return;
    this.prefsReq?.abort();
    if (this.state.notice?.key === "prefsError") this.patch({ notice: undefined });
    const request = this.prefsReq = new AbortController();
    this.patch({ savingPreferences: Boolean(values), preferencesError: false });
    if (values?.quiet_mode) this.stopAudio();
    if (values?.autoplay === false) this.stopAcknowledgement();
    try {
      const next = await (values ? updateVoicePreferences(values, request.signal) : getVoicePreferences(request.signal));
      if (request.signal.aborted) return;
      const quiet = next.preferences.quiet_mode || this.socketQuiet === true;
      if (quiet) this.stopAudio();
      this.patch({ preferences: next, quiet });
      if (values) refreshMoney("preferences");
    } catch (error) {
      if (!request.signal.aborted) {
        this.patch({ preferencesError: true });
        this.notice(errorCopy(error, "prefsError"), () => void this.preferences(values));
      }
    } finally {
      if (!request.signal.aborted) this.patch({ savingPreferences: false });
    }
  }

  setMode(mode: Mode) {
    if (this.state.mode === mode) return;
    this.pauseForText();
    this.discardRecording();
    this.patch({ mode, status: "idle", notice: undefined });
    if (mode === "turn") void warmVoiceAcknowledgements(this.language);
  }

  setExperimental(experimental: boolean) {
    this.patch({ experimental });
    if (!experimental && (this.language === "pa" ||
      this.lastReply?.kind === "encoded" && this.lastReply.language === "pa")) this.stopAudio();
    this.setReply(this.lastReply);
  }
  setResume(resume: boolean) { this.patch({ resume }); }

  private async conversationId(signal: AbortSignal) {
    if (this.conversation) return this.conversation;
    const response = await createConversation(this.conversationKey, signal);
    signal.throwIfAborted();
    return this.conversation = response.session_id;
  }

  private async sessionId(signal: AbortSignal) {
    if (this.voiceSession && Date.parse(this.voiceSession.expires_at) <= Date.now()) this.forgetVoiceSession();
    if (this.voiceSession) return this.voiceSession;
    const response = await openVoiceSession(this.language, this.voiceKey, signal);
    signal.throwIfAborted();
    return this.voiceSession = response;
  }

  private forgetVoiceSession() {
    const session = this.voiceSession?.session_id;
    this.voiceSession = undefined;
    this.voiceKey = newIdempotencyKey();
    this.patch({ review: this.state.review.filter((review) => !review.voice || review.session !== session) });
  }

  private async socketToken(signal: AbortSignal) {
    let session = this.session();
    const saved = loadSession();
    if (saved?.uid === this.owner && saved.expiresAt > (session?.expiresAt ?? 0)) session = saved;
    if (session?.uid !== this.owner || session.expiresAt <= Date.now()) {
      // Run authentication refresh through the common client on reconnect.
      await getVoicePreferences(signal);
      session = loadSession() ?? this.session();
    }
    signal.throwIfAborted();
    if (session?.uid !== this.owner || session.expiresAt <= Date.now()) {
      throw new ApiError(401, "UNAUTHENTICATED", "");
    }
    return session.idToken;
  }

  // Conversation is the only mode the person sees. If the live line fails, the next single
  // question is quietly recorded and answered as one turn, then the mic goes back to live.
  private oneTurn = false;
  private micLock = false;
  private captureMode: Mode = "live";

  private effectiveMode(): Mode {
    // Browser tests exercise the internal turn path directly; people never see a mode switch.
    const forced = (globalThis as { __haqmeraVoiceTurn?: boolean }).__haqmeraVoiceTurn === true;
    return this.oneTurn || forced ? "turn" : this.state.mode;
  }

  async microphone() {
    if (this.destroyed || this.state.busy || this.pendingAudio || this.micLock) return;
    this.micLock = true;
    try { await this.toggleMicrophone(); } finally { this.micLock = false; }
  }

  private async toggleMicrophone() {
    if (this.state.mic) {
      this.stopCapture();
      if (this.captureMode === "turn") {
        this.oneTurn = false;
        const session = this.voiceSession;
        const frames = this.recording;
        this.recording = [];
        if (!session || !frames.length) {
          this.patch({ status: "idle" });
          this.notice("noSpeech");
          return;
        }
        this.pendingAudio = { blob: makeWav(frames), key: newIdempotencyKey(), session: session.session_id, language: this.language };
        this.micLock = false;
        await this.sendRecording(true);
      } else {
        this.live?.control("audio_end");
        this.patch({ status: this.live ? "processing" : "idle" });
      }
      return;
    }

    // The turn-based backend has one active proposal per voice session.
    if (this.effectiveMode() === "turn" && this.state.review.some((review) =>
      review.voice && (review.busy || Boolean(review.decision)))) return;
    this.stopAudio();
    const request = this.captureReq = new AbortController();
    this.patch({ busy: true, status: "permission", notice: undefined });
    try {
      const mode = this.captureMode = this.effectiveMode();
      if (mode === "turn") void warmVoiceAcknowledgements(this.language);
      this.recording = [];
      this.recordedBytes = 0;
      await this.audio.record(request.signal, (frame) => {
        if (mode === "live") this.live?.sendAudio(frame);
        else if (this.voiceSession && this.state.mic) {
          const max = this.voiceSession.limits.audio_bytes;
          if (this.recordedBytes + frame.byteLength + 44 > max) {
            if (!this.micLock) void this.microphone();
            return;
          }
          this.recording.push(frame);
          this.recordedBytes += frame.byteLength;
        }
      });
      if (request.signal.aborted) return;
      if (mode === "turn") {
        const session = await this.sessionId(request.signal);
        this.patch({ mic: true, status: "recording" });
        const timeout = this.state.preferences?.preferences.listening_timeout_seconds ?? 15;
        this.captureTimer = setTimeout(() => void this.microphone(), Math.min(timeout, session.limits.audio_seconds) * 1000);
      } else {
        this.patch({ mic: true, status: "connecting" });
        if (this.live) {
          this.patch({ status: "listening" });
        } else {
          const sessionId = await this.conversationId(request.signal);
          const connection = this.liveReq = new AbortController();
          const live = new LiveVoice({
            sessionId, language: this.language, resume: this.state.resume,
            token: () => this.socketToken(connection.signal),
            onEvent: (event) => { if (this.live === live) this.onLive(event, sessionId); },
            onAudio: (frame) => { if (this.live === live) this.onLiveAudio(frame); },
            onClose: (code) => { if (this.live === live) this.onLiveClose(code); },
          });
          this.live = live;
          void live.connect();
        }
      }
    } catch (error) {
      if (!request.signal.aborted) {
        this.stopCapture();
        this.patch({ busy: false, status: "idle" });
        const name = (error as Error).name;
        const key = name === "NotAllowedError" || name === "SecurityError" ? "micDenied"
          : error instanceof ApiError ? errorCopy(error) : "micUnavailable";
        this.notice(key, () => void this.microphone());
      }
    } finally {
      if (!request.signal.aborted) this.patch({ busy: false });
    }
  }

  private stopCapture() {
    this.captureReq?.abort();
    this.captureReq = undefined;
    clearTimeout(this.captureTimer);
    this.audio.stopCapture();
    this.patch({ mic: false });
  }

  private closeLive() {
    this.live?.stop();
    this.liveReq?.abort();
    this.liveReq = undefined;
    this.live = undefined;
    this.socketQuiet = undefined;
    this.liveFrames = [];
    this.liveBytes = 0;
    this.discardLiveOutput = false;
    this.patch({ quiet: this.state.preferences?.preferences.quiet_mode ?? true });
  }

  private onLiveClose(code: number) {
    if (code !== 1000) this.stopAudio();
    this.stopCapture();
    this.flush("input");
    this.clearOutput();
    this.closeLive();
    this.patch({ status: this.state.status === "speaking" ? "speaking" : "idle", busy: false });
    if (code === 1000) return;
    if (code === 4401) this.notice("signIn");
    else if (code === 4408) this.notice("limit");
    else {
      // Keep the conversation mode; answer just the next question the turn-based way.
      this.oneTurn = true;
      void warmVoiceAcknowledgements(this.language);
      this.notice("fallback", () => void this.microphone());
    }
  }

  private flush(source: Source) {
    this.add(source, source === "input" ? this.input : this.output);
    if (source === "input") {
      this.input = this.interim = "";
      this.patch({ draftInput: "" });
    } else this.clearOutput();
  }

  private clearOutput() {
    this.output = "";
    this.patch({ draftOutput: "" });
  }

  private onLiveAudio(frame: ArrayBuffer) {
    if (this.discardLiveOutput) return;
    if (this.liveBytes + frame.byteLength <= 24000 * 2 * 15) {
      this.liveFrames.push(frame);
      this.liveBytes += frame.byteLength;
    }
    if (!this.canPlay(this.language, true)) return;
    if (this.audio.playPcm([frame], this.playbackFinished, true)) this.patch({ status: "speaking" });
  }

  private onLive(event: LiveEvent, sessionId: string) {
    switch (event.type) {
      case "ready":
      case "quiet": {
        this.socketQuiet = event.type === "ready" ? event.quiet : event.enabled;
        const quiet = this.socketQuiet || this.state.preferences?.preferences.quiet_mode === true;
        if (quiet) this.stopAudio();
        this.patch({ quiet, status: this.liveStatus(), notice: undefined });
        break;
      }
      case "speech":
        if (event.active) this.discardLiveOutput = false;
        if (event.active || this.state.status !== "speaking") {
          this.patch({ status: event.active ? "listening" : "processing" });
        }
        break;
      case "transcript_interim":
        this.interim = event.text;
        this.patch({ draftInput: this.input || this.interim });
        break;
      case "transcript":
        if (event.source === "input") {
          this.input += event.text;
          this.interim = "";
          this.patch({ draftInput: this.input });
        } else {
          if (this.discardLiveOutput) break;
          this.output += event.text;
          this.patch({ draftOutput: this.output });
        }
        // Output remains provisional until the provider's turn closes.
        if (event.final && event.source === "input") this.flush("input");
        break;
      case "turn_complete":
        if (event.awaiting_response) {
          if (this.state.status !== "speaking") this.patch({ status: "processing" });
          break;
        }
        this.flush("input");
        this.flush("output");
        if (this.liveFrames.length) this.setReply({ kind: "pcm", frames: this.liveFrames });
        this.liveFrames = [];
        this.liveBytes = 0;
        this.discardLiveOutput = false;
        if (this.state.status !== "speaking") this.patch({ status: this.liveStatus() });
        break;
      case "interrupted":
        this.stopAudio();
        this.setReply(undefined);
        this.clearOutput();
        this.liveFrames = [];
        this.liveBytes = 0;
        this.discardLiveOutput = event.reason !== "barge_in";
        this.patch({ status: this.liveStatus() });
        break;
      case "safety_fallback":
        this.add("output", event.text);
        this.setReply({ kind: "encoded", session: "", text: event.text, language: event.language ?? this.language,
          index: 0, count: 1, cache: new Map() });
        if (this.canPlay(event.language ?? this.language)) void this.repeat();
        break;
      case "guidance":
        this.add("output", event.text);
        break;
      case "caption_unavailable":
        this.notice("caption");
        break;
      case "confirmation":
        if (event.session_id === sessionId) this.addReview({
          id: event.confirmation_id, session: event.session_id, summary: event.summary,
          expires: event.expires_at, amounts: event.financial_readback ?? [], voice: false,
        });
        break;
      case "rights":
        for (const item of event.verified_statements) this.add("output", item.text, item.sources);
        this.add("output", event.disclaimer);
        break;
      case "legal_library":
        for (const item of event.passages) {
          this.add("output", item.applicability_label);
          const section = item.subsection ? `${item.section ?? ""}(${item.subsection})` : item.section;
          this.add("output", item.quote, [{ url: item.source_url, title: item.document_title, section }]);
        }
        for (const item of event.summary) this.add("output", item.text);
        break;
      case "find_help_nearby":
        this.nearby(event);
        break;
      case "reconnecting":
        this.stopAudio();
        this.clearOutput();
        this.liveFrames = [];
        this.liveBytes = 0;
        this.patch({ status: "reconnecting" });
        break;
      case "error":
        this.onLiveClose(event.code === "UNAUTHENTICATED" ? 4401 : event.fallback ? 1013 : 1000);
        if (!event.fallback && event.code !== "UNAUTHENTICATED") {
          this.notice(event.code === "BUDGET_EXCEEDED" ? "limit" : "unavailable", () => void this.microphone());
        }
        break;
      case "ended":
        this.onLiveClose(1000);
        break;
    }
  }

  private liveStatus(): Status {
    return this.live ? this.state.mic ? "listening" : "connected" : "idle";
  }

  private setReply(reply?: Reply) {
    this.lastReply = reply;
    this.patch({ reply: Boolean(reply), more: reply?.kind === "encoded" && !reply.bankPlayed && reply.index + 1 < reply.count,
      experimentalPlaybackBlocked: reply?.kind === "encoded" && reply.language === "pa" && !this.state.experimental });

  }

  private voiceReply(session: string, reply: { response_id?: string | null; interrupted: boolean; text?: string;
    speakable: { first: string; more: string[] }; assistant?: AgentReply | null }) {
    if (!reply.response_id || !reply.speakable.first || reply.interrupted) return;
    const language = reply.assistant?.language ?? this.language;
    const bankText = reply.assistant?.results?.some((result) => typeof result.data.knowledge === "string")
      ? reply.text : undefined;
    this.setReply({ kind: "encoded", session, id: reply.response_id, language, bankText,
      index: 0, count: 1 + reply.speakable.more.length, cache: new Map() });
    if (this.state.preferences?.autoplay && this.canPlay(language)) void this.repeat();
  }

  private canPlay(language: VoiceLanguage, live = false) {
    return !this.state.muted && !this.state.quiet && (live || language !== "pa" || this.state.experimental);
  }

  private playbackFinished = () => {
    if (this.state.status === "speaking") this.patch({ status: this.liveStatus() });
  };

  private stopAcknowledgement() {
    this.acknowledgement?.abort();
    this.acknowledgement = undefined;
    if (this.acknowledgementPlaying) {
      this.acknowledgementPlaying = false;
      this.audio.stopPlayback();
    }
  }

  private acknowledgeTurn(language: VoiceLanguage, request: AbortController) {
    if (!this.state.preferences?.autoplay || !this.canPlay(language) || this.captureMode !== "turn") return;
    this.stopAcknowledgement();
    const acknowledgement = this.acknowledgement = new AbortController();
    const timer = setTimeout(async () => {
      const clip = bankAcknowledgement(language);
      if (!clip || acknowledgement.signal.aborted || request.signal.aborted ||
        this.captureMode !== "turn" || !this.state.preferences?.autoplay || !this.canPlay(language)) return;
      this.acknowledgementPlaying = true;
      const finished = () => {
        if (this.acknowledgement === acknowledgement) this.acknowledgementPlaying = false;
      };
      try {
        await this.audio.playUrl(clip, finished, finished);
      } catch {
        if (this.acknowledgement === acknowledgement && this.acknowledgementPlaying) {
          this.audio.stopPlayback();
          finished();
        }
      }
    }, ACKNOWLEDGEMENT_DELAY_MS);
    acknowledgement.signal.addEventListener("abort", () => clearTimeout(timer), { once: true });
  }

  private stopAudio() {
    this.stopAcknowledgement();
    this.playReq?.abort();
    this.audio.stopPlayback();
    this.playbackFinished();
  }

  toggleMute() {
    const muted = !this.state.muted;
    if (muted) this.stopAudio();
    this.patch({ muted });
  }

  async repeat(more = false, skipBank = false) {
    const reply = this.lastReply;
    if (!reply || !this.canPlay(reply.kind === "encoded" ? reply.language : this.language, reply.kind === "pcm")) return;
    this.stopAudio();
    const request = this.playReq = new AbortController();
    this.patch({ notice: undefined });
    try {
      await this.audio.unlock();
      request.signal.throwIfAborted();
      if (reply.kind === "pcm") {
        if (!this.audio.playPcm(reply.frames, this.playbackFinished)) throw new Error("PLAYBACK_UNAVAILABLE");
        this.patch({ status: "speaking" });
        return;
      }
      const index = reply.index + (more ? 1 : 0);
      if (index >= reply.count) return;
      if (!skipBank && index === 0 && reply.bankText) {
        const clip = loadedBankClip(reply.bankText, reply.language);
        if (clip) {
          try {
            await this.audio.playUrl(clip, this.playbackFinished, () => {
              if (!request.signal.aborted) void this.repeat(more, true);
            });
            request.signal.throwIfAborted();
            reply.bankPlayed = true;
            this.setReply(reply);
            this.patch({ status: "speaking" });
            return;
          } catch {
            request.signal.throwIfAborted();
          }
        }
      }
      reply.bankPlayed = false;
      let audio = reply.cache.get(index);
      if (!audio) {
        const session = reply.session || (await this.sessionId(request.signal)).session_id;
        const result = await synthesizeVoice(session, reply.id ? { response_id: reply.id, chunk_index: index }
          : { text: reply.text ?? "" }, reply.language === "pa" && this.state.experimental, request.signal);
        request.signal.throwIfAborted();
        if (result.status !== "ok" || !result.audio) throw new Error("PLAYBACK_UNAVAILABLE");
        audio = result.audio;
        reply.cache.set(index, audio);
      }
      await this.audio.playEncoded(audio.audio_base64, audio.mime_type, this.playbackFinished, () => {
        this.playbackFinished();
        this.notice("playback", () => void this.repeat(more));
      });
      request.signal.throwIfAborted();
      reply.index = index;
      this.setReply(reply);
      this.patch({ status: "speaking" });
    } catch (error) {
      if (!request.signal.aborted) {
        this.stopAudio();
        this.notice(errorCopy(error, "playback"), () => void this.repeat(more));
      }
    }
  }

  pauseForText() {
    this.stopCapture();
    this.stopAudio();
    this.closeLive();
    this.flush("input");
    this.clearOutput();
    this.recording = [];
    if (!this.turnReq) this.patch({ status: "idle", busy: false });
  }

  async sendText(value: string) {
    const text = value.trim();
    if (!text || this.destroyed || this.turnReq || this.endReq) return false;
    this.pauseForText();
    const turn = this.pendingText?.text === text ? this.pendingText : {
      text, language: this.language, key: newIdempotencyKey(),
    };
    if (this.pendingText !== turn) this.add("input", text);
    this.pendingText = turn;
    const request = this.turnReq = new AbortController();
    this.patch({ busy: true, status: "processing", notice: undefined });
    try {
      const id = await this.conversationId(request.signal);
      const reply = await sendTextTurn(id, turn.key, text, turn.language, request.signal);
      request.signal.throwIfAborted();
      this.showAgent(reply);
      if (resultFailed(reply)) {
        const code = reply.results?.find((result) => result.error_code)?.error_code;
        this.notice(code === "CONSENT_REQUIRED" ? "consentRequired" : code === "BUDGET_EXCEEDED" ? "limit" : "unavailable");
        return false;
      }
      if (reply.pending_confirmation?.session_id === id) this.addPending(reply, false);
      this.pendingText = undefined;
      return true;
    } catch (error) {
      if (!request.signal.aborted) {
        if (error instanceof ApiError && error.status === 404) {
          this.conversation = undefined;
          this.conversationKey = newIdempotencyKey();
        }
        this.notice(errorCopy(error));
      }
      return false;
    } finally {
      this.finishTurn(request);
    }
  }

  async sendRecording(acknowledge = false) {
    const turn = this.pendingAudio;
    if (!turn || this.turnReq || this.endReq) return;
    const request = this.turnReq = new AbortController();
    this.patch({ busy: true, status: "processing", notice: undefined, retryRecording: false });
    if (acknowledge) this.acknowledgeTurn(turn.language, request);
    try {
      const reply = await sendVoiceTurn(turn.session, turn.key, turn.language, { audio: turn.blob }, request.signal);
      request.signal.throwIfAborted();
      this.stopAcknowledgement();
      if (reply.retryable) {
        this.notice("unavailable");
        return;
      }
      this.pendingAudio = undefined;
      this.add("input", reply.transcription?.text, undefined, reply.transcription ?? undefined);
      this.add("output", reply.text, undefined, reply.assistant ?? undefined);
      if (reply.assistant) this.showAgent(reply.assistant, false);
      if (reply.pending_confirmation?.session_id === turn.session) this.addPending(reply, true);
      if (reply.status === "no_speech") this.notice("noSpeech");
      else if (reply.status === "review_closed") {
        this.patch({ review: this.state.review.filter((review) => !review.voice || review.session !== turn.session) });
        this.notice("reviewClosed");
      }
      else if (reply.status === "text_only" && reply.transcription?.status === "error") this.notice("unavailable");
      this.voiceReply(turn.session, reply);
    } catch (error) {
      if (request.signal.aborted) return;
      this.stopAcknowledgement();
      if (error instanceof ApiError && error.status === 409 && error.code !== "IDEMPOTENCY_CONFLICT") {
        try {
          const session = await resumeVoiceSession(turn.session, request.signal);
          request.signal.throwIfAborted();
          if (session.pending_confirmation?.session_id === turn.session) this.addPending(session, true);
        } catch {
          if (request.signal.aborted) return;
        }
      }
      if (error instanceof ApiError && [400, 401, 403, 404, 410, 413, 415, 422].includes(error.status)) {
        this.pendingAudio = undefined;
        if ([404, 410].includes(error.status)) this.forgetVoiceSession();
      }
      this.notice(errorCopy(error, error instanceof ApiError && [404, 410].includes(error.status) ? "expiredSession" : "unavailable"));
    } finally {
      this.finishTurn(request);
    }
  }

  private finishTurn(request: AbortController) {
    if (this.turnReq !== request) return;
    this.turnReq = undefined;
    this.patch({ busy: false, retryRecording: Boolean(this.pendingAudio),
      ...this.state.status === "processing" && { status: this.liveStatus() } });
  }

  discardRecording() {
    this.pendingAudio = undefined;
    this.patch({ retryRecording: false });
  }

  private addPending(data: ReviewData, voice: boolean) {
    const pending = data.pending_confirmation;
    if (!pending || pending.resolved) return;
    const payload = pending.change.payload;
    const records: unknown[] = Array.isArray(payload.records) ? payload.records :
      [{ ...payload, amount_pkr: payload.amount_received_pkr }];
    const amounts = data.financial_readback ?? records.flatMap((row) => {
      if (!row || typeof row !== "object") return [];
      const record = row as Record<string, unknown>;
      if (typeof record.amount_pkr !== "string") return [];
      return [{
        amount_pkr: record.amount_pkr,
        work_date: typeof record.work_date === "string" ? record.work_date : undefined,
        payment_date: typeof record.payment_date === "string" ? record.payment_date : undefined,
      }];
    });
    this.addReview({ id: pending.confirmation_id, session: pending.session_id,
      summary: data.confirmation_readback ?? pending.change.summary_for_user, amounts,
      expires: pending.expires_at, voice, language: pending.reply_language, script: pending.reply_script, needsEmployer: data.review_flags?.includes("select_employer") });
  }

  private addReview(review: Review) {
    if (!review.id || !review.session || !review.summary || !Number.isFinite(Date.parse(review.expires)) ||
      this.finishedReviews.has(review.id) || this.state.review.some((item) => item.id === review.id)) return;
    const retained = review.voice ? this.state.review.filter((item) => !item.voice || item.session !== review.session)
      : this.state.review;
    this.patch({ review: [...retained, review] });
  }

  private updateReview(id: string, data: Partial<Review>) {
    this.patch({ review: this.state.review.map((item) => item.id === id ? { ...item, ...data } : item) });
  }

  private removeReview(id: string) {
    this.finishedReviews.add(id);
    this.patch({ review: this.state.review.filter((item) => item.id !== id) });
  }

  async decide(id: string, approved: boolean) {
    const review = this.state.review.find((item) => item.id === id);
    if (!review || review.busy || this.endReq || (approved && review.needsEmployer) ||
      (review.decision && review.decision.approved !== approved)) return;
    if (!review.decision && Date.parse(review.expires) <= Date.now()) {
      this.removeReview(id);
      this.notice("reviewExpired");
      return;
    }
    const decision = review.decision ?? { approved, key: newIdempotencyKey() };
    const request = new AbortController();
    this.decisions.set(id, request);
    this.updateReview(id, { busy: true, decision });
    this.patch({ notice: undefined });
    try {
      if (review.voice) {
        const reply = await reviewVoiceAction(review.session, id, approved, decision.key, request.signal);
        request.signal.throwIfAborted();
        this.add("output", reply.text, undefined, reply.assistant ?? undefined);
        if (reply.status === "select_employer") {
          this.updateReview(id, { decision: undefined, needsEmployer: true });
          return;
        }
        if (reply.status === "ask_again") {
          this.updateReview(id, { decision: undefined });
          return;
        }
        if (reply.status === "retry") {
          this.notice("unavailable");
          return;
        }
        if (reply.status === "failed") this.notice("unavailable");
        else {
          this.voiceReply(review.session, reply);
          if (approved && (!reply.assistant || !resultFailed(reply.assistant))) {
            refreshMoney("diary");
            this.changed();
          }
        }
      } else {
        const reply = await reviewAgentAction(review.session, id, approved, decision.key, request.signal);
        request.signal.throwIfAborted();
        this.showAgent(reply);
        if (resultFailed(reply)) {
          this.notice("unavailable");
          return;
        }
        if (approved && ["success", "partial_success"].includes(reply.status)) {
          refreshMoney("diary");
          this.changed();
        }
      }
      this.removeReview(id);
    } catch (error) {
      if (request.signal.aborted) return;
      const expired = error instanceof ApiError && [404, 410].includes(error.status);
      if (expired) this.removeReview(id);
      this.notice(errorCopy(error, expired ? "reviewExpired" : "unavailable"));
    } finally {
      this.decisions.delete(id);
      if (!request.signal.aborted) this.updateReview(id, { busy: false });
    }
  }

  private changed() {
    if (typeof window !== "undefined") window.dispatchEvent(new Event("haqmera:workflow-updated"));
  }

  async interrupt() {
    const reply = this.lastReply;
    const voice = this.voiceSession?.session_id;
    this.stopAudio();
    this.turnReq?.abort();
    this.turnReq = undefined;
    this.live?.control("interrupt");
    this.discardLiveOutput = true;
    this.liveFrames = [];
    this.liveBytes = 0;
    this.clearOutput();
    this.setReply(undefined);
    if (this.captureMode === "turn" || this.state.status === "permission" || (this.state.busy && !this.live)) this.stopCapture();
    this.recording = [];
    this.discardRecording();
    this.patch({ busy: false, status: this.liveStatus(), notice: undefined });
    if (!voice) return;
    const responseId = reply?.kind === "encoded" && reply.session === voice ? reply.id : undefined;
    const send = async () => {
      try { await interruptVoice(voice, responseId); }
      catch (error) {
        if (this.voiceSession?.session_id === voice) this.notice(errorCopy(error), () => void send());
      }
    };
    await send();
  }

  async end() {
    if (this.endReq || this.decisions.size) return;
    this.turnReq?.abort();
    this.turnReq = undefined;
    this.pendingText = undefined;
    this.pauseForText();
    this.discardRecording();
    this.setReply(undefined);
    this.patch({ notice: undefined });
    const voice = this.voiceSession;
    if (!voice) return;
    const request = this.endReq = new AbortController();
    this.patch({ busy: true, status: "ending" });
    try {
      await endVoice(voice.session_id, request.signal);
      request.signal.throwIfAborted();
      this.forgetVoiceSession();
    } catch (error) {
      if (!request.signal.aborted) {
        if (error instanceof ApiError && error.status === 404) this.forgetVoiceSession();
        else this.notice(errorCopy(error), () => void this.end());
      }
    } finally {
      this.endReq = undefined;
      if (!request.signal.aborted) this.patch({ busy: false, status: "idle" });
    }
  }

  chooseDocument(file: UploadFile) {
    if (this.state.document?.uploading) return;
    if (file.size !== undefined && file.size > 20 * 1024 * 1024) {
      this.patch({ document: undefined, uploadNotice: "uploadTooLarge" });
    } else if (!evidenceTypes.includes(file.mimeType) || file.size === 0) {
      this.patch({ document: undefined, uploadNotice: "uploadType" });
    } else {
      this.patch({ document: { file, key: newIdempotencyKey() }, uploadNotice: undefined });
    }
  }

  async upload() {
    const document = this.state.document;
    if (!document || document.uploading) return;
    const request = this.uploadReq = new AbortController();
    this.patch({ document: { ...document, uploading: true, error: undefined }, uploadNotice: undefined });
    try {
      const result = await uploadVoiceDocument(document.file, document.key, request.signal);
      request.signal.throwIfAborted();
      if (!result?.evidence_id) throw new Error("INVALID_EVIDENCE_RESULT");
      this.patch({ document: undefined, uploadNotice: "uploaded" });
      this.changed();
    } catch (error) {
      if (!request.signal.aborted) this.patch({ document: { ...document, uploading: false,
        error: errorCopy(error, error instanceof ApiError && error.status === 413 ? "uploadTooLarge"
          : error instanceof ApiError && error.status === 415 ? "uploadType" : "unavailable") } });
    }
  }

  cancelUpload() {
    this.uploadReq?.abort();
    const document = this.state.document;
    // Retain the key after cancellation so retry reconciles an upload the server may have finished.
    this.patch({ document: document?.uploading ? { ...document, uploading: false } : undefined, uploadNotice: undefined });
  }

  offline() {
    this.turnReq?.abort();
    this.turnReq = undefined;
    this.pauseForText();
    this.patch({ retryRecording: Boolean(this.pendingAudio) });
    this.notice("offline");
  }

  dispose() {
    const session = this.voiceSession?.session_id;
    this.destroyed = true;
    this.stopCapture();
    this.closeLive();
    this.stopAcknowledgement();
    this.audio.dispose();
    this.turnReq?.abort();
    this.playReq?.abort();
    this.prefsReq?.abort();
    this.uploadReq?.abort();
    for (const request of this.decisions.values()) request.abort();
    if (session && !this.endReq && this.session()?.uid === this.owner) void endVoice(session).catch(() => undefined);
  }
}
