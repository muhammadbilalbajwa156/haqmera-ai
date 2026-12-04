import { api, badge, byId, catalog, consoleLink, element, notice, renderServices } from "./common.js";

const featureNames = {
  live_voice: ["Live voice", "Real-time conversations over Gemini Live."],
  legal_library: ["Legal library", "Search the approved legal source collection."],
  push: ["Push notifications", "Send reminders using Firebase Cloud Messaging."],
  maps_routes: ["Maps route estimates", "Show driving distances to verified offices."],
  voice_reference_client: ["Voice reference client", "Serve the browser client used to test Live voice."],
};
const checklistNames = {
  environment: "Environment", firebase_auth: "Firebase authentication", revocation_checks: "Token revocation",
  cors_origins: "CORS origins", dev_endpoints: "Developer endpoints", budget_alerts: "Budget alerts",
  legal_sources: "Legal sources", required_checks: "Required connections",
};
const health = new Map();
const note = byId("admin-note");
const loginForm = byId("login-form");
let token = "";
let expiration;
let checking = false;

function endSession(message = "") {
  token = "";
  clearTimeout(expiration);
  health.clear();
  byId("dashboard").hidden = true;
  byId("signout").hidden = true;
  byId("sign-in").hidden = false;
  loginForm.reset();
  notice(note, message);
  byId("login-password").focus();
}

function admin(path, options = {}) {
  return api(`/admin/${path}`, { header: "X-HaqMera-Admin", credential: token, ...options });
}

function report(error, target = note, { keepSession = false } = {}) {
  if (error.status === 401 && token && !keepSession) {
    endSession("Your admin session ended. Sign in again.");
    return;
  }
  notice(target, error.message, true);
}

async function refreshUsage() {
  const button = byId("refresh-usage");
  button.disabled = true;
  try {
    const data = await admin("usage");
    const number = new Intl.NumberFormat("en-US");
    byId("usage-requests").textContent = number.format(data.request_count);
    byId("usage-calls").textContent = number.format(data.model_calls);
    byId("usage-cost").textContent = data.estimated_cost_usd === null ? "Unavailable" : `$${data.estimated_cost_usd.toFixed(4)}`;
    byId("usage-errors").textContent = number.format(Object.values(data.errors).reduce((sum, count) => sum + count, 0));
  } catch (error) {
    report(error);
  } finally {
    button.disabled = false;
  }
}

function drawHealth() {
  byId("refresh-health").disabled = checking;
  renderServices(byId("admin-services"), health, {
    onCheck: refreshHealth, busy: checking, enabled: Boolean(token), label: "Re-check",
  });
}

async function refreshHealth(service) {
  if (checking) return;
  checking = true;
  const target = byId("health-note");
  notice(target, service ? `Checking ${catalog[service][0]}…` : "Checking service connections…");
  drawHealth();
  try {
    const rows = await admin(`health${service ? `?service=${service}` : ""}`);
    for (const row of rows) health.set(row.id, row);
    notice(target, service ? `${catalog[service][0]} checked.` : "");
  } catch (error) {
    report(error, target);
  } finally {
    checking = false;
    drawHealth();
  }
}

async function refreshFeatures() {
  const target = byId("features-note");
  try {
    const values = await admin("features");
    const items = Object.entries(featureNames).map(([key, [name, description]]) => {
      const row = element("div", "toggle");
      const label = element("label", "", name);
      const input = element("input");
      const detail = element("p", "", description);
      input.type = "checkbox";
      input.id = `flag-${key}`;
      input.setAttribute("role", "switch");
      detail.id = `detail-${key}`;
      input.setAttribute("aria-describedby", detail.id);
      input.checked = values[key];
      label.htmlFor = input.id;
      input.addEventListener("change", async () => {
        const checked = input.checked;
        input.disabled = true;
        try {
          const updated = await admin("features", { method: "PATCH", body: { [key]: checked } });
          input.checked = updated[key];
          notice(target, `${name} ${input.checked ? "enabled" : "disabled"}.`);
          if (token) {
            await refreshHealth();
            if (token) await refreshChecklist();
          }
        } catch (error) {
          input.checked = !checked;
          report(error, target);
        } finally {
          input.disabled = false;
        }
      });
      row.append(label, detail, input);
      return row;
    });
    byId("features").replaceChildren(...items);
  } catch (error) {
    report(error, target);
  }
}

async function refreshChecklist() {
  const button = byId("refresh-checklist");
  button.disabled = true;
  try {
    const rows = await admin("production-checklist");
    const items = rows.map((row) => {
      const item = element("li");
      const message = element("p", "", row.message);
      if (row.fix_url) message.append(consoleLink(row.fix_url, "Open billing ↗"));
      item.append(element("strong", "", checklistNames[row.id]), message, badge(row.status));
      return item;
    });
    byId("checklist").replaceChildren(...items);
  } catch (error) {
    report(error);
  } finally {
    button.disabled = false;
  }
}

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = loginForm.querySelector("button");
  button.disabled = true;
  notice(note, "");
  try {
    const session = await admin("login", { method: "POST", body: { password: byId("login-password").value } });
    token = session.token;
    expiration = setTimeout(() => endSession("Your admin session expired. Sign in again."), session.expires_in * 1000);
    loginForm.reset();
    byId("sign-in").hidden = true;
    byId("signout").hidden = false;
    byId("dashboard").hidden = false;
    byId("usage-title").focus();
    await Promise.all([refreshUsage(), refreshFeatures(), refreshHealth()]);
    if (token) await refreshChecklist();
  } catch (error) {
    report(error);
  } finally {
    button.disabled = false;
  }
});

byId("signout").addEventListener("click", () => endSession("Signed out."));
byId("refresh-usage").addEventListener("click", refreshUsage);
byId("refresh-health").addEventListener("click", async () => {
  await refreshHealth();
  if (token) await refreshChecklist();
});
byId("refresh-checklist").addEventListener("click", refreshChecklist);

byId("change-password").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector("button");
  button.disabled = true;
  try {
    await admin("password", {
      method: "POST", body: { current_password: byId("old-password").value, new_password: byId("new-password").value },
    });
    notice(byId("change-note"), "");
    endSession("Password changed. Sign in with your new password.");
  } catch (error) {
    report(error, byId("change-note"), { keepSession: true });
  } finally {
    button.disabled = false;
    form.reset();
  }
});

try {
  if (!(await api("/setup/status")).configured) notice(note, "Finish the setup wizard to create the admin password.");
} catch (error) {
  report(error);
}
