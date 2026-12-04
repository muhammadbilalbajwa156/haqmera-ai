import { enhanceVoice, micConstraints } from "./enhance";

const INPUT_RATE = 16000;
const OUTPUT_RATE = 24000;
const LIVE_BUFFER_SECONDS = 0.2;

// AudioWorklet runs off the UI thread. Each transferred frame is 40 ms of mono PCM16 LE.
const workletSource = `
class HaqMeraPcm extends AudioWorkletProcessor {
  constructor() {
    super();
    this.frame = new DataView(new ArrayBuffer(1280));
    this.samples = 0;
    this.weight = 0;
    this.sum = 0;
  }

  process(inputs) {
    const channel = inputs[0]?.[0];
    if (!channel) return true;
    const ratio = sampleRate / ${INPUT_RATE};
    for (const value of channel) {
      let remaining = 1;
      while (remaining > 1e-7) {
        const portion = Math.min(remaining, ratio - this.weight);
        this.sum += portion * value;
        this.weight += portion;
        remaining -= portion;
        if (this.weight < ratio - 1e-7) continue;
        const sample = Math.max(-1, Math.min(1, this.sum / ratio));
        this.frame.setInt16(this.samples++ * 2, sample * (sample < 0 ? 32768 : 32767), true);
        this.weight = 0;
        this.sum = 0;
        if (this.samples === 640) {
          this.port.postMessage(this.frame.buffer, [this.frame.buffer]);
          this.frame = new DataView(new ArrayBuffer(1280));
          this.samples = 0;
        }
      }
    }
    return true;
  }
}
registerProcessor("haqmera-pcm", HaqMeraPcm);
`;

export function makeWav(frames: ArrayBuffer[]): Blob {
  const length = frames.reduce((total, frame) => total + frame.byteLength, 0);
  const header = new DataView(new ArrayBuffer(44));
  for (const [offset, text] of [[0, "RIFF"], [8, "WAVE"], [12, "fmt "], [36, "data"]] as const) {
    for (let index = 0; index < text.length; index++) header.setUint8(offset + index, text.charCodeAt(index));
  }
  header.setUint32(4, length + 36, true);
  header.setUint32(16, 16, true);
  header.setUint16(20, 1, true);
  header.setUint16(22, 1, true);
  header.setUint32(24, INPUT_RATE, true);
  header.setUint32(28, INPUT_RATE * 2, true);
  header.setUint16(32, 2, true);
  header.setUint16(34, 16, true);
  header.setUint32(40, length, true);
  return new Blob([header.buffer, ...frames], { type: "audio/wav" });
}

export function browserMicrophoneAvailable() {
  return typeof window !== "undefined" && typeof AudioContext !== "undefined" &&
    typeof AudioWorkletNode !== "undefined" && Boolean(navigator.mediaDevices?.getUserMedia);
}

// iOS only lets a media element play after it was first started inside a tap. Every reply reuses one
// element that is unlocked on the worker's first tap anywhere, so spoken replies that arrive seconds
// after the tap are not blocked.
const SILENCE = "data:audio/wav;base64,UklGRkQDAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YSADAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA==";
let sharedElement: HTMLAudioElement | undefined;
let unlocked = false;
export function sharedAudio() {
  sharedElement ??= new Audio();
  return sharedElement;
}
export function unlockSharedAudio() {
  if (unlocked || typeof Audio === "undefined") return;
  const element = sharedAudio();
  if (element.src && !element.paused) return;
  element.src = SILENCE;
  void element.play().then(() => { unlocked = true; }).catch(() => undefined);
}
if (typeof document !== "undefined") {
  for (const event of ["pointerdown", "touchend", "click", "keydown"]) {
    document.addEventListener(event, unlockSharedAudio, { capture: true, passive: true });
  }
}

export class VoiceAudio {
  private context?: AudioContext;
  private worklet?: Promise<void>;
  private capture?: { stream: MediaStream; input: MediaStreamAudioSourceNode; node: AudioWorkletNode; sink: GainNode };
  private sources = new Set<AudioBufferSourceNode>();
  private nextPlayback = 0;
  private player?: HTMLAudioElement;
  private audioUrl?: string;

  async unlock() {
    if (typeof AudioContext === "undefined") throw new Error("AUDIO_UNAVAILABLE");
    this.context ??= new AudioContext({ latencyHint: "interactive" });
    if (this.context.state !== "running") await this.context.resume();
    return this.context;
  }

  async record(signal: AbortSignal, onFrame: (frame: ArrayBuffer) => void) {
    if (!browserMicrophoneAvailable()) throw new Error("MIC_UNAVAILABLE");
    // Both calls originate from the worker's explicit microphone press.
    const unlocked = this.unlock();
    void unlocked.catch(() => undefined);
    const stream = await navigator.mediaDevices.getUserMedia({ audio: micConstraints });
    const stop = () => stream.getTracks().forEach((track) => track.stop());
    signal.addEventListener("abort", stop, { once: true });
    try {
      signal.throwIfAborted();
      const context = await unlocked;
      signal.throwIfAborted();
      if (!this.worklet) {
        const module = URL.createObjectURL(new Blob([workletSource], { type: "text/javascript" }));
        this.worklet = context.audioWorklet.addModule(module).catch((error) => {
          this.worklet = undefined;
          throw error;
        }).finally(() => URL.revokeObjectURL(module));
      }
      await this.worklet;
      signal.throwIfAborted();
      this.stopCapture();
      const input = context.createMediaStreamSource(stream);
      const node = new AudioWorkletNode(context, "haqmera-pcm");
      const sink = context.createGain();
      sink.gain.value = 0;
      this.capture = { stream, input, node, sink };
      node.port.onmessage = (event: MessageEvent<ArrayBuffer>) => {
        if (!signal.aborted && this.capture?.node === node) onFrame(event.data);
      };
      enhanceVoice(context, input).connect(node).connect(sink).connect(context.destination);
    } catch (error) {
      if (this.capture?.stream === stream) this.stopCapture();
      else stop();
      throw error;
    } finally {
      signal.removeEventListener("abort", stop);
    }
  }

  stopCapture() {
    if (!this.capture) return;
    const { stream, input, node, sink } = this.capture;
    this.capture = undefined;
    node.port.onmessage = null;
    node.port.close();
    stream.getTracks().forEach((track) => track.stop());
    input.disconnect();
    node.disconnect();
    sink.disconnect();
  }

  playPcm(frames: ArrayBuffer[], onEnd: () => void, live = false) {
    const context = this.context;
    if (!context || context.state !== "running") return false;
    const sampleCount = frames.reduce((total, frame) => total + frame.byteLength / 2, 0);
    if (!sampleCount) return false;
    const buffer = context.createBuffer(1, sampleCount, OUTPUT_RATE);
    const samples = buffer.getChannelData(0);
    let index = 0;
    for (const frame of frames) {
      const pcm = new DataView(frame);
      for (let offset = 0; offset < pcm.byteLength; offset += 2) samples[index++] = pcm.getInt16(offset, true) / 32768;
    }
    const node = context.createBufferSource();
    node.buffer = buffer;
    node.connect(context.destination);
    node.onended = () => {
      node.disconnect();
      this.sources.delete(node);
      if (!this.sources.size) onEnd();
    };
    const now = context.currentTime;
    const startupDelay = live ? LIVE_BUFFER_SECONDS : 0.025;
    // Buffer startup and recovery from an underrun. While queued, keep chunks contiguous.
    const start = this.nextPlayback > now ? this.nextPlayback : now + startupDelay;
    this.nextPlayback = start + buffer.duration;
    this.sources.add(node);
    node.start(start);
    return true;
  }

  async playEncoded(base64: string, mimeType: string, onEnd: () => void, onError: () => void) {
    this.stopPlayback();
    if (typeof Audio === "undefined") throw new Error("AUDIO_UNAVAILABLE");
    const bytes = Uint8Array.from(atob(base64), (character) => character.charCodeAt(0));
    this.audioUrl = URL.createObjectURL(new Blob([bytes], { type: mimeType }));
    await this.playUrl(this.audioUrl, onEnd, onError, true);
  }

  /** Plays a clip by URL (a recorded voice-bank sentence, or a blob from playEncoded). */
  async playUrl(url: string, onEnd: () => void, onError: () => void, keepUrl = false) {
    if (!keepUrl) this.stopPlayback();
    if (typeof Audio === "undefined") throw new Error("AUDIO_UNAVAILABLE");
    const player = sharedAudio();
    player.pause();
    player.src = url;
    this.player = player;
    player.onended = () => {
      this.stopPlayback();
      onEnd();
    };
    player.onerror = () => {
      this.stopPlayback();
      onError();
    };
    await player.play();
  }

  stopPlayback() {
    for (const source of this.sources) {
      source.onended = null;
      source.stop();
      source.disconnect();
    }
    this.sources.clear();
    this.nextPlayback = 0;
    if (this.player) {
      this.player.onended = this.player.onerror = null;
      this.player.pause();
      this.player.removeAttribute("src");
      this.player = undefined;
    }
    if (this.audioUrl) URL.revokeObjectURL(this.audioUrl);
    this.audioUrl = undefined;
  }

  dispose() {
    this.stopCapture();
    this.stopPlayback();
    void this.context?.close().catch(() => undefined);
  }
}
