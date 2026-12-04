# HaqMera AI — Phase 7 brief: voice quality, one HaqMera voice, Google services

Owner request (2026-12-01, after testing Phase 6 voice in all three languages): improve everything proposed, add a
custom/consistent HaqMera voice in every language, and use more Google services where they help workers.

Feature scope
- **P7A Voice quality + one HaqMera voice**: Live input transcripts in Urdu/Shahmukhi script (never Devanagari);
  Live wage proposals use the same preconditions as turn-based voice; Speech-to-Text adaptation for wage vocabulary and
  spoken amounts; one recognizable voice across ur/pa/en in TTS and Live (prebuilt by default; a cloned/custom voice
  only with a consenting speaker supplied by the owner).
- **P7B Find help near me**: verified office registry from official sources + Google Maps Platform (nearest office,
  distance, directions link), location only by explicit worker action, never stored or logged.
- **P7C Official legal library**: Vertex AI Search over the owner-supplied official PDFs only; answers quote the exact
  section with citation; Labour Code 2026 shown as "commencement not verified; not applied".
- **P7D Phone channel + spoken notifications**: Dialogflow CX webhook so workers without smartphones can call;
  phone-number linking + PIN; FCM push for existing reminders. No phone numbers or paid telephony bought without the
  owner.

Binding: three runtime agents only (new features are tools/services); no invented laws, offices, addresses or numbers;
confirmation gates and idempotency unchanged; cloud resources only as each brief allows, all reported.
