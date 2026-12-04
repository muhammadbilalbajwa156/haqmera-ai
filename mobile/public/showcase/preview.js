(() => {
  "use strict";

  const copy = {
    "HaqMera judges showcase for the GDG DevFest Pakistan 2026 Buildathon: the live app in a phone frame, feature highlights, project and technical details, and a private scoring sheet.": ["ڈیوفیسٹ پاکستان 2026 کے بلڈاتھون میں حق میرا کا تعارف، براہِ راست ایپ، منصوبے کی تفصیل اور نجی اسکور شیٹ۔", "ڈیوفیسٹ پاکستان 2026 دے بلڈاتھون وچ حق میرا دا تعارف، چلدی ایپ، منصوبے دی تفصیل تے نجی اسکور شیٹ۔"],
    "HaqMera — Judges Showcase": ["حق میرا — ججوں کے لیے تعارف", "حق میرا — ججاں لئی تعارف"],
    "HaqMera judges showcase": ["ججوں کے لیے حق میرا کا تعارف", "ججاں لئی حق میرا دا تعارف"],
    "Haq": ["حق ", "حق "],
    "Mera": ["میرا", "میرا"],
    "HaqMera": ["حق میرا", "حق میرا"],
    "Apke Haq, Hamara Saath": ["آپ کے حق، ہمارا ساتھ", "تہاڈے حق، ساڈا ساتھ"],
    "DevFest Pakistan 2026": ["ڈیوفیسٹ پاکستان 2026", "ڈیوفیسٹ پاکستان 2026"],
    "Buildathon Showcase": ["بلڈاتھون میں تعارف", "بلڈاتھون وچ تعارف"],
    "Judge Panel": ["جج پینل", "جج پینل"],
    "Judges Controls": ["ججوں کے لیے اختیارات", "ججاں لئی اختیار"],
    "App Preview": ["ایپ کا جائزہ", "ایپ دا جائزہ"],
    "Feature Highlights": ["اہم سہولتیں", "خاص سہولتاں"],
    "Project Details": ["منصوبے کی تفصیل", "منصوبے دی تفصیل"],
    "Technical Overview": ["تکنیکی جائزہ", "تکنیکی جائزہ"],
    "Score & Feedback": ["اسکور اور رائے", "اسکور تے رائے"],
    "Evaluate Innovation": ["جدت کا جائزہ لیں", "نواں کم پرکھو"],
    "Support Impact": ["اثر کی حوصلہ افزائی کریں", "اثر نوں ودھاؤ"],
    "Live HaqMera app": ["براہِ راست حق میرا ایپ", "چلدی حق میرا ایپ"],
    "HaqMera app, live and interactive": ["حق میرا ایپ، کھول کر استعمال کریں", "حق میرا ایپ، کھول کے ورتو"],
    "Loading the live app…": ["ایپ کھل رہی ہے…", "ایپ کھل رہی اے…"],
    "The preview is taking longer than expected.": ["ایپ کھلنے میں زیادہ وقت لگ رہا ہے۔", "ایپ کھلن وچ ودھ ویلا لگ ریا اے۔"],
    "Reload preview": ["ایپ دوبارہ کھولیں", "ایپ فیر کھولو"],
    "Live App Preview": ["براہِ راست ایپ کا جائزہ", "چلدی ایپ دا جائزہ"],
    "Explore the HaqMera app experience as a worker.": ["حق میرا کو ایک مزدور کی طرح استعمال کر کے دیکھیں۔", "حق میرا نوں اک مزدور وانگ ورت کے ویکھو۔"],
    "Voice-First Assistant": ["آواز پر مبنی معاون", "بول کے کم کرن والا مددگار"],
    "Worker Rights Information": ["مزدوروں کے حقوق کی معلومات", "مزدوراں دے حقاں دی جانکاری"],
    "Wage Records": ["اجرت کا ریکارڈ", "مزدوری دا ریکارڈ"],
    "Nearby Help & More": ["قریبی مدد اور مزید سہولتیں", "نیڑے مدد تے ہور سہولتاں"],
    "Open in Full Screen": ["پوری اسکرین پر کھولیں", "پوری سکرین اُتے کھولو"],
    "Demo login": ["نمونہ لاگ اِن", "نمونے دا لاگ اِن"],
    "App language": ["ایپ کی زبان", "ایپ دی بولی"],
    "Loading demo account…": ["نمونہ اکاؤنٹ کھل رہا ہے…", "نمونے دا کھاتا کھل ریا اے…"],
    "Demo account details will be provided": ["نمونہ اکاؤنٹ کی تفصیل دی جائے گی", "نمونے دے کھاتے دی تفصیل دِتی جاوے گی"],
    "Quick navigation": ["جلد کھولیں", "چھیتی کھولو"],
    "Sign in on the phone to continue.": ["جاری رکھنے کے لیے فون میں لاگ اِن کریں۔", "اگے ودھن لئی فون وچ لاگ اِن کرو۔"],
    "Home": ["ہوم", "گھر"],
    "Speak": ["بولیں", "بولو"],
    "Diary": ["ڈائری", "ڈائری"],
    "Rights": ["حقوق", "حق"],
    "Cases": ["کیس", "کیس"],
    "Maps": ["نقشہ", "نقشہ"],
    "Voice-first assistant": ["آواز پر مبنی معاون", "بول کے کم کرن والا مددگار"],
    "Speak Urdu, Punjabi or English with Gemini Live and a safety gate.": ["Gemini Live کے ساتھ اردو، پنجابی یا انگریزی میں بات کریں۔ حفاظتی جانچ ساتھ چلتی ہے۔", "Gemini Live نال اردو، پنجابی یا انگریزی وچ گل کرو۔ حفاظت دی جانچ نال ہوندی اے۔"],
    "HaqDiary wage ledger": ["حق ڈائری میں اجرت کا حساب", "حق ڈائری وچ مزدوری دا حساب"],
    "Log work and payments. The backend calculates dues and totals.": ["کام اور ادائیگیاں درج کریں۔ ایپ بقایا اور کل رقم کا حساب کرتی ہے۔", "کم تے ادائیگیاں لکھو۔ ایپ رہندی تے ساری رقم دا حساب کردی اے۔"],
    "Verified legal rights": ["تصدیق شدہ قانونی حقوق", "پرکھے ہوئے قانونی حق"],
    "Get plain-language answers with citations to the law.": ["قانونی حوالوں کے ساتھ آسان زبان میں جواب لیں۔", "قانونی حوالیاں نال سوکھی بولی وچ جواب لو۔"],
    "Evidence vault + AI extraction": ["ثبوتوں کی تجوری اور خودکار جانچ", "ثبوت دی تجوری تے آپے جانچ"],
    "Workers review and confirm details AI extracts from receipts.": ["مزدور رسیدوں سے اے آئی کی نکالی ہوئی معلومات دیکھتے اور تصدیق کرتے ہیں۔", "مزدور رسیداں وچوں اے آئی دی کڈھی جانکاری ویکھ کے پکی کردے نیں۔"],
    "Complaint drafting": ["شکایت کا مسودہ", "شکایت دا مسودہ"],
    "Workers submit drafts through verified official portals. HaqMera never auto-submits.": ["مزدور خود تصدیق شدہ سرکاری پورٹل پر شکایت جمع کرتے ہیں۔ حق میرا خود سے شکایت نہیں بھیجتا۔", "مزدور آپ پرکھے ہوئے سرکاری پورٹل اُتے شکایت جمع کردے نیں۔ حق میرا آپے شکایت نئیں گھلدا۔"],
    "Case tracking": ["کیس کی پیش رفت", "کیس دی پیش رفت"],
    "Track cases, evidence and next steps.": ["کیس، ثبوت اور اگلے قدم دیکھیں۔", "کیس، ثبوت تے اگلے قدم ویکھو۔"],
    "Nearby help": ["قریبی مدد", "نیڑے دی مدد"],
    "Find verified labour offices and help centres.": ["تصدیق شدہ محکمہ محنت کے دفتر اور مدد کے مراکز تلاش کریں۔", "پرکھے ہوئے محنت دے دفتر تے مدد دے مرکز لبھو۔"],
    "Push reminders": ["یاد دہانی کی اطلاعیں", "یاد دہانی دیاں اطلاعاں"],
    "Get reminders for records and follow-ups.": ["ریکارڈ اور اگلی کارروائی کی یاد دہانیاں پائیں۔", "ریکارڈ تے اگلے کم دیاں یاداں پاؤ۔"],
    "Problem": ["مسئلہ", "مسئلہ"],
    "Workers in Pakistan’s informal economy face wage theft, often with few records to prove what they are owed.": ["پاکستان کے غیر رسمی شعبے میں مزدوروں کی اجرت ماری جاتی ہے۔ بقایا ثابت کرنے کے لیے اکثر ان کے پاس بہت کم ریکارڈ ہوتا ہے۔", "پاکستان دے غیر رسمی کم وچ مزدوراں دی مزدوری ماری جاندی اے۔ رہندی رقم ثابت کرن لئی اکثر اوہناں کول تھوڑا ریکارڈ ہوندا اے۔"],
    "Solution": ["حل", "حل"],
    "Workers can speak to log wages, check their rights, store evidence, draft complaints and find help.": ["مزدور بول کر اجرت درج کر سکتے ہیں، اپنے حقوق جان سکتے ہیں، ثبوت رکھ سکتے ہیں، شکایت تیار کر سکتے ہیں اور مدد تلاش کر سکتے ہیں۔", "مزدور بول کے مزدوری لکھ سکدے نیں، اپنے حق جان سکدے نیں، ثبوت رکھ سکدے نیں، شکایت بنا سکدے نیں تے مدد لبھ سکدے نیں۔"],
    "Three AI agents": ["تین اے آئی معاون", "تن اے آئی مددگار"],
    "HaqMera Core Orchestrator": ["حق میرا کا مرکزی معاون", "حق میرا دا مکھی مددگار"],
    "Routes each request and enforces the safety gate.": ["ہر درخواست صحیح جگہ بھیجتا ہے اور حفاظتی جانچ کرتا ہے۔", "ہر درخواست ٹھیک تھاں گھلدا اے تے حفاظت دی جانچ کردا اے۔"],
    "Personal Assistant Agent": ["ذاتی معاون", "ذاتی مددگار"],
    "Wage diary, reminders and everyday help.": ["اجرت کی ڈائری، یاد دہانیاں اور روزمرہ مدد۔", "مزدوری دی ڈائری، یاد دہانیاں تے روز دی مدد۔"],
    "Rights & Resolution Agent": ["حقوق اور حل کا معاون", "حقاں تے حل دا مددگار"],
    "Verified rights, evidence, complaints and cases.": ["تصدیق شدہ حقوق، ثبوت، شکایات اور کیس۔", "پرکھے ہوئے حق، ثبوت، شکایتاں تے کیس۔"],
    "Languages": ["زبانیں", "بولیاں"],
    "Urdu, Punjabi and English, by voice and text.": ["اردو، پنجابی اور انگریزی میں بولیں یا لکھیں۔", "اردو، پنجابی تے انگریزی وچ بولو یا لکھو۔"],
    "Privacy": ["رازداری", "رازداری"],
    "Short-lived signed URLs grant access to the private evidence vault. Workers confirm extracted details and decide whether to submit complaints.": ["نجی ثبوتوں کی تجوری کے لیے محدود مدت کے محفوظ لنک استعمال ہوتے ہیں۔ مزدور نکالی گئی تفصیل کی تصدیق کرتے ہیں اور شکایت جمع کرنے کا فیصلہ خود کرتے ہیں۔", "نجی ثبوت دی تجوری لئی تھوڑے ویلے دے محفوظ لنک ورتے جاندے نیں۔ مزدور کڈھی جانکاری پکی کردے نیں تے شکایت جمع کرن دا فیصلہ آپ کردے نیں۔"],
    "Cloud Storage · private evidence vault, signed URLs": ["Cloud Storage · نجی ثبوتوں کی تجوری اور محفوظ لنک", "Cloud Storage · نجی ثبوت دی تجوری تے محفوظ لنک"],
    "Vertex AI Search · legal library": ["Vertex AI Search · قانونی کتب خانہ", "Vertex AI Search · قانون دا کتب خانہ"],
    "App": ["ایپ", "ایپ"],
    "Quality": ["معیار", "معیار"],
    "backend tests": ["بیک اینڈ ٹیسٹ", "بیک اینڈ ٹیسٹ"],
    "frontend browser tests": ["فرنٹ اینڈ کے براؤزر ٹیسٹ", "فرنٹ اینڈ دے براؤزر ٹیسٹ"],
    "live routing accuracy": ["درخواست صحیح معاون تک پہنچنے کی شرح", "درخواست ٹھیک مددگار تک پہنچن دی شرح"],
    "safety recall": ["حفاظتی مسائل کی شناخت کی شرح", "حفاظتی مسئلے پچھانن دی شرح"],
    "22-step live acceptance journey passed": ["براہِ راست جانچ کے 22 قدم پورے ہوئے", "چلدی ایپ دی جانچ دے 22 قدم پورے ہو گئے"],
    "Scores and comments stay in this browser’s localStorage.": ["اسکور اور رائے اسی براؤزر میں محفوظ رہتے ہیں۔", "اسکور تے رائے ایس براؤزر وچ ای رہندے نیں۔"],
    "Total": ["کل", "کُل"],
    "Comments": ["رائے", "رائے"],
    "Strengths, questions, suggestions…": ["خوبیاں، سوالات، تجاویز…", "چنگیاں گلاں، سوال، سجھاؤ…"],
    "Save in this browser": ["اسی براؤزر میں محفوظ کریں", "ایس براؤزر وچ سانبھو"],
    "Clear": ["صاف کریں", "صاف کرو"],
    "Empowering Workers. Building a Fairer Pakistan.": ["مزدوروں کو مضبوط بنائیں۔ زیادہ منصفانہ پاکستان بنائیں۔", "مزدوراں نوں مضبوط کرو۔ ودھ انصاف والا پاکستان بناؤ۔"],
    "Email": ["ای میل", "ای میل"],
    "Password": ["پاس ورڈ", "پاس ورڈ"],
    "Copy": ["کاپی کریں", "کاپی کرو"],
    "Copy email": ["ای میل کاپی کریں", "ای میل کاپی کرو"],
    "Copy password": ["پاس ورڈ کاپی کریں", "پاس ورڈ کاپی کرو"],
    "Email copied.": ["ای میل کاپی ہو گئی۔", "ای میل کاپی ہو گئی اے۔"],
    "Password copied.": ["پاس ورڈ کاپی ہو گیا۔", "پاس ورڈ کاپی ہو گیا اے۔"],
    "Select the email to copy it manually.": ["ای میل منتخب کر کے خود کاپی کریں۔", "ای میل چن کے آپ کاپی کرو۔"],
    "Select the password to copy it manually.": ["پاس ورڈ منتخب کر کے خود کاپی کریں۔", "پاس ورڈ چن کے آپ کاپی کرو۔"],
    "Innovation": ["جدت", "نواں کم"],
    "Impact": ["اثر", "اثر"],
    "Technical execution": ["تکنیکی نفاذ", "تکنیکی کم"],
    "Design/UX": ["ڈیزائن اور استعمال", "ڈیزائن تے ورتوں"],
    "Completeness": ["تکمیل", "کم دی تکمیل"],
    "Saved in this browser.": ["اسی براؤزر میں محفوظ ہو گیا۔", "ایس براؤزر وچ سانبھیا گیا اے۔"],
    "This browser couldn’t save your feedback.": ["یہ براؤزر آپ کی رائے محفوظ نہیں کر سکا۔", "ایہ براؤزر تہاڈی رائے نئیں سانبھ سکیا۔"],
    "Feedback cleared.": ["رائے صاف کر دی گئی۔", "رائے صاف ہو گئی اے۔"],
    "This browser couldn’t clear your saved feedback.": ["یہ براؤزر آپ کی محفوظ رائے صاف نہیں کر سکا۔", "ایہ براؤزر تہاڈی سانبھی رائے نئیں مٹا سکیا۔"],
  };
  const localeTags = { en: "en-PK", ur: "ur-PK", pa: "pa-Arab-PK" };
  const urlLanguage = new URL(location.href).searchParams.get("lang");
  let explicitLanguage = Object.hasOwn(localeTags, urlLanguage) ? urlLanguage : undefined;
  let locale = explicitLanguage ?? "ur";
  try {
    const saved = localStorage.getItem("haqmera.language.v1");
    if (!explicitLanguage && Object.hasOwn(localeTags, saved)) locale = saved;
  } catch {}
  const translate = (key) => locale === "en" || !Object.hasOwn(copy, key)
    ? key
    : copy[key][locale === "ur" ? 0 : 1];
  const setCopy = (element, key) => {
    element.dataset.copy = key;
    element.textContent = translate(key);
  };
  const textNodes = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    if (node.parentElement.closest("script, style, [data-lang]")) continue;
    const key = node.nodeValue.trim();
    if (Object.hasOwn(copy, key)) textNodes.push({ node, key, original: node.nodeValue });
  }
  const attrs = [...document.querySelectorAll("[aria-label], [title], [placeholder], meta[name=description]")]
    .flatMap((element) => ["aria-label", "title", "placeholder", "content"].flatMap((name) => {
      const key = element.getAttribute(name);
      return Object.hasOwn(copy, key) ? [{ element, name, key }] : [];
    }));

  const $ = (id) => document.getElementById(id);
  const frame = $("app-frame");
  const phone = frame.closest(".phone");
  const phoneWrap = phone.closest(".phone-wrap");
  new ResizeObserver(([entry]) => {
    phone.style.setProperty("--phone-scale", entry.contentRect.width / phone.offsetWidth);
  }).observe(phoneWrap);

  const origin = window.origin;
  const target = origin === "null" ? "*" : origin;
  const channel = Array.from(crypto.getRandomValues(new Uint32Array(4)), (value) =>
    value.toString(16).padStart(8, "0"),
  ).join("");
  const jumps = [...document.querySelectorAll("[data-screen]")];
  const languages = [...document.querySelectorAll("[data-lang]")];
  const tabs = [...document.querySelectorAll('[role="tab"]')];
  const loading = $("loading");
  const retry = $("retry-phone");
  const navigationStatus = $("navigation-status");
  const payload = $("haqmera-app-payload");
  const fullscreen = document.querySelector(".fullscreen");
  let initialFrame = true;
  let connected = false;
  let retryTimer;
  let deadline;
  const pending = new Map();

  function post(command, values = {}) {
    frame.contentWindow?.postMessage(
      { type: "haqmera:command", version: 1, channel, command, ...values },
      target,
    );
  }

  function send(command, values) {
    if (connected) post(command, values);
    else pending.set(command, values);
  }

  function stopHandshake() {
    clearInterval(retryTimer);
    clearTimeout(deadline);
  }

  function handshake() {
    stopHandshake();
    post("hello");
    if (connected) return;
    retryTimer = setInterval(() => post("hello"), 800);
    deadline = setTimeout(() => {
      stopHandshake();
      setCopy($("loading-message"), "The preview is taking longer than expected.");
      retry.hidden = false;
    }, 20000);
  }

  function loadFrame() {
    // Judges always start the phone preview from the welcome screen, not a session left in this browser.
    try { localStorage.removeItem("haqmera.auth.v1"); } catch { /* storage blocked */ }
    if (payload) frame.srcdoc = JSON.parse(payload.textContent);
    else frame.src = explicitLanguage ? `/?lang=${explicitLanguage}` : "/";
  }

  addEventListener("message", (event) => {
    if (event.source !== frame.contentWindow || event.origin !== origin) return;
    const data = event.data;
    if (!data || data.version !== 1) return;
    if (data.type === "haqmera:ready") {
      post("hello");
      return;
    }
    if (
      data.type !== "haqmera:state" ||
      data.channel !== channel ||
      typeof data.screen !== "string" ||
      !languages.some((button) => button.dataset.lang === data.locale)
    ) return;

    connected = true;
    stopHandshake();
    loading.hidden = true;
    document.body.dataset.ready = "true";
    document.body.dataset.screen = data.screen;
    if (initialFrame && payload && explicitLanguage && data.locale !== explicitLanguage) {
      initialFrame = false;
      post("language", { locale: explicitLanguage });
      return;
    }
    initialFrame = false;
    applyLanguage(data.locale);
    if (explicitLanguage && data.locale !== explicitLanguage) {
      explicitLanguage = data.locale;
      const url = new URL(location.href);
      url.searchParams.set("lang", data.locale);
      history.replaceState(history.state, "", url);
    }
    for (const button of jumps) {
      if (button.dataset.screen === data.screen) button.setAttribute("aria-current", "true");
      else button.removeAttribute("aria-current");
    }
    for (const button of languages) {
      button.setAttribute("aria-pressed", String(button.dataset.lang === data.locale));
    }
    setCopy(navigationStatus, data.screen === "login" ? "Sign in on the phone to continue." : "");

    for (const [command, values] of pending) post(command, values);
    pending.clear();
  });

  frame.addEventListener("load", handshake);
  retry.addEventListener("click", () => {
    connected = false;
    document.body.dataset.ready = "false";
    setCopy($("loading-message"), "Loading the live app…");
    retry.hidden = true;
    loadFrame();
    handshake();
  });
  for (const button of jumps) {
    button.addEventListener("click", () =>
      send("navigate", { screen: button.dataset.screen }),
    );
  }
  for (const button of languages) {
    button.addEventListener("click", () =>
      send("language", { locale: button.dataset.lang }),
    );
  }
  if (payload || explicitLanguage) loadFrame();
  if (payload) {
    fullscreen.addEventListener("click", () => {
      fullscreen.href = URL.createObjectURL(new Blob([JSON.parse(payload.textContent)], {
        type: "text/html",
      }));
    }, { once: true });
  }
  handshake();

  function selectTab(active) {
    for (const tab of tabs) {
      const selected = tab === active;
      tab.setAttribute("aria-selected", String(selected));
      tab.tabIndex = selected ? 0 : -1;
      $(tab.getAttribute("aria-controls")).hidden = !selected;
    }
  }

  const tablist = document.querySelector('[role="tablist"]');
  const stacked = matchMedia("(max-width: 899px)");
  function syncTabOrientation() {
    tablist.setAttribute("aria-orientation", stacked.matches ? "horizontal" : "vertical");
  }
  stacked.addEventListener("change", syncTabOrientation);
  syncTabOrientation();
  for (const [index, tab] of tabs.entries()) {
    tab.addEventListener("click", () => selectTab(tab));
    tab.addEventListener("keydown", (event) => {
      const nextKey = stacked.matches ? (locale === "en" ? "ArrowRight" : "ArrowLeft") : "ArrowDown";
      const previousKey = stacked.matches ? (locale === "en" ? "ArrowLeft" : "ArrowRight") : "ArrowUp";
      const offsets = { [nextKey]: index + 1, [previousKey]: index - 1, Home: 0, End: tabs.length - 1 };
      if (!Object.hasOwn(offsets, event.key)) return;
      event.preventDefault();
      const next = tabs[(offsets[event.key] + tabs.length) % tabs.length];
      selectTab(next);
      next.focus();
    });
  }

  async function copyCredential(value, status, label) {
    try {
      if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(value.textContent);
      else {
        const selection = window.getSelection();
        const range = document.createRange();
        range.selectNodeContents(value);
        selection.removeAllRanges();
        selection.addRange(range);
        if (!document.execCommand("copy")) throw new Error("Copy unavailable");
        selection.removeAllRanges();
      }
      setCopy(status, `${label} copied.`);
    } catch {
      setCopy(status, `Select the ${label.toLowerCase()} to copy it manually.`);
    }
  }

  async function showDemo() {
    const body = $("demo-body");
    const embeddedDemo = $("haqmera-demo-payload");
    try {
      let demo;
      if (embeddedDemo) demo = JSON.parse(embeddedDemo.textContent);
      else {
        const response = await fetch("showcase/demo.json");
        if (!response.ok) throw new Error("Demo details unavailable");
        demo = await response.json();
      }
      if (
        typeof demo.email === "string" && demo.email.trim() &&
        typeof demo.password === "string" && demo.password.trim() &&
        demo.password !== "to-be-set"
      ) {
        const status = document.createElement("p");
        status.className = "hint";
        status.setAttribute("role", "status");
        const rows = Object.entries({ Email: demo.email, Password: demo.password }).map(([label, credential]) => {
          const row = document.createElement("div");
          row.className = "cred";
          const name = document.createElement("span");
          setCopy(name, label);
          const value = document.createElement("code");
          value.textContent = credential;
          value.dir = "ltr";
          const button = document.createElement("button");
          button.type = "button";
          setCopy(button, "Copy");
          button.dataset.copyAria = `Copy ${label.toLowerCase()}`;
          button.setAttribute("aria-label", translate(button.dataset.copyAria));
          button.addEventListener("click", () => void copyCredential(value, status, label));
          row.append(name, value, button);
          return row;
        });
        body.replaceChildren(...rows, status);
        return;
      }
    } catch {
      // The placeholder also covers unavailable or malformed demo details.
    }
    setCopy(body.querySelector(".pending"), "Demo account details will be provided");
  }

  void showDemo();

  const scoreKey = "haqmera.judges.score.v1";
  const form = $("score-form");
  const comments = $("comments");
  const scoreStatus = $("score-status");
  const criteria = ["Innovation", "Impact", "Technical execution", "Design/UX", "Completeness"];
  const sliders = criteria.map((criterion, index) => {
    const row = document.createElement("div");
    row.className = "slider";
    const label = document.createElement("label");
    const input = document.createElement("input");
    input.id = `score-${index}`;
    label.htmlFor = input.id;
    setCopy(label, criterion);
    input.type = "range";
    input.min = "0";
    input.max = "10";
    input.defaultValue = "0";
    const output = document.createElement("output");
    output.setAttribute("for", input.id);
    row.append(label, output, input);
    $("sliders").append(row);
    return { input, output };
  });

  function renderScore() {
    const format = new Intl.NumberFormat(localeTags[locale]);
    let total = 0;
    for (const { input, output } of sliders) {
      output.value = `${format.format(input.valueAsNumber)} / ${format.format(10)}`;
      total += input.valueAsNumber;
    }
    $("total").textContent = format.format(total);
    $("score-max").textContent = format.format(50);
  }

  function applyLanguage(next) {
    locale = next;
    document.documentElement.lang = localeTags[locale];
    document.documentElement.dir = locale === "en" ? "ltr" : "rtl";
    document.body.dataset.language = locale;
    document.title = translate("HaqMera — Judges Showcase");
    if (!payload) fullscreen.href = `/?lang=${locale}`;
    for (const { node, key, original } of textNodes) node.nodeValue = original.replace(key, translate(key));
    for (const { element, name, key } of attrs) element.setAttribute(name, translate(key));
    for (const element of document.querySelectorAll("[data-copy]")) {
      element.textContent = translate(element.dataset.copy);
    }
    for (const element of document.querySelectorAll("[data-copy-aria]")) {
      element.setAttribute("aria-label", translate(element.dataset.copyAria));
    }
    renderScore();
  }

  try {
    const saved = JSON.parse(localStorage.getItem(scoreKey));
    if (Array.isArray(saved?.scores)) {
      sliders.forEach(({ input }, index) => {
        const value = saved.scores[index];
        if (Number.isInteger(value) && value >= 0 && value <= 10) input.value = value;
      });
    }
    if (typeof saved?.comments === "string") comments.value = saved.comments;
  } catch {
    // A missing, malformed or inaccessible entry leaves the form at its defaults.
  }
  applyLanguage(locale);

  form.addEventListener("input", () => {
    renderScore();
    setCopy(scoreStatus, "");
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    try {
      localStorage.setItem(scoreKey, JSON.stringify({
        scores: sliders.map(({ input }) => input.valueAsNumber),
        comments: comments.value,
      }));
      setCopy(scoreStatus, "Saved in this browser.");
    } catch {
      setCopy(scoreStatus, "This browser couldn’t save your feedback.");
    }
  });
  $("score-reset").addEventListener("click", () => {
    try {
      localStorage.removeItem(scoreKey);
      form.reset();
      renderScore();
      setCopy(scoreStatus, "Feedback cleared.");
    } catch {
      setCopy(scoreStatus, "This browser couldn’t clear your saved feedback.");
    }
  });
})();
