import React, { createContext, useContext } from "react";
import { extraUr, occupationLabel, shellEn, shellPa, shellUr } from "./copy";

export type Locale = "en" | "ur" | "pa";
export const localeTag = (locale: Locale) =>
  ({ en: "en-PK", ur: "ur-PK", pa: "pa-Arab-PK" })[locale];
export const LocaleContext = createContext<{
  locale: Locale;
  setLocale: (locale: Locale) => void;
}>({ locale: "ur", setLocale: () => undefined });
export const useLocale = () => useContext(LocaleContext);

export const isolateNumber = (value: string) => `\u2066${value}\u2069`;

export function formatNumber(value: string | number | null | undefined, locale: Locale, minimumFractionDigits = 0) {
  if (value == null || value === "" || !Number.isFinite(Number(value))) return "—";
  return new Intl.NumberFormat(localeTag(locale), {
    minimumFractionDigits,
    maximumFractionDigits: 2,
  }).format(Number(value));
}

export function formatDate(value: string, locale: Locale, options: Intl.DateTimeFormatOptions = { dateStyle: "medium" }) {
  const date = new Date(/^\d{4}-\d{2}-\d{2}$/.test(value) ? value + "T12:00:00Z" : value);
  if (!Number.isFinite(date.getTime())) return value;
  return new Intl.DateTimeFormat(localeTag(locale), { timeZone: "Asia/Karachi", ...options }).format(date);
}

export function rupeeLabel(value: string, locale: Locale) {
  if (value === "—") return value;
  // Native review: show the amount first in Urdu and Shahmukhi.
  return locale === "en" ? `Rs ${value}` : `${isolateNumber(value)} روپے`;
}

// Native review is pending for the Urdu interface wording below.
// Keep interface translations separate from worker-entered values.
const ur: Record<string, string> = {
  ...extraUr,
  "Go back": "واپس جائیں",
  "Skip App Tour": "تعارفی دورہ چھوڑیں",
  "Skip Tour": "تعارفی دورہ چھوڑیں",
  "Personal Onboarding": "ذاتی معلومات کا اندراج",
  "Set up your profile": "اپنا پروفائل مکمل کریں",
  "Tell us about your work so we can\nprotect your rights and wages.":
    "اپنے کام کی معلومات دیں تاکہ ہم آپ کے حقوق اور اجرت کے تحفظ میں مدد کر سکیں۔",
  "HaqMera Assistant": "حق میرا معاون",
  "Speak Your Details": "اپنی معلومات بول کر بتائیں",
  "Just talk and I’ll fill everything for you.":
    "بس بات کریں، میں آپ کی معلومات درج کر دوں گا۔",
  "Or fill quickly": "یا خود درج کریں",
  "Full Name": "پورا نام",
  Occupation: "پیشہ / کام",
  Location: "مقام",
  "Daily Wage": "یومیہ اجرت",
  "Working Hours": "کام کے اوقات",
  "Payment Schedule": "ادائیگی کا شیڈول",
  Mason: "مستری",
  "Lahore, Pakistan": "لاہور، پاکستان",
  Lahore: "لاہور",
  "Daily (end of day)": "روزانہ، دن کے آخر میں",
  "Your details help us:": "یہ معلومات کیوں ضروری ہیں؟",
  "Track your wages, spot short payments,\nand get support if needed.":
    "اجرت کا ریکارڈ رکھنے، کم ادائیگی کی نشاندہی کرنے اور ضرورت پڑنے پر مدد فراہم کرنے کے لیے۔",
  "Edit Information": "معلومات میں تبدیلی کریں",
  "Confirm & Continue": "تصدیق کریں اور آگے بڑھیں",
  "Open profile": "پروفائل کھولیں",
  Language: "زبان",
  "Change language": "زبان تبدیل کریں",
  Notifications: "اطلاعات",
  "Your recent underpayment pattern is shown on Home.":
    "کم اجرت ملنے کی حالیہ تفصیل ہوم پر موجود ہے۔",
  "THU · 12 JUN": "جمعرات، 12 جون",
  "You’re owed": "آپ کی بقایا اجرت",
  "You’re owed ": "آپ کی بقایا اجرت ",
  "Received in June": "جون میں وصول شدہ اجرت",
  "16 / 22 DAYS": "22 میں سے 16 دن",
  "Paid in full": "مکمل ادائیگی",
  Underpaid: "کم ادائیگی",
  Today: "آج کی اجرت",
  Expected: "طے شدہ یومیہ اجرت",
  "/ day": "/ روزانہ",
  "Speak to HaqMera": "حق میرا معاون سے بات کریں",
  "PATTERN DETECTED · 2 MIN AGO": "مسلسل کم ادائیگی · 2 منٹ پہلے",
  "Underpaid 3 days in a row.": "مسلسل تین دن کم اجرت ملی ہے۔",
  "Today’s wage is paid in full.": "آج کی اجرت پوری مل گئی ہے۔",
  "Your updated payment is reflected above.":
    "نئی ادائیگی اوپر درج کر دی گئی ہے۔",
  "Prepare complaint": "شکایت تیار کریں",
  "Complaint preparation requires the case service. No complaint has been submitted.":
    "شکایت تیار کرنے کے لیے متعلقہ سروس کا منسلک ہونا ضروری ہے۔ ابھی کوئی شکایت جمع نہیں کی گئی۔",
  "Read underpayment alert aloud": "کم ادائیگی کی اطلاع سنیں",
  "Listen to your alert": "اپنی اطلاع سنیں",
  "Audio playback requires the HaqMera speech service.":
    "آواز سننے کے لیے حق میرا کی صوتی سروس کا منسلک ہونا ضروری ہے۔",
  "Record wage": "اجرت درج کریں",
  Attendance: "حاضری",
  "Attendance recording requires the worker diary service.":
    "حاضری درج کرنے کے لیے ڈائری کی سروس کا منسلک ہونا ضروری ہے۔",
  "My rights": "میرے حقوق",
  Contract: "معاہدہ",
  Documents: "دستاویزات",
  More: "مزید",
  Home: "ہوم",
  Diary: "ڈائری",
  Speak: "بولیں",
  Cases: "کیس",
  Maps: "نقشہ",
  Profile: "پروفائل",
  Close: "بند کریں",
  "Close dialog": "یہ خانہ بند کریں",
  "Save details": "معلومات محفوظ کریں",
  "Got it": "ٹھیک ہے",
  "Today’s payment · PKR": "آج کی وصول شدہ رقم · پاکستانی روپے",
  "Wage amount": "اجرت کی رقم",
  "This preview updates the sample payment on this device.":
    "اس پیش منظر میں صرف اسی آلے پر نمونہ ادائیگی تبدیل ہوتی ہے۔",
  "Please complete each field.": "براہِ کرم ہر خانہ مکمل کریں۔",
  "Enter a valid daily wage in PKR.":
    "پاکستانی روپوں میں درست یومیہ اجرت درج کریں۔",
  "Working hours must be between 0 and 24.":
    "کام کے گھنٹے صفر سے زیادہ اور 24 سے کم یا برابر ہونے چاہییں۔",
  "Enter a valid wage in PKR.": "پاکستانی روپوں میں درست اجرت درج کریں۔",
  "This feature requires the connected HaqMera backend service.":
    "اس سہولت کے لیے حق میرا کی متعلقہ سروس کا منسلک ہونا ضروری ہے۔",
  "Welcome to": "حق میرا میں",
  HaqMera: "خوش آمدید!",
  "Speak or Select Language": "بول کر یا چھو کر زبان منتخب کریں",
  Urdu: "اردو",
  English: "انگریزی",
  Punjabi: "پنجابی",
  "Login / Register": "لاگ اِن / رجسٹر کریں",
  "Punjabi support": "پنجابی زبان",
  "Punjabi is not available in this preview yet. Please choose Urdu or English.":
    "اس پیش منظر میں پنجابی ابھی دستیاب نہیں۔ براہِ کرم اردو یا انگریزی منتخب کریں۔",
  "Call preview": "گفتگو کا پیش منظر",
  "Hello! How can I help you today?":
    "السلام علیکم! آج میں آپ کی کیسے مدد کر سکتا ہوں؟",
  "I want to record today’s wage and check if it’s according to my contract.":
    "میں آج کی اجرت درج کرنا چاہتا ہوں اور دیکھنا چاہتا ہوں کہ یہ میرے معاہدے کے مطابق ہے یا نہیں۔",
  "Sure! I’m recording your wage and checking it with your contract.":
    "ضرور! میں آپ کی آج کی اجرت درج کر کے اسے آپ کے معاہدے سے ملا رہا ہوں۔",
  "Checking your wages…": "آپ کی اجرت کی جانچ جاری ہے…",
  "Comparing with your contract": "آپ کے معاہدے سے موازنہ کیا جا رہا ہے",
  Mute: "مائیک بند کریں",
  Unmute: "مائیک کھولیں",
  "End Call": "گفتگو ختم کریں",
  Text: "متن",
  Upload: "دستاویز",
  Repeat: "دوبارہ سنیں",
  Interrupt: "روکیں",
  Paused: "روک دیا گیا ہے",
  "Ready when you are": "آپ کی بات سننے کے لیے تیار",
  "Voice service": "صوتی سروس",
  "This is a screen preview. A live voice connection is not active.":
    "یہ اسکرین کا پیش منظر ہے۔ براہِ راست صوتی رابطہ فعال نہیں ہے۔",
  "Document upload": "دستاویز اپ لوڈ کریں",
  "Document upload will be available with the connected document service.":
    "دستاویزات کی سروس منسلک ہونے پر اپ لوڈ کی سہولت دستیاب ہو گی۔",
  "Type a message": "اپنا پیغام لکھیں",
  "Add preview message": "پیش منظر میں پیغام شامل کریں",
  "Preview message only; nothing is sent.":
    "یہ صرف نمونہ پیغام ہے؛ اسے بھیجا نہیں جائے گا۔",
  Online: "دستیاب",
  "Return to welcome": "خوش آمدید اسکرین پر واپس جائیں",
};

export function translate(text: string, locale: Locale): string {
  const greeting = text.match(/^Salam, (.+)\.$/);
  if (greeting) {
    if (locale === "en") return greeting[1] === "Worker" ? "Hello!" : `Hello, ${greeting[1]}!`;
    return greeting[1] === "Worker" ? "السلام علیکم!" : `سلام، ${greeting[1]}!`;
  }
  if (locale === "en") return shellEn[text] ?? occupationLabel(text, locale);
  if (locale === "pa" && shellPa[text]) return shellPa[text];
  if (locale === "ur" && shellUr[text]) return shellUr[text];
  // Native review: action labels and formatted values in Urdu and Shahmukhi.
  if (locale === "pa" && text.startsWith("Edit "))
    return `${translate(text.slice(5), locale)} بدلو`;
  if (ur[text]) return ur[text];
  if (text.startsWith("Edit "))
    return `تبدیل کریں: ${translate(text.slice(5), locale)}`;
  if (/^\d{4}-\d{2}$/.test(text))
    return formatDate(text + "-15", locale, { month: "long", year: "numeric" });
  const summary = text.match(/^(Agreed|Received|Underpayment): Rs ([\d,.]+)$/);
  if (summary)
    return `${translate(summary[1]!, locale)}: \u2066${summary[2]}\u2069 روپے`;
  const dayCount = text.match(/^(\d+) \/ 22 DAYS$/);
  if (dayCount) return `22 میں سے ${dayCount[1]} دن`;
  const a11yDays = text.match(/^22 work days, (\d+) completed$/);
  if (a11yDays) return `کام کے 22 دنوں میں سے ${a11yDays[1]} مکمل ہو چکے ہیں`;
  const hours = text.match(/^([\d.]+) hours \/ day$/);
  if (hours) return locale === "pa" ? `روز دے ${isolateNumber(hours[1]!)} گھنٹے` : `روزانہ ${isolateNumber(hours[1]!)} گھنٹے`;
  const shortfall = text.match(/^Recorded shortfall: Rs ([\d,.]+)$/);
  if (shortfall) return `درج شدہ اجرت کی کمی: ${shortfall[1]} روپے`;
  const missing = text.match(/^Rs ([\d,.]+) missing \(10, 11 and 12 June\)\.$/);
  if (missing) return `10، 11 اور 12 جون کے ${missing[1]} روپے بقایا ہیں۔`;
  const expected = text.match(/^\/ ([\d,.]+) PKR$/);
  if (expected) return `\u2066/ ${expected[1]}\u2069 روپے`;
  const amount = text.match(/^(?:Rs (-?\d[\d,]*(?:\.\d+)?)|(-?\d[\d,]*(?:\.\d+)?) PKR)(\.)?$/);
  if (amount) return rupeeLabel((amount[1] ?? amount[2])!, locale) + (amount[3] ? "۔" : "");
  if (text === "Mason · Lahore") return "مستری · لاہور";
  return occupationLabel(text, locale);
}
