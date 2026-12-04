# HaqMera · Buildathon submission

GDG DevFest Pakistan 2026 Buildathon · Agents of Change

Deadline Friday, 4 December 2026 at 11:59 PM PKT

## Form answers

### Project name

HaqMera

### One-line description

HaqMera helps Pakistani daily-wage and informal workers record their pay by voice or text, check shortfalls, and prepare a complaint they control.

### 50-word description

HaqMera helps Pakistani daily-wage and informal workers keep records of work and pay in Urdu, Punjabi or English. Workers can speak or type, confirm entries, and compare pay against their agreement. HaqMera explains rights with verified official sources, helps review evidence, and prepares a complaint the worker can submit themselves.

### 200-word description

HaqMera is a voice-first worker rights assistant for Pakistan. Daily-wage and informal workers can face missing or short pay without a written record of what they worked, what was agreed, or what they received. HaqMera lets workers speak, type, or use buttons in Urdu, Punjabi, or English. Urdu and Shahmukhi Punjabi have right-to-left layouts, and the assistant accepts Roman Urdu and Roman Punjabi input.

A worker can tell HaqMera what they received and review the proposed amount and date before confirming. HaqDiary compares recorded payments with agreed pay and produces reports. When workers ask about their rights, HaqMera can explain verified provisions and point to verified help offices. Workers can upload a receipt and review suggested fields before using it as evidence. They can investigate a shortfall, review a complaint draft, and download it as a PDF. Where a verified portal is available, workers can open it and file the complaint themselves. HaqMera records external submission when the worker reports it.

Three agents coordinate language, personal records, and rights guidance. Gemini interprets requests and can extract information from documents. Backend code calculates pay, checks consent, and applies approved changes. Punjabi speech is experimental, and verified legal coverage focuses on Punjab.

### How agents are used

`HaqMeraCore` selects the language and routes requests. Buttons and clear emergency signals can use rules, and other requests can use structured Gemini classification. `PersonalAssistantAgent` supports wages, diary records and onboarding. A worker can speak a payment and get a localized proposal to confirm. `RightsResolutionAgent` uses verified sources and consented context to explain rights and guide evidence review, complaint preparation and case tracking. Core invokes the specialists through Google ADK and validates their results. Gemini also supports multimodal receipt extraction, and Gemini Live can call scoped backend tools during a voice session. The ledger and approved writes run in code. The worker decides whether to file through an official portal. [Agent registry](AGENT_REGISTRY.md) · [Live voice](VOICE_LIVE.md) · [Complaint workflow](COMPLAINTS.md)

### Links and uploads

| Form field | Value |
| --- | --- |
| GitHub repository | `<GITHUB_URL>` |
| Deployed app | https://haqmera-preview.vercel.app |
| Demo video | [YouTube](https://youtu.be/Gn5sJ2dPTMw) · [Google Drive](https://drive.google.com/file/d/14-y93kBscrZI0onVSU0f153kh1nSw7vM/view) |
| Judges' showcase, where the form accepts a supporting link | https://haqmera-preview.vercel.app/judges |
| Google Cloud credits proof | Owner uploads the Google Cloud credits screenshot to the form. Crop or redact private identifiers, email addresses and unrelated billing details. |

### How Google Cloud credits are used

HaqMera's deployment uses Cloud Run for the API and web hosting, Cloud Build for container builds, Artifact Registry for images, and Cloud Logging for build logs. Firestore stores worker records and rate-limit counters, Firebase Authentication verifies sign-in, and private Cloud Storage holds evidence and reports. Secret Manager supplies the evidence link signing key. The AI configuration supports Gemini on Vertex AI for routing, sourced answers and receipt extraction, with Gemini Live and Cloud Speech-to-Text and Text-to-Speech for voice. Optional integrations cover Cloud Scheduler for reminders and periodic monitoring, Firebase Cloud Messaging for push, Google Maps Platform for help nearby, and Vertex AI Search for the legal library. The attached Google Cloud screenshot provides the credit evidence for this submission.

Before pasting, confirm which services were covered by credits and attach the screenshot. Deploy configuration establishes the service roles. [Deploy configuration](../scripts/deploy.sh) · [Build configuration](../cloudbuild.yaml) · [Deployment guide](DEPLOY.md) · [Provider checks](SETUP_WIZARD.md)

### Optional owner note

The original Google Cloud project was suspended near the submission deadline.

## Judging self-assessment

| Criterion | What judges can check | Gap |
| --- | --- | --- |
| Idea & Uniqueness | A worker can state a payment in everyday language, review a structured record, and use the same diary and agreement to check a shortfall. The agents also use that context to guide the rights and evidence steps. [Agent registry](AGENT_REGISTRY.md) · [Ledger](LEDGER.md) | The repository demonstrates the workflow with evaluations and synthetic data. Worker outcomes are unmeasured. |
| End-to-End Functionality | The local API demo covers a shortfall, receipt extraction and review, an approved complaint PDF, and a case timeline. The December 2 audit records “**Production smoke:** 20/20.” [Local worker demo](DEMO_PHASE45.md) · [Audit](AUDIT_PHASES_1-7.md#evidence) | The local demo substitutes a Gemini response. The earlier test report records “1/2 matching tests passed” for the API demo criterion. External handoff depends on a verified portal for the issue. [Test results](TEST_RESULTS_HISTORICAL.md#acceptance-criteria) · [Complaints](COMPLAINTS.md) |
| UI/UX | A worker can select a language, use voice or text, review a proposal, and reach their wages, rights and cases from the browser app. Text size and quiet mode appear in settings. [Frontend verification](../mobile/VERIFICATION.md) · [Frontend integration](FRONTEND_INTEGRATION.md) | App-wide text scaling is open. Real-phone microphone, caption and RTL checks are pending. [Frontend status](../mobile/PHASE8.md) · [Open verification](AUDIT_PHASES_1-7.md#open-verification-and-deployment-decisions) |
| Shippability | Cloud Run deployment, Firebase sign-in, Firestore persistence, private storage, a setup wizard and an admin console are documented. The audit records historical production smoke and voice checks. [Deploy](DEPLOY.md) · [Setup wizard](SETUP_WIZARD.md) · [Audit](AUDIT_PHASES_1-7.md#evidence) | The owner needs to supply and verify the current deployed link, including sign-in, a persistent test write and read, and evidence access, before describing the deployment as ready for workers. |
| Use of Agents | Core delegates to two ADK specialists. Gemini can interpret text, support Live audio, and extract fields from receipt images or PDFs. The latest audit reports “**97.9%** primary accuracy against the 95% target.” [Architecture](ARCHITECTURE.md) · [Audit](AUDIT_PHASES_1-7.md#evidence) | The earlier held-out run recorded “94.4% (134/142)”, and live diary scenarios recorded “46/51 scenarios passed (90.2%)”. The Live safety gate depends on the provider transcript. [Test results](TEST_RESULTS_HISTORICAL.md#evaluations) · [Live voice](VOICE_LIVE.md#output-safety-gate-o01) |
| Best Local Solution | The app understands Pakistani number words, applies Pakistan dates to the diary, and connects workers to locally verified sources, offices and complaint portals. [Agent registry](AGENT_REGISTRY.md) · [Legal sources](LEGAL_SOURCES.md) · [Help nearby](PLACES.md) | Verified legal and office coverage is mainly Punjab. Portal availability depends on the issue and jurisdiction. [Complaints](COMPLAINTS.md#verified-official-complaint-portals) |
| Best Accessibility & Inclusion | Voice and text paths, spoken readback, captions, and Urdu and Shahmukhi layouts support workers who may find written forms hard to use. [Voice](VOICE.md) · [Live voice](VOICE_LIVE.md) · [Frontend integration](FRONTEND_INTEGRATION.md) | Punjabi speech is experimental. Native-speaker review and real-device checks remain open. [Voice](VOICE.md) · [Open verification](AUDIT_PHASES_1-7.md#open-verification-and-deployment-decisions) |

## Three-minute demo script

Record with fictional data. Use the [local worker demo](DEMO_PHASE45.md) for the wage example. Capture voice and document extraction where those providers are enabled. Label any recorded preview or mocked provider shown on screen.

| Scene | Seconds | On screen | Narration |
| --- | --- | --- | --- |
| 1. Set up the problem | 0–20 (20 s) | HaqMera welcome, language choices and pay overview. | “If a worker gets less pay than they agreed to, it can be hard to show what is missing. HaqMera helps workers keep their own record. They can speak, type, or use buttons.” |
| 2. Record and confirm | 20–52 (32 s) | Choose Urdu. Start recording, show the transcript and proposed amount and date, then tap Confirm. | “I'll use a sample job and record what I got paid. **Urdu:** مجھے آج آٹھ سو روپے ملے۔ The assistant shows the date and amount. I can check both, then tap Confirm to save the record.” |
| 3. Check the shortfall | 52–78 (26 s) | Show the diary comparison and the agreed PKR 1,200, paid PKR 800 and outstanding PKR 400. Switch the assistant to Punjabi for the spoken question. | “The deal was twelve hundred rupees. The diary shows eight hundred paid and four hundred still owed. I can ask about my pay in Punjabi. **Punjabi:** میرے کِنّے پیسے باقی نیں؟” |
| 4. Verify sources and evidence | 78–108 (30 s) | Ask about Punjab payment timing to show a cited rights answer. Upload a sample receipt and show the proposed fields and review controls. | “I can open a source to see where the rights guidance came from. I can also add a receipt. Gemini suggests fields from the receipt, and I check the amount and date before accepting them.” |
| 5. Prepare the next step | 108–143 (35 s) | Open the shortfall investigation, review the complaint draft, download its PDF, and show the handoff options and case status. | “I can review the shortfall and the evidence together, then approve the complaint draft and download it. If there's a verified portal for my issue, I can open it and file the complaint myself. Any submission I report appears in my case history.” |
| 6. Explain the agents | 143–168 (25 s) | Show the architecture diagram, then return to the confirmation and receipt review screens. | “HaqMeraCore routes my request. The Personal Assistant helps with my records. Rights and Resolution helps with sources and the next steps. The backend works out the pay and saves a proposed wage entry after I confirm.” |
| 7. Close | 168–180 (12 s) | Show the deployed app, judges' showcase and GitHub link on the end card. | “HaqMera helps workers keep a record, check their pay, and choose what to do next. You can try the worker flow from these links.” |
