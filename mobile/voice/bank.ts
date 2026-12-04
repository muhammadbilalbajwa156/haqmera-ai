/**
 * Fixed assistant speech (prompts, tour, reviewed answers and acknowledgements) recorded once
 * per language with the app's own voice. A sentence that matches exactly plays from this bank at once, with no
 * synthesis call, so the words spoken are always the reviewed catalogue text. Anything else (names, amounts,
 * dates) is still synthesized live.
 */
type Bank = {
  version: number;
  clips: Record<string, Record<string, string>>;
  acknowledgements?: Record<string, string[]>;
};

const BASE = "/voice/bank/";
let loading: Promise<Bank | undefined> | undefined;
let bank: Bank | undefined;
const nextAcknowledgement: Record<string, number> = {};
const warmed = new Set<string>();
const acknowledgementUrls = new Map<string, string>();

const normalize = (text: string) => text.replace(/\s+/g, " ").trim();

export function loadVoiceBank(): Promise<Bank | undefined> {
  if (typeof fetch === "undefined") return Promise.resolve(undefined);
  loading ??= fetch(`${BASE}index.json`)
    .then((response) => {
      if (!response.ok) throw new Error("VOICE_BANK_UNAVAILABLE");
      return response.json() as Promise<Bank>;
    })
    .then((value) => (bank = value))
    .catch(() => {
      loading = undefined; // try again on the next sentence
      return undefined;
    });
  return loading;
}

/** URL of the recorded clip for this exact sentence, if the bank has one. */
export async function bankClip(sentence: string, locale: string): Promise<string | undefined> {
  if (!bank) await loadVoiceBank();
  return loadedBankClip(sentence, locale);
}

export function loadedBankClip(sentence: string, locale: string): string | undefined {
  const file = bank?.clips[locale]?.[normalize(sentence)];
  return file ? BASE + file : undefined;
}

export function bankAcknowledgement(locale: string): string | undefined {
  const files = bank?.acknowledgements?.[locale];
  if (!files?.length) return undefined;
  const index = nextAcknowledgement[locale] ?? 0;
  nextAcknowledgement[locale] = (index + 1) % files.length;
  const file = files[index];
  return file ? acknowledgementUrls.get(file) ?? BASE + file : undefined;
}

export async function warmVoiceAcknowledgements(locale: string) {
  const loaded = bank ?? (await loadVoiceBank());
  for (const file of loaded?.acknowledgements?.[locale] ?? []) {
    if (warmed.has(file)) continue;
    warmed.add(file);
    void fetch(BASE + file)
      .then((response) => {
        if (!response.ok) throw new Error("VOICE_CLIP_UNAVAILABLE");
        return response.blob();
      })
      .then((blob) => acknowledgementUrls.set(file, URL.createObjectURL(blob)))
      .catch(() => warmed.delete(file));
  }
}

/** Splits text into sentences the same way the bank was built. */
export const bankSentences = (text: string) =>
  normalize(text).split(/(?<=[۔؟?!.])\s+/u).filter(Boolean);

if (typeof window !== "undefined") void loadVoiceBank();
