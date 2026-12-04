const copy = {
  en: {
    voice: "HaqMera voice", experimental: "Experimental", amount: "Amount heard (PKR)", paymentDate: "Payment date", workDate: "Work date", caption: "Could not transcribe that. Try again or type.",
    language: "Language", signIn: "Sign in", token: "Firebase ID token", useToken: "Use token",
    emailChoice: "Sign in with a test account", firebaseKey: "Firebase web API key", email: "Email", password: "Password",
    mic: "Start microphone", stop: "Stop microphone", sendVoice: "Send recording",
    micHint: "Your microphone starts when you press the button. Allow access when asked.",
    resume: "Allow Google to cache recent conversation for reconnecting", interrupt: "Interrupt", mute: "Mute sound", unmute: "Unmute sound",
    repeat: "Repeat", hearMore: "Hear more", retryVoice: "Retry recording", switchText: "Switch to text", end: "End", signOut: "Sign out", transcript: "Transcript",
    message: "Message", send: "Send", you: "You", assistant: "HaqMera", idle: "Ready",
    document: "Evidence document", upload: "Upload document", uploaded: "Document saved to the Evidence Vault.",
    connecting: "Connecting…", listening: "Listening…", recording: "Recording… Press again to send.",
    speaking: "Speaking…", processing: "Processing…", fallback: "Live unavailable. Press the microphone to record a voice turn, or type.",
    permission: "Microphone unavailable. Check permissions or type.", playback: "Press Repeat to play the reply.",
    failed: "That request could not be completed. Try again or type.", expired: "Sign in again to continue.",
    offline: "Connection lost. Reconnect to continue.", review: "Review before saving", approve: "Confirm", reject: "Decline",
  },
  ur: {
    voice: "حق میرا کی آواز", experimental: "آزمائشی", amount: "سنی گئی رقم (روپے)", paymentDate: "ادائیگی کی تاریخ", workDate: "کام کی تاریخ", caption: "یہ بات لکھی نہیں جا سکی۔ دوبارہ بولیں یا لکھیں۔",
    language: "زبان", signIn: "سائن اِن کریں", token: "فائر بیس آئی ڈی ٹوکن", useToken: "ٹوکن استعمال کریں",
    emailChoice: "ٹیسٹ اکاؤنٹ سے سائن اِن کریں", firebaseKey: "فائر بیس ویب اے پی آئی کلید", email: "ای میل", password: "پاس ورڈ",
    mic: "مائیک شروع کریں", stop: "مائیک بند کریں", sendVoice: "ریکارڈنگ بھیجیں",
    micHint: "بٹن دبانے پر مائیک چلے گا۔ اجازت مانگی جائے تو دیں۔",
    resume: "دوبارہ جڑنے کے لیے گوگل کو حالیہ گفتگو عارضی طور پر رکھنے دیں", interrupt: "آواز روکیں", mute: "آواز بند", unmute: "آواز کھولیں",
    repeat: "دوبارہ سنیں", hearMore: "مزید سنیں", retryVoice: "ریکارڈنگ دوبارہ بھیجیں", switchText: "لکھ کر بات کریں", end: "ختم کریں", signOut: "سائن آؤٹ", transcript: "گفتگو",
    message: "پیغام", send: "بھیجیں", you: "آپ", assistant: "حق میرا", idle: "تیار",
    document: "ثبوت کی دستاویز", upload: "دستاویز اپ لوڈ کریں", uploaded: "دستاویز ثبوت کے خانے میں محفوظ ہو گئی۔",
    connecting: "جڑ رہا ہے…", listening: "سن رہا ہے…", recording: "ریکارڈ ہو رہا ہے… بھیجنے کے لیے دوبارہ دبائیں۔",
    speaking: "بول رہا ہے…", processing: "جواب تیار ہو رہا ہے…", fallback: "براہ راست آواز دستیاب نہیں۔ مائیک سے ریکارڈ کریں یا لکھیں۔",
    permission: "مائیک دستیاب نہیں۔ اجازت دیکھیں یا لکھیں۔", playback: "سننے کے لیے دوبارہ سنیں دبائیں۔",
    failed: "درخواست پوری نہیں ہو سکی۔ پھر کوشش کریں یا لکھیں۔", expired: "جاری رکھنے کے لیے پھر سائن اِن کریں۔",
    offline: "رابطہ ٹوٹ گیا۔ جاری رکھنے کے لیے دوبارہ جڑیں۔", review: "محفوظ کرنے سے پہلے دیکھیں", approve: "تصدیق کریں", reject: "منسوخ کریں",
  },
  pa: {
    voice: "حق میرا دی آواز", experimental: "آزمائشی", amount: "سنی ہوئی رقم (روپے)", paymentDate: "ادائیگی دی تاریخ", workDate: "کم دی تاریخ", caption: "ایہہ گل لکھی نئیں جا سکی۔ فیر آکھو یا لکھو۔",
    language: "بولی", signIn: "سائن اِن کرو", token: "فائر بیس آئی ڈی ٹوکن", useToken: "ٹوکن ورتو",
    emailChoice: "ٹیسٹ اکاؤنٹ نال سائن اِن کرو", firebaseKey: "فائر بیس ویب اے پی آئی کنجی", email: "ای میل", password: "پاس ورڈ",
    mic: "مائیک چالو کرو", stop: "مائیک بند کرو", sendVoice: "ریکارڈنگ گھلو",
    micHint: "بٹن دبا کے مائیک چلے گا۔ اجازت منگے تے دے دیو۔",
    resume: "دوبارہ جڑن لئی گوگل نوں حالیہ گل بات تھوڑی دیر لئی رکھن دیو", interrupt: "آواز روکو", mute: "آواز بند", unmute: "آواز کھولو",
    repeat: "فیر سنو", hearMore: "ہور سنو", retryVoice: "ریکارڈنگ فیر گھلو", switchText: "لکھ کے گل کرو", end: "مکاؤ", signOut: "سائن آؤٹ", transcript: "گل بات",
    message: "سنیہا", send: "گھلو", you: "تسی", assistant: "حق میرا", idle: "تیار",
    document: "ثبوت دی دستاویز", upload: "دستاویز اپ لوڈ کرو", uploaded: "دستاویز ثبوت والے خانے وچ محفوظ ہو گئی۔",
    connecting: "جڑ ریا اے…", listening: "سن ریا اے…", recording: "ریکارڈ ہون ڈیا اے… گھلن لئی فیر دباؤ۔",
    speaking: "بول ریا اے…", processing: "جواب تیار ہون ڈیا اے…", fallback: "لائیو آواز موجود نئیں۔ مائیک نال ریکارڈ کرو یا لکھو۔",
    permission: "مائیک موجود نئیں۔ اجازت ویکھو یا لکھو۔", playback: "سنن لئی فیر سنو دباؤ۔",
    failed: "کم پورا نئیں ہو سکیا۔ فیر کوشش کرو یا لکھو۔", expired: "جاری رکھن لئی فیر سائن اِن کرو۔",
    offline: "رابطہ ٹٹ گیا۔ جاری رکھن لئی فیر جڑو۔", review: "محفوظ کرن توں پہلاں ویکھو", approve: "تصدیق کرو", reject: "رد کرو",
  },
};

const $ = (id) => document.getElementById(id);
const apiRoot = new URL("../../", location.href);
const language = () => $("language").value;
const t = (key) => copy[language()][key];
let token, sessionId, voiceSessionId, socket, resumeId, capture, context;
let muted = false, quiet = false, liveReady = false, fallback = false, retried = false;
let action = 0, busy = false, fallbackSeconds = 15, stopAfter, currentStatus = "idle";
let nextPlayback = 0, currentAudio = [], lastReply, mp3, mp3Url, replyRequest;
let uploadKey, uploadRequest;
let voiceOptions = {}, liveVoice;
const sources = new Set();
const transcripts = {input: "", output: ""};
const reviews = new Set();

function status(key, state = key) {
  currentStatus = key;
  $("status").textContent = t(key);
  $("status").dataset.state = state;
}

function renderVoice() {
  const selected = liveVoice ?? voiceOptions[language()];
  const indicator = $("activeVoice");
  indicator.hidden = !selected;
  if (!selected) return;
  const locale = $("language").selectedOptions[0].textContent;
  const name = document.createElement("bdi");
  name.textContent = selected.name;
  indicator.replaceChildren(t("voice") + " · ", name, " · " + locale);
  if (selected.experimental) indicator.append(" · " + t("experimental"));
}

function renderLanguage() {
  document.documentElement.lang = language();
  document.documentElement.dir = language() === "en" ? "ltr" : "rtl";
  document.querySelectorAll("[data-copy]").forEach(el => { el.textContent = t(el.dataset.copy); });
  $("mic").textContent = t(capture ? (fallback ? "sendVoice" : "stop") : "mic");
  $("mute").textContent = t(muted ? "unmute" : "mute");
  $("status").textContent = t(currentStatus);
  renderVoice();
  renderPlaybackControls();
}

function renderPlaybackControls() {
  $("repeat").disabled = !lastReply || quiet || muted;
  $("hearMore").hidden = !(lastReply?.chunk + 1 < lastReply?.chunkCount);
  $("hearMore").disabled = quiet || muted;
}

async function api(path, body, {auth = token, key, signal} = {}) {
  const headers = {"Authorization": `Bearer ${auth}`};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (key) headers["Idempotency-Key"] = key;
  const response = await fetch(new URL(path, apiRoot), {
    method: body === undefined ? "GET" : "POST", headers, signal,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return responseData(response);
}

async function responseData(response) {
  const payload = await response.json().catch(() => ({}));
  if (!response.ok || !payload.ok) {
    const error = new Error(payload.error?.code || "REQUEST_FAILED");
    error.status = response.status;
    throw error;
  }
  return payload.data;
}

function showError(error) {
  if (error.name === "AbortError") return;
  if (error.status === 401) {
    signOut();
    status("expired", "error");
  } else {
    status(navigator.onLine ? "failed" : "offline", "error");
  }
}

function addLine(source, text) {
  if (!text) return;
  const row = document.createElement("li");
  row.dir = "auto";
  row.textContent = `${t(source === "input" ? "you" : "assistant")} · ${text}`;
  $("lines").append(row);
  while ($("lines").children.length > 60) $("lines").firstElementChild.remove();
  row.scrollIntoView({block: "nearest"});
  return row;
}

function addLink(row, value, label) {
  if (!row || !value) return;
  let url;
  try { url = new URL(value); } catch { return; }
  if (url.protocol !== "https:") return;
  const link = document.createElement("a");
  link.href = url.href;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.textContent = label || url.hostname;
  row.append(" ", link);
}

function showNearby(result, showMessage = true) {
  if (showMessage) addLine("output", result.message);
  for (const office of result.offices) {
    const row = addLine("output", [office.name, office.address, office.phone, office.distance_label].filter(Boolean).join(" · "));
    addLink(row, office.directions_url, office.directions_label);
    addLink(row, office.source_url);
    if (office.phone_source_url !== office.source_url) addLink(row, office.phone_source_url);
  }
  if (result.maps_attribution) addLine("output", result.maps_attribution);
}

function flushTranscript(source) {
  addLine(source, transcripts[source]);
  transcripts[source] = "";
  $("liveLine").textContent = transcripts.input || transcripts.output;
}

function appendTranscript({source, text, final}) {
  if (!(source in transcripts)) return;
  transcripts[source] += text;
  $("liveLine").textContent = transcripts[source];
  if (final) flushTranscript(source);
}

async function audioContext() {
  context ||= new AudioContext({latencyHint: "interactive"});
  if (context.state !== "running") await context.resume();
  return context;
}

async function startCapture(onPcm, generation) {
  if (!navigator.mediaDevices?.getUserMedia) throw new Error("MIC_UNAVAILABLE");
  const audio = await audioContext();
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: {channelCount: 1, echoCancellation: true, noiseSuppression: true},
  });
  try {
    await audio.audioWorklet.addModule("pcm-worklet.js");
    if (generation !== action) {
      stream.getTracks().forEach(track => track.stop());
      return false;
    }
    const input = audio.createMediaStreamSource(stream);
    const worklet = new AudioWorkletNode(audio, "voice-pcm");
    const sink = audio.createGain();
    sink.gain.value = 0;
    input.connect(worklet).connect(sink).connect(audio.destination);
    worklet.port.onmessage = event => onPcm(event.data);
    capture = {stream, input, worklet, sink};
    renderLanguage();
    return true;
  } catch (error) {
    stream.getTracks().forEach(track => track.stop());
    throw error;
  }
}

function stopCapture() {
  clearTimeout(stopAfter);
  if (capture) {
    capture.worklet.port.onmessage = null;
    capture.stream.getTracks().forEach(track => track.stop());
    capture.input.disconnect();
    capture.worklet.disconnect();
    capture.sink.disconnect();
    capture = undefined;
  }
  renderLanguage();
}

function stopPlayback() {
  sources.forEach(node => { try { node.stop(); } catch {} });
  sources.clear();
  nextPlayback = 0;
  if (mp3) mp3.pause();
  if (mp3Url) URL.revokeObjectURL(mp3Url);
  mp3 = mp3Url = undefined;
}

function playPcm(chunks) {
  if (muted || quiet || !context || context.state !== "running") return;
  const length = chunks.reduce((total, chunk) => total + chunk.byteLength / 2, 0);
  const buffer = context.createBuffer(1, length, 24000);
  const samples = buffer.getChannelData(0);
  let offset = 0;
  for (const chunk of chunks) {
    const data = new DataView(chunk);
    for (let i = 0; i < data.byteLength; i += 2) samples[offset++] = data.getInt16(i, true) / 32768;
  }
  const node = context.createBufferSource();
  node.buffer = buffer;
  node.connect(context.destination);
  node.onended = () => {
    sources.delete(node);
    if (!sources.size && currentStatus === "speaking") status(capture ? "listening" : "idle");
  };
  sources.add(node);
  const start = Math.max(context.currentTime + 0.02, nextPlayback);
  nextPlayback = start + buffer.duration;
  node.start(start);
  status("speaking");
}

function control(type) {
  if (socket?.readyState === WebSocket.OPEN && liveReady) socket.send(JSON.stringify({type}));
}

function closeLive() {
  control("end");
  const previous = socket;
  socket = undefined;
  liveReady = false;
  resumeId = undefined;
  previous?.close();
}

function useFallback() {
  closeLive();
  stopCapture();
  stopPlayback();
  currentAudio = [];
  flushTranscript("input");
  flushTranscript("output");
  fallback = true;
  status("fallback", "error");
}

function onLive(data) {
  if (data instanceof ArrayBuffer) {
    currentAudio.push(data);
    if (!muted && context?.state !== "running") status("playback", "error");
    if (context && nextPlayback - context.currentTime < 15) playPcm([data]);
    return;
  }
  const event = JSON.parse(data);
  switch (event.type) {
    case "ready":
      liveReady = true;
      resumeId = event.resume_id;
      liveVoice = event.voice;
      renderVoice();
      quiet = event.quiet;
      renderPlaybackControls();
      status(capture ? "listening" : "idle");
      break;
    case "quiet":
      quiet = event.enabled;
      if (quiet) {
        stopPlayback();
        if (currentStatus === "speaking") status(capture ? "listening" : "idle");
      }
      renderPlaybackControls();
      break;
    case "transcript": appendTranscript(event); break;
    case "transcript_interim": $("liveLine").textContent = event.text; break;
    case "caption_unavailable": addLine("input", t("caption")); break;
    case "guidance": addLine("output", event.text); break;
    case "find_help_nearby": showNearby(event); break;
    case "speech":
      if (event.active || currentStatus !== "speaking") status(event.active ? "listening" : "processing");
      break;
    case "interrupted":
      stopPlayback();
      flushTranscript("output");
      currentAudio = [];
      status(capture ? "listening" : "idle");
      break;
    case "turn_complete":
      flushTranscript("input");
      flushTranscript("output");
      if (currentAudio.length) {
        lastReply = {pcm: currentAudio};
        renderPlaybackControls();
      }
      currentAudio = [];
      if (!sources.size) status(event.awaiting_response ? "processing" : capture ? "listening" : "idle");
      break;
    case "rights":
      for (const statement of event.verified_statements) {
        addLine("output", statement.text);
        const row = $("lines").lastElementChild;
        for (const source of statement.sources) {
          const url = new URL(source.url);
          if (!["https:", "http:"].includes(url.protocol)) continue;
          const link = document.createElement("a");
          link.href = url;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          link.textContent = [source.title, source.section].filter(Boolean).join(" · ");
          row.append(" ", link);
        }
      }
      addLine("output", event.disclaimer);
      break;
    case "legal_library":
      for (const passage of event.passages) {
        if (passage.applicability) addLine("output", passage.applicability_label ?? passage.applicability);
        const row = addLine("output", passage.quote);
        const section = passage.subsection ? `${passage.section}(${passage.subsection})` : passage.section;
        addLink(row, passage.source_url, [passage.document_title, section].filter(Boolean).join(" · "));
      }
      for (const claim of event.summary) addLine("output", claim.text);
      break;
    case "confirmation": addReview(event); break;
    case "reconnecting":
      liveReady = false;
      stopPlayback();
      currentAudio = [];
      status("connecting");
      break;
    case "error":
      if (event.code === "UNAUTHENTICATED") {
        signOut();
        status("expired", "error");
      } else if (event.fallback) useFallback();
      else {
        closeLive();
        stopCapture();
        stopPlayback();
        status("failed", "error");
      }
      break;
    case "ended": status("idle"); break;
  }
}

function connectLive(reconnect = false) {
  const url = new URL("voice/live", apiRoot);
  url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(url);
  socket = ws;
  ws.binaryType = "arraybuffer";
  status("connecting");
  ws.onopen = () => {
    if (socket !== ws) return;
    ws.send(JSON.stringify({
      type: "start", token, session_id: sessionId, language: language(), resume: $("resume").checked,
      ...(reconnect && resumeId ? {resume_id: resumeId} : {}),
    }));
  };
  ws.onmessage = event => { if (socket === ws) onLive(event.data); };
  ws.onclose = event => {
    if (socket !== ws) return;
    liveReady = false;
    if (event.code === 4401) {
      signOut();
      status("expired", "error");
    } else if (event.code === 1000) {
      closeLive();
      stopCapture();
      status("idle");
    } else if (resumeId && !retried && event.code === 1006 && navigator.onLine) {
      retried = true;
      stopPlayback();
      currentAudio = [];
      setTimeout(() => { if (socket === ws) connectLive(true); }, 300);
    } else {
      useFallback();
    }
  };
}

function addReview(pending, endpoint = "agent/confirm") {
  const {confirmation_id: id, session_id: session, summary, expires_at: expires} = pending;
  if (!id || !session || reviews.has(id)) return;
  reviews.add(id);
  const section = document.createElement("section");
  section.className = "review";
  if (endpoint === "voice/confirm-action") section.dataset.voiceSession = session;
  const heading = document.createElement("h2");
  heading.textContent = t("review");
  const detail = document.createElement("p");
  detail.dir = "auto";
  detail.textContent = summary;
  section.append(heading, detail);
  for (const row of pending.financial_readback ?? []) {
    const values = document.createElement("dl");
    values.className = "financial-readback";
    for (const [key, label] of [["amount_pkr", "amount"], ["work_date", "workDate"], ["payment_date", "paymentDate"]]) {
      if (row[key] == null) continue;
      const term = document.createElement("dt");
      term.textContent = t(label);
      const description = document.createElement("dd");
      const value = document.createElement("bdi");
      value.dir = "ltr";
      value.textContent = row[key];
      description.append(value);
      values.append(term, description);
    }
    section.append(values);
  }
  const buttons = [];
  let decision;
  for (const approved of [true, false]) {
    const button = document.createElement("button");
    const key = crypto.randomUUID();
    button.textContent = t(approved ? "approve" : "reject");
    button.onclick = async () => {
      if (expires && Date.parse(expires) <= Date.now()) {
        section.remove();
        status("failed", "error");
        return;
      }
      decision ??= approved;
      const generation = action;
      buttons.forEach(item => { item.disabled = true; });
      try {
        const body = endpoint === "voice/confirm-action"
          ? {session_id: session, confirmation_id: id, transcript: approved ? "yes" : "no", utterance_id: key}
          : {session_id: session, confirmation_id: id, approved};
        const result = await api(endpoint, body, {key: endpoint === "agent/confirm" ? key : undefined});
        if (generation !== action) return;
        const answer = result.assistant ?? result;
        addLine("output", result.text ?? answer.message);
        if (result.status === "select_employer") {
          buttons[1].disabled = false;
          decision = undefined;
          return;
        }
        if (["failed", "permission_denied", "retry", "ask_again"].includes(result.status)) throw new Error("APPROVAL_FAILED");
        section.remove();
      } catch (error) {
        if (generation === action) showError(error);
        // A retry reuses the exact decision and its idempotency key.
        buttons[decision ? 0 : 1].disabled = false;
      }
    };
    buttons.push(button);
    section.append(button);
  }
  $("reviews").append(section);
}

function makeWav(chunks) {
  const size = chunks.reduce((total, item) => total + item.byteLength, 0);
  const buffer = new ArrayBuffer(44 + size);
  const data = new DataView(buffer);
  for (const [offset, text] of [[0, "RIFF"], [8, "WAVE"], [12, "fmt "], [36, "data"]]) {
    for (let i = 0; i < text.length; i++) data.setUint8(offset + i, text.charCodeAt(i));
  }
  data.setUint32(4, 36 + size, true);
  data.setUint32(16, 16, true);
  data.setUint16(20, 1, true);
  data.setUint16(22, 1, true);
  data.setUint32(24, 16000, true);
  data.setUint32(28, 32000, true);
  data.setUint16(32, 2, true);
  data.setUint16(34, 16, true);
  data.setUint32(40, size, true);
  let offset = 44;
  for (const chunk of chunks) {
    new Uint8Array(buffer, offset, chunk.byteLength).set(new Uint8Array(chunk));
    offset += chunk.byteLength;
  }
  return buffer;
}

let recorded = [];
let pendingRecording;

function setPendingRecording(recording) {
  pendingRecording = recording;
  $("retryVoice").hidden = !recording;
}

async function playReply(chunk = lastReply?.chunk ?? 0) {
  if (!lastReply || quiet || muted) return;
  const reply = lastReply;
  const generation = action;
  const controller = new AbortController();
  replyRequest?.abort();
  replyRequest = controller;
  stopPlayback();
  try {
    await audioContext();
    if (controller.signal.aborted || generation !== action) return;
    if (reply.pcm) {
      playPcm(reply.pcm);
      return;
    }
    if (!reply.audio[chunk]) {
      const result = await api("voice/synthesize", {
        session_id: reply.session, response_id: reply.id, chunk_index: chunk, allow_experimental: reply.language === "pa",
      }, {signal: controller.signal});
      reply.audio[chunk] = result.audio;
    }
    if (controller.signal.aborted || quiet || muted || generation !== action) return;
    if (!reply.audio[chunk]) {
      status("failed", "error");
      return;
    }
    const bytes = Uint8Array.from(atob(reply.audio[chunk].audio_base64), char => char.charCodeAt(0));
    mp3Url = URL.createObjectURL(new Blob([bytes], {type: "audio/mpeg"}));
    mp3 = new Audio(mp3Url);
    mp3.onended = () => { if (currentStatus === "speaking") status("idle"); };
    await mp3.play();
    if (controller.signal.aborted || quiet || muted || generation !== action) return;
    reply.chunk = chunk;
    renderPlaybackControls();
    status("speaking");
  } catch (error) {
    if (generation === action && error.name !== "AbortError") status("playback", "error");
  }
}

async function fallbackTurn(generation) {
  if (!pendingRecording) {
    const chunks = recorded;
    recorded = [];
    stopCapture();
    if (!chunks.length) {
      status("fallback");
      return;
    }
    setPendingRecording({
      audio: new Blob([makeWav(chunks)], {type: "audio/wav"}),
      utterance: crypto.randomUUID(), language: language(), session: voiceSessionId,
    });
  }
  const recording = pendingRecording;
  busy = true;
  $("mic").disabled = true;
  $("retryVoice").disabled = true;
  status("processing");
  const controller = new AbortController();
  replyRequest = controller;
  try {
    if (!recording.session) {
      const session = await api("voice/session", {language: recording.language}, {signal: controller.signal});
      if (generation !== action || controller.signal.aborted) return;
      recording.session = voiceSessionId = session.session_id;
      fallbackSeconds = Math.min(15, session.limits.audio_seconds);
    }
    const fields = new FormData();
    fields.set("session_id", recording.session);
    fields.set("utterance_id", recording.utterance);
    fields.set("language_hint", recording.language);
    fields.set("audio", recording.audio, "turn.wav");
    const response = await fetch(new URL("voice/message", apiRoot), {
      method: "POST", body: fields, headers: {"Authorization": `Bearer ${token}`}, signal: controller.signal,
    });
    const result = await responseData(response);
    if (generation !== action || controller.signal.aborted) return;
    if (result.retryable) {
      addLine("output", result.text);
      status("failed", "error");
      return;
    }
    setPendingRecording(undefined);
    addLine("input", result.transcription?.text);
    addLine("output", result.text);
    for (const item of result.assistant?.results ?? []) {
      if (item.data?.help_nearby) showNearby(item.data.help_nearby, false);
    }
    if (result.pending_confirmation) {
      const pending = result.pending_confirmation;
      addReview({
        ...pending,
        summary: result.confirmation_readback ?? pending.change.summary_for_user,
        financial_readback: result.financial_readback,
      }, "voice/confirm-action");
    }
    status("idle");
    if (!result.interrupted && result.speakable?.first && result.response_id) {
      lastReply = {
        session: recording.session, id: result.response_id, language: result.assistant?.language ?? recording.language,
        chunk: 0, chunkCount: 1 + result.speakable.more.length, audio: [],
      };
      renderPlaybackControls();
      await playReply();
    }
  } catch (error) {
    if (generation === action) {
      if ([400, 403, 404, 410, 413, 415, 422].includes(error.status)) setPendingRecording(undefined);
      if ([404, 410].includes(error.status)) voiceSessionId = undefined;
      showError(error);
    }
  } finally {
    if (generation === action) {
      busy = false;
      $("mic").disabled = Boolean(pendingRecording);
      $("retryVoice").disabled = false;
    }
  }
}

async function microphone() {
  if (busy || !token) return;
  if (capture) {
    if (fallback) await fallbackTurn(action);
    else {
      stopCapture();
      control("audio_end");
      status(liveReady ? "processing" : "idle");
    }
    return;
  }
  busy = true;
  $("mic").disabled = true;
  const generation = ++action;
  try {
    if (fallback) {
      recorded = [];
      if (await startCapture(chunk => recorded.push(chunk), generation)) {
        status("recording");
        stopAfter = setTimeout(() => { if (capture && generation === action) void fallbackTurn(generation); }, fallbackSeconds * 1000);
      }
    } else {
      if (await startCapture(chunk => {
        if (!liveReady || socket?.readyState !== WebSocket.OPEN) return;
        if (socket.bufferedAmount > 64000) useFallback();
        else socket.send(chunk);
      }, generation)) {
        if (liveReady) status("listening");
        else {
          closeLive();
          retried = false;
          connectLive();
        }
      }
    }
  } catch {
    if (generation === action) status("permission", "error");
  } finally {
    if (generation === action) {
      busy = false;
      $("mic").disabled = false;
    }
  }
}

function endVoice({preserveFallback = false} = {}) {
  ++action;
  replyRequest?.abort();
  busy = false;
  $("mic").disabled = false;
  closeLive();
  stopCapture();
  stopPlayback();
  flushTranscript("input");
  flushTranscript("output");
  recorded = [];
  setPendingRecording(undefined);
  currentAudio = [];
  lastReply = undefined;
  renderPlaybackControls();
  if (voiceSessionId && !preserveFallback) {
    void api("voice/end", {session_id: voiceSessionId}).catch(() => {});
    $("reviews").querySelectorAll("[data-voice-session]").forEach(section => {
      if (section.dataset.voiceSession === voiceSessionId) section.remove();
    });
    voiceSessionId = undefined;
  }
  fallback = false;
  liveVoice = undefined;
  renderVoice();
  status("idle");
}

async function signIn(candidate) {
  const generation = ++action;
  const [session, preferences] = await Promise.all([
    api("sessions", {}, {auth: candidate}),
    api("voice/preferences", undefined, {auth: candidate}),
  ]);
  if (generation !== action) return;
  token = candidate;
  sessionId = session.session_id;
  $("language").value = preferences.preferences.language;
  quiet = preferences.preferences.quiet_mode;
  voiceOptions = preferences.voices ?? {};
  $("auth").hidden = true;
  $("assistant").hidden = false;
  $("token").value = "";
  $("password").value = "";
  renderLanguage();
  status("idle");
}

function signOut() {
  endVoice();
  uploadRequest?.abort();
  uploadKey = undefined;
  $("document").value = "";
  token = sessionId = undefined;
  voiceOptions = {};
  renderVoice();
  $("lines").replaceChildren();
  $("reviews").replaceChildren();
  $("text").value = "";
  $("assistant").hidden = true;
  $("auth").hidden = false;
  $("resume").checked = false;
  reviews.clear();
}

$("tokenForm").onsubmit = async event => {
  event.preventDefault();
  try { await signIn($("token").value.trim()); } catch (error) { showError(error); }
};

$("emailForm").onsubmit = async event => {
  event.preventDefault();
  const address = new URL("https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword");
  address.searchParams.set("key", $("firebaseKey").value.trim());
  try {
    const response = await fetch(address, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({email: $("email").value.trim(), password: $("password").value, returnSecureToken: true}),
    });
    if (!response.ok) throw new Error("SIGN_IN_FAILED");
    const {idToken} = await response.json();
    await signIn(idToken);
  } catch (error) {
    showError(error);
  } finally {
    $("password").value = "";
  }
};

$("language").onchange = () => {
  if (token) endVoice();
  renderLanguage();
};
$("mic").onclick = microphone;
$("repeat").onclick = () => void playReply();
$("hearMore").onclick = () => void playReply(lastReply.chunk + 1);
$("retryVoice").onclick = () => { if (!busy && pendingRecording) void fallbackTurn(action); };
$("end").onclick = endVoice;
$("signOut").onclick = signOut;
$("switchText").onclick = () => { endVoice({preserveFallback: true}); $("text").focus(); };
$("interrupt").onclick = () => {
  stopPlayback();
  replyRequest?.abort();
  control("interrupt");
  if (voiceSessionId) {
    void api("voice/interrupt", {session_id: voiceSessionId}).catch(() => {});
  }
  if (fallback) {
    recorded = [];
    setPendingRecording(undefined);
    stopCapture();
    if (!busy) $("mic").disabled = false;
  }
  status(capture ? "listening" : "idle");
};
$("mute").onclick = () => {
  muted = !muted;
  if (muted) {
    stopPlayback();
    if (currentStatus === "speaking") status(capture ? "listening" : "idle");
  }
  $("mute").setAttribute("aria-pressed", String(muted));
  renderLanguage();
};

$("textForm").onsubmit = async event => {
  event.preventDefault();
  const input = $("text").value.trim();
  if (!input) return;
  endVoice({preserveFallback: true});
  const generation = action;
  const send = $("textForm").querySelector("button");
  send.disabled = true;
  addLine("input", input);
  $("text").value = "";
  status("processing");
  try {
    const answer = await api("assistant/message", {
      session_id: sessionId, text: input, source: "text", client_language: language(), client_script: "native",
      client_operation_id: crypto.randomUUID(),
    });
    if (generation !== action) return;
    addLine("output", answer.message);
    for (const item of answer.results ?? []) {
      if (item.data?.help_nearby) showNearby(item.data.help_nearby, false);
    }
    if (answer.pending_confirmation) {
      addReview({...answer.pending_confirmation, summary: answer.pending_confirmation.change.summary_for_user});
    }
    status("idle");
  } catch (error) {
    if (generation === action) {
      $("text").value = input;
      showError(error);
    }
  } finally {
    send.disabled = false;
  }
};

$("document").onchange = () => { uploadKey = undefined; };
$("documentForm").onsubmit = async event => {
  event.preventDefault();
  const field = $("document");
  const file = field.files[0];
  if (!token || !file) return;
  const send = $("documentForm").querySelector("button");
  const controller = new AbortController();
  uploadRequest = controller;
  uploadKey ||= crypto.randomUUID();
  const data = new FormData();
  data.set("file", file);
  data.set("category", "document");
  send.disabled = field.disabled = true;
  status("processing");
  try {
    const response = await fetch(new URL("evidence", apiRoot), {
      method: "POST", body: data, signal: controller.signal,
      headers: {"Authorization": `Bearer ${token}`, "Idempotency-Key": uploadKey},
    });
    await responseData(response);
    if (controller.signal.aborted) return;
    field.value = "";
    uploadKey = undefined;
    status("uploaded");
  } catch (error) {
    if (!controller.signal.aborted) showError(error);
  } finally {
    if (uploadRequest === controller) send.disabled = field.disabled = false;
  }
};

window.addEventListener("offline", () => {
  if (!token) return;
  if (fallback) {
    recorded = [];
    stopCapture();
    stopPlayback();
    replyRequest?.abort();
  } else endVoice();
  status("offline", "error");
});
window.addEventListener("pagehide", () => {
  closeLive();
  stopCapture();
});
renderLanguage();

// Owner-testing convenience: a link may carry `#token=` (one-click sign-in) and/or `#key=`/`#email=` (prefill).
// The fragment never reaches the server; it is cleared from the address bar immediately.
{
  const linked = new URLSearchParams(location.hash.slice(1));
  if ([...linked.keys()].length) {
    history.replaceState(null, "", location.pathname + location.search);
    if (linked.get("key")) $("firebaseKey").value = linked.get("key");
    if (linked.get("email")) $("email").value = linked.get("email");
    if (linked.get("token")) signIn(linked.get("token")).catch(showError);
  }
}
