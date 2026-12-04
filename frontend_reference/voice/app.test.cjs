const assert = require("node:assert/strict");
const fs = require("node:fs");
const test = require("node:test");
const vm = require("node:vm");

const app = fs.readFileSync(`${__dirname}/app.js`, "utf8");

function harness(fetch) {
  const elements = new Map();
  function element(id) {
    return {
      value: id === "language" ? "en" : "", dataset: {}, children: [],
      append(...children) { this.children.push(...children); },
      scrollIntoView() {},
    };
  }
  const context = vm.createContext({
    document: {
      documentElement: {}, querySelectorAll: () => [], createElement: element,
      getElementById(id) {
        if (!elements.has(id)) elements.set(id, element(id));
        return elements.get(id);
      },
    },
    location: {href: "https://example.invalid/api/v1/voice/reference/", hash: ""},
    window: {addEventListener() {}},
    AbortController, Blob, FormData, URL, URLSearchParams, atob, fetch,
    Audio: class { async play() {} pause() {} },
  });
  vm.runInContext(app, context);
  return {elements, evaluate: code => vm.runInContext(code, context)};
}

test("Live nearby event renders the official office and HTTPS directions", () => {
  const {elements, evaluate} = harness();
  evaluate(`onLive(JSON.stringify({type: "find_help_nearby", message: "Office found.", offices: [{
    name: "Fixture Office", address: "Fixture district", directions_url: "https://maps.google.com/?q=office",
    directions_label: "Directions", source_url: "javascript:alert(1)"
  }]}))`);
  const [message, office] = elements.get("lines").children;
  assert.match(message.textContent, /Office found/);
  assert.match(office.textContent, /Fixture Office/);
  assert.deepEqual(office.children.filter(item => typeof item === "object").map(item => item.href), [
    "https://maps.google.com/?q=office",
  ]);
});

test("retryable fallback result keeps the same recording and utterance", async () => {
  const attempts = [];
  const {evaluate} = harness(async (_url, request) => {
    attempts.push(request.body.get("utterance_id"));
    return {ok: true, json: async () => ({ok: true, data: {
      status: "text_only", text: "Try again", retryable: attempts.length === 1,
    }})};
  });
  evaluate(`setPendingRecording({audio: new Blob(["fixture"]), session: "session", utterance: "same", language: "en"})`);
  await evaluate("fallbackTurn(action)");
  assert.equal(evaluate("pendingRecording.utterance"), "same");
  await evaluate("fallbackTurn(action)");
  assert.equal(evaluate("pendingRecording"), undefined);
  assert.deepEqual(attempts, ["same", "same"]);
});

test("hear more requests the next chunk using the assistant's Punjabi voice", async () => {
  const requests = [];
  const {elements, evaluate} = harness(async (url, request) => {
    if (url.pathname.endsWith("/message")) {
      return {ok: true, json: async () => ({ok: true, data: {
        text: "Fixture reply", speakable: {first: "First", more: ["Second"]},
        response_id: "response", assistant: {language: "pa"},
      }})};
    }
    requests.push(JSON.parse(request.body));
    return {ok: true, json: async () => ({ok: true, data: {audio: {audio_base64: "AA=="}}})};
  });
  evaluate(`context = {state: "running", currentTime: 0};
    setPendingRecording({audio: new Blob(["fixture"]), session: "session", utterance: "turn", language: "ur"});`);
  await evaluate("fallbackTurn(action)");
  assert.equal(elements.get("hearMore").hidden, false);
  await evaluate("playReply(lastReply.chunk + 1)");
  assert.equal(elements.get("hearMore").hidden, true);
  assert.deepEqual(requests.map(request => [request.chunk_index, request.allow_experimental]), [[0, true], [1, true]]);
});
