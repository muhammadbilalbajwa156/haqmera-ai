import { api, byId, catalog, notice, renderServices } from "./common.js";

const results = new Map();
const checks = byId("setup-services");
const form = byId("code-form");
const codeInput = byId("setup-code");
const passwordForm = byId("password-form");
const statusNote = byId("setup-note");
const passwordNote = byId("password-note");
let code = "";
let authorized = false;
let busy = false;

const setup = (path, body) => api(`/setup/${path}`, {
  method: "POST", header: "X-HaqMera-Setup-Code", credential: code, body,
});

function showReady() {
  code = "";
  codeInput.value = "";
  passwordForm.reset();
  byId("wizard").hidden = true;
  byId("ready").hidden = false;
  byId("ready-title").focus();
}

function display() {
  const required = [...results.values()].filter((row) => row.required);
  const count = required.filter((row) => row.status === "ok").length;
  const ready = authorized && results.size === Object.keys(catalog).length && count === required.length;
  const steps = ["step-code", "step-services", "step-password"];
  const current = ready ? 2 : authorized ? 1 : 0;
  steps.forEach((id, index) => {
    const step = byId(id);
    step.removeAttribute("aria-current");
    if (index === current) step.setAttribute("aria-current", "step");
    step.classList.toggle("done", index < current);
    step.firstElementChild.textContent = index < current ? "✓" : String(index + 1);
  });
  byId("authorize").hidden = authorized;
  byId("check-progress").hidden = !authorized;
  byId("create-password").hidden = !authorized;
  byId("run-all").disabled = !authorized || busy;
  byId("complete").disabled = !ready || busy;
  form.querySelector("button").disabled = busy;
  byId("required-progress-label").textContent = required.length
    ? `${count} of ${required.length} required connections verified`
    : "No required cloud connections for these settings";
  byId("required-progress").max = required.length || 1;
  byId("required-progress").value = required.length ? count : Number(authorized);
  renderServices(checks, results, { onCheck: checkServices, busy, enabled: authorized });
}

async function checkServices(service) {
  if (busy) return;
  busy = true;
  notice(statusNote, service ? `Checking ${catalog[service][0]}…` : "Checking service connections…");
  display();
  try {
    const rows = await setup(`checks${service ? `?service=${service}` : ""}`);
    for (const row of rows) results.set(row.id, row);
    const newlyAuthorized = !authorized;
    authorized = true;
    codeInput.value = "";
    notice(statusNote, service ? `${catalog[service][0]} checked.` : "Connection checks finished.");
    if (newlyAuthorized) byId("services-title").focus();
  } catch (error) {
    if (error.status === 410) showReady();
    if (error.status === 403) {
      authorized = false;
      code = "";
      results.clear();
    }
    notice(statusNote, error.message, true);
  } finally {
    busy = false;
    display();
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  code = codeInput.value.trim().toUpperCase();
  await checkServices();
});
byId("run-all").addEventListener("click", () => checkServices());

passwordForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy) return;
  const password = byId("first-password").value;
  if (password !== byId("confirm-password").value) {
    notice(passwordNote, "The two passwords do not match.", true);
    byId("confirm-password").focus();
    return;
  }
  busy = true;
  display();
  notice(passwordNote, "Re-checking required services and saving your password…");
  try {
    await setup("complete", { admin_password: password });
    showReady();
  } catch (error) {
    if (error.status === 410) {
      showReady();
      return;
    }
    if (error.status === 403) {
      authorized = false;
      code = "";
      results.clear();
      notice(statusNote, error.message, true);
    }
    notice(passwordNote, error.message, true);
  } finally {
    busy = false;
    display();
  }
});

display();
try {
  if ((await api("/setup/status")).configured) showReady();
} catch (error) {
  notice(statusNote, error.message, true);
}
