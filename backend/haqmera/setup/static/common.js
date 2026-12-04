export const byId = (id) => document.getElementById(id);

export const catalog = {
  gcp_project: ["Google Cloud project", "GCP", "The project associated with your cloud services.", "https://console.cloud.google.com/projectselector2/home/dashboard"],
  firestore: ["Firestore", "DB", "Persistent storage for application and setup records.", "https://console.cloud.google.com/apis/library/firestore.googleapis.com"],
  firebase_auth: ["Firebase Authentication", "ID", "Verifies worker sessions and token revocation.", "https://console.firebase.google.com/"],
  gemini: ["Gemini", "AI", "Powers the assistant’s model-based features.", "https://console.cloud.google.com/apis/library/aiplatform.googleapis.com"],
  speech_to_text: ["Speech-to-Text", "STT", "Transcribes recorded audio into text.", "https://console.cloud.google.com/apis/library/speech.googleapis.com"],
  text_to_speech: ["Text-to-Speech", "TTS", "Generates spoken replies.", "https://console.cloud.google.com/apis/library/texttospeech.googleapis.com"],
  cloud_storage: ["Cloud Storage", "GCS", "The private bucket for evidence and generated files.", "https://console.cloud.google.com/storage/browser"],
  maps: ["Google Maps", "MAP", "Adds optional places and route estimates.", "https://console.cloud.google.com/apis/library/routes.googleapis.com"],
  legal_library: ["Legal library", "LAW", "Searches the approved legal source collection.", "https://console.cloud.google.com/apis/library/discoveryengine.googleapis.com"],
  fcm: ["Firebase Cloud Messaging", "FCM", "Sends push notifications when enabled.", "https://console.cloud.google.com/apis/library/fcm.googleapis.com"],
};

const statuses = {
  pending: "Unchecked", ok: "Connected", missing: "Needs setup", error: "Connection failed",
  disabled: "Disabled", action: "Review", manual: "Manual",
};

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

export async function api(path, { method = "GET", header, credential, body } = {}) {
  const headers = { Accept: "application/json" };
  if (header && credential) headers[header] = credential;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method, headers, body: body === undefined ? undefined : JSON.stringify(body),
      credentials: "omit", cache: "no-store", redirect: "error",
    });
  } catch {
    throw new ApiError(0, "Could not reach the server. Try again.");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok || !data?.ok) {
    const fallback = response.status === 429 ? "Too many attempts. Try again in a minute." : "The request failed.";
    throw new ApiError(response.status, data?.error?.message ?? fallback);
  }
  return data.data;
}

export function element(tag, name, text) {
  const item = document.createElement(tag);
  if (name) item.className = name;
  if (text) item.textContent = text;
  return item;
}

export function notice(target, message, error = false) {
  target.textContent = message;
  target.classList.toggle("error", error);
  target.hidden = !message;
}

export function badge(status) {
  return element("span", `badge ${status}`, statuses[status]);
}

export function consoleLink(url, text = "Open console ↗") {
  const link = element("a", "", text);
  try {
    const address = new URL(url);
    if (address.protocol === "https:" &&
        ["console.cloud.google.com", "console.firebase.google.com"].includes(address.hostname)) {
      link.href = address.href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
    }
  } catch {
    // The service remains visible if its console link is unavailable.
  }
  return link;
}

export function renderServices(target, results, { onCheck, busy, enabled, label = "Check connection" }) {
  const focused = target.contains(document.activeElement) ? document.activeElement.dataset.service : undefined;
  const cards = Object.entries(catalog).map(([id, [title, icon, explanation, url]]) => {
    const row = results.get(id);
    const card = element("article", "panel service-card");
    const top = element("div", "card-top");
    const iconElement = element("span", "service-key", icon);
    iconElement.setAttribute("aria-hidden", "true");
    top.append(iconElement, badge(row?.status ?? "pending"));
    const heading = element("h3", "", title);
    card.append(top, heading, element("p", "", explanation));
    if (row?.required) heading.append(element("span", "required", "Required"));
    if (row?.message) card.append(element("p", "result", row.message));
    const actions = element("div", "card-actions");
    const button = element("button", "secondary", label);
    button.type = "button";
    button.dataset.service = id;
    button.setAttribute("aria-label", `${label}: ${title}`);
    button.setAttribute("aria-disabled", String(busy || !enabled));
    button.addEventListener("click", () => {
      if (!busy && enabled) onCheck(id);
    });
    actions.append(consoleLink(row?.fix_url ?? url), button);
    card.append(actions);
    return card;
  });
  target.replaceChildren(...cards);
  if (focused) target.querySelector(`[data-service="${focused}"]`)?.focus();
}
