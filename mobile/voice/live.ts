import { ApiError } from "../api/client";
import { liveSocketUrl } from "../api/config";
import type { FinancialReadback, VoiceLanguage } from "../api/voice";

export type SourceLink = { url: string; title?: string; section?: string };
export type Nearby = {
  message?: string;
  status?: string;
  offices?: { name: string; address?: string; phone?: string; distance_label?: string; directions_url?: string;
    directions_label?: string; source_url?: string; phone_source_url?: string }[];
  maps_attribution?: string;
};
export type LiveEvent =
  | { type: "ready"; quiet: boolean; resume_id?: string | null }
  | { type: "quiet"; enabled: boolean }
  | { type: "speech"; active: boolean }
  | { type: "transcript"; source: "input" | "output"; text: string; final: boolean }
  | { type: "transcript_interim"; text: string }
  | { type: "turn_complete"; awaiting_response?: boolean }
  | { type: "caption_unavailable" | "reconnecting" | "ended" }
  | { type: "guidance" | "safety_fallback"; text: string; language?: VoiceLanguage }
  | { type: "interrupted"; reason: string }
  | { type: "error"; code: string; fallback: boolean }
  | { type: "confirmation"; session_id: string; confirmation_id: string; summary: string;
      expires_at: string; financial_readback?: FinancialReadback[] }
  | { type: "rights"; verified_statements: { text: string; sources: SourceLink[] }[]; disclaimer?: string }
  | { type: "legal_library"; passages: { quote: string; source_url: string; document_title: string;
      section?: string; subsection?: string; applicability_label?: string }[]; summary: { text: string }[] }
  | ({ type: "find_help_nearby" } & Nearby);

type LiveOptions = {
  sessionId: string;
  resume: boolean;
  language: VoiceLanguage;
  token: () => Promise<string>;
  onEvent: (event: LiveEvent) => void;
  onAudio: (frame: ArrayBuffer) => void;
  onClose: (code: number) => void;
};

export class LiveVoice {
  private socket?: WebSocket;
  private timer?: ReturnType<typeof setTimeout>;
  private stopped = false;
  private ready = false;
  private readyOnce = false;
  private resumeId?: string;
  private retried = false;

  constructor(private readonly options: LiveOptions) {}

  async connect() {
    try {
      const token = await this.options.token();
      if (this.stopped) return;
      const url = liveSocketUrl();
      if (!url) throw new Error("LIVE_UNAVAILABLE");
      const socket = new WebSocket(url);
      this.socket = socket;
      socket.binaryType = "arraybuffer";
      this.timer = setTimeout(() => {
        if (this.socket === socket) this.closeWith(1013);
      }, 15000);
      socket.onopen = () => {
        if (this.socket !== socket) return;
        socket.send(JSON.stringify({
          type: "start",
          token,
          session_id: this.options.sessionId,
          language: this.options.language,
          resume: this.options.resume,
          ...(this.retried && this.resumeId ? { resume_id: this.resumeId } : {}),
        }));
      };
      socket.onmessage = ({ data }) => {
        if (this.socket !== socket) return;
        if (data instanceof ArrayBuffer) {
          if (this.ready && data.byteLength > 0 && data.byteLength % 2 === 0) this.options.onAudio(data);
          return;
        }
        if (typeof data !== "string") return;
        let event: LiveEvent;
        try {
          event = JSON.parse(data);
          if (!event || typeof event.type !== "string") throw new Error("INVALID_EVENT");
        } catch {
          this.closeWith(1013);
          return;
        }
        if (event.type === "ready") {
          clearTimeout(this.timer);
          this.ready = this.readyOnce = true;
          this.resumeId = event.resume_id ?? undefined;
        } else if (event.type === "reconnecting") {
          this.ready = false;
          clearTimeout(this.timer);
          this.timer = setTimeout(() => this.closeWith(1013), 15000);
        }
        this.options.onEvent(event);
      };
      socket.onclose = ({ code }) => {
        if (this.socket !== socket) return;
        clearTimeout(this.timer);
        this.ready = false;
        this.socket = undefined;
        if (code === 1006 && this.options.resume && this.resumeId && !this.retried && navigator.onLine) {
          this.retried = true;
          this.options.onEvent({ type: "reconnecting" });
          this.timer = setTimeout(() => void this.connect(), 300);
        } else {
          this.closeWith(code);
        }
      };
    } catch (error) {
      if (!this.stopped) this.closeWith(error instanceof ApiError && error.status === 401 ? 4401 : 1013);
    }
  }

  sendAudio(frame: ArrayBuffer) {
    if (!this.ready || this.socket?.readyState !== WebSocket.OPEN) return;
    if (this.socket.bufferedAmount > 64000) this.closeWith(1013);
    else this.socket.send(frame);
  }

  control(type: "end" | "audio_end" | "interrupt") {
    if (this.readyOnce && this.socket?.readyState === WebSocket.OPEN) this.socket.send(JSON.stringify({ type }));
  }

  stop() {
    this.control("end");
    this.stopped = true;
    this.ready = false;
    clearTimeout(this.timer);
    const socket = this.socket;
    this.socket = undefined;
    socket?.close();
  }

  private closeWith(code: number) {
    this.stop();
    this.options.onClose(code);
  }
}
