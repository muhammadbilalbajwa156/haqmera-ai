class VoicePcmProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.target = 16000;
    this.buffer = new ArrayBuffer(1280);
    this.view = new DataView(this.buffer);
    this.samples = 0;
    this.weight = 0;
    this.sum = 0;
  }

  process(inputs) {
    const channel = inputs[0]?.[0];
    if (!channel) return true;
    const ratio = sampleRate / this.target;
    for (const value of channel) {
      let remaining = 1;
      // Average all input samples that cover each 16 kHz output sample.
      while (remaining > 1e-7) {
        const take = Math.min(remaining, ratio - this.weight);
        this.sum += take * value;
        this.weight += take;
        remaining -= take;
        if (this.weight >= ratio - 1e-7) {
          const pcm = Math.max(-1, Math.min(1, this.sum / ratio));
          this.view.setInt16(this.samples++ * 2, pcm < 0 ? pcm * 32768 : pcm * 32767, true);
          this.weight = 0;
          this.sum = 0;
          if (this.samples === this.buffer.byteLength / 2) {
            this.port.postMessage(this.buffer, [this.buffer]);
            this.buffer = new ArrayBuffer(1280);
            this.view = new DataView(this.buffer);
            this.samples = 0;
          }
        }
      }
    }
    return true;
  }
}

registerProcessor("voice-pcm", VoicePcmProcessor);
