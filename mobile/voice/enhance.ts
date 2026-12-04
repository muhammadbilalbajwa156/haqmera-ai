// Microphone clean-up before speech recognition: the browser's own echo, noise and gain control, then a
// small Web Audio chain that cuts low rumble, evens out loud and quiet speech, lifts quiet voices and
// limits peaks so a worker speaking softly or far from the phone is still transcribed well.

export const micConstraints: MediaTrackConstraints = {
  channelCount: 1,
  echoCancellation: true,
  noiseSuppression: true,
  autoGainControl: true,
};

/** Connects `input` through the voice enhancer and returns the last node (connect it onward). */
export function enhanceVoice(context: BaseAudioContext, input: AudioNode): AudioNode {
  try {
    const rumble = context.createBiquadFilter();
    rumble.type = "highpass";
    rumble.frequency.value = 85; // fans, traffic and handling noise sit below the voice

    const clarity = context.createBiquadFilter();
    clarity.type = "peaking";
    clarity.frequency.value = 3000; // consonants, which carry most of what the recogniser needs
    clarity.Q.value = 0.9;
    clarity.gain.value = 4;

    const leveler = context.createDynamicsCompressor();
    leveler.threshold.value = -36;
    leveler.knee.value = 12;
    leveler.ratio.value = 4;
    leveler.attack.value = 0.005;
    leveler.release.value = 0.2;

    const boost = context.createGain();
    boost.gain.value = 2.8; // about +9 dB of make-up gain for quiet speakers

    const limiter = context.createDynamicsCompressor();
    limiter.threshold.value = -3;
    limiter.knee.value = 0;
    limiter.ratio.value = 20;
    limiter.attack.value = 0.001;
    limiter.release.value = 0.1;

    input.connect(rumble).connect(clarity).connect(leveler).connect(boost).connect(limiter);
    return limiter;
  } catch {
    return input; // an older browser without these nodes: send the plain microphone
  }
}

/** A MediaStream carrying the enhanced microphone, for MediaRecorder. Falls back to the raw stream. */
export function enhancedStream(context: AudioContext, raw: MediaStream): { stream: MediaStream; release: () => void } {
  try {
    const source = context.createMediaStreamSource(raw);
    const out = enhanceVoice(context, source);
    const detach = (node: AudioNode) => { try { node.disconnect(); } catch { /* already detached */ } };
    if (out === source) return { stream: raw, release: () => detach(source) };
    const destination = context.createMediaStreamDestination();
    out.connect(destination);
    return {
      stream: destination.stream,
      release: () => {
        detach(source);
        detach(out);
      },
    };
  } catch {
    return { stream: raw, release: () => undefined };
  }
}
