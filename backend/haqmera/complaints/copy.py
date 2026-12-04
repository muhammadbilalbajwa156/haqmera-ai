"""Plain-language complaint explanations and status labels."""

from haqmera.core.localization import LOCALE_KEYS

_COPY = {
    "draft": ("مسودہ", "Maswada", "مسودہ", "Draft"),
    "awaiting_review": (
        "آپ کے جائزے کا انتظار",
        "Aap ke jaizay ka intezar",
        "تہاڈے جائزے دا انتظار",
        "Awaiting your review",
    ),
    "approved": ("آپ کی منظوری درج ہے", "Aap ki manzoori darj hai", "تہاڈی منظوری درج اے", "Approved by you"),
    "portal_opened": (
        "پورٹل کھولنا ریکارڈ میں درج ہے",
        "Portal kholna record mein darj hai",
        "پورٹل کھولنا ریکارڈ وچ درج اے",
        "Portal opening recorded",
    ),
    "handoff_attempted": (
        "آگے بھیجنے کی کوشش درج ہے",
        "Aagay bhejnay ki koshish darj hai",
        "اگے بھیجن دی کوشش درج اے",
        "Handoff attempt recorded",
    ),
    "submission_confirmed": (
        "آپ نے جمع کرانے کی تصدیق کی ہے",
        "Aap ne jama karanay ki tasdeeq ki hai",
        "تسی جمع کراؤن دی تصدیق کیتی اے",
        "You confirmed submission",
    ),
    "reference_received": (
        "آپ نے سرکاری حوالہ درج کیا",
        "Aap ne sarkari hawala darj kiya",
        "تسی سرکاری حوالہ درج کیتا اے",
        "You entered an official reference",
    ),
    "under_review": (
        "جائزہ جاری ہے (ریکارڈ میں درج)",
        "Jaiza jaari hai (record mein darj)",
        "جائزہ چل ریا اے (ریکارڈ وچ درج)",
        "Review in progress (recorded)",
    ),
    "resolved": ("حل ہونے کا اندراج", "Hal honay ka indraj", "حل ہون دا اندراج", "Resolution recorded"),
    "closed": ("ریکارڈ بند ہے", "Record band hai", "ریکارڈ بند اے", "Record closed"),
    "amendment": ("ترمیم", "Tarmeem", "ترمیم", "Amendment"),
    "earlier_version": ("پرانا نسخہ", "Purana nuskha", "پرانا نسخہ", "Earlier version"),
    "unpaid_wages": ("بقایا اجرت", "Baqaya ujrat", "بقایا مزدوری", "Unpaid wages"),
    "underpayment": ("کم ادائیگی", "Kam adaigi", "مزدوری گھٹ ملنا", "Underpayment"),
    "unfair_deductions": ("کٹوتیوں پر اعتراض", "Katotiyon par aitraaz", "کٹوتیاں اُتے اعتراض", "Questioned deductions"),
    "overtime_unpaid": (
        "اوور ٹائم کی بقایا اجرت",
        "Overtime ki baqaya ujrat",
        "اوور ٹائم دی بقایا مزدوری",
        "Unpaid overtime",
    ),
    "below_minimum_wage": (
        "کم از کم اجرت سے متعلق خدشہ",
        "Kam az kam ujrat se mutalliq khadsha",
        "گھٹ توں گھٹ مزدوری بارے خدشہ",
        "Minimum wage concern",
    ),
    "unsafe_conditions": (
        "کام کی جگہ کی حفاظت سے متعلق خدشہ",
        "Kaam ki jagah ki hifazat se mutalliq khadsha",
        "کم والی تھاں دی حفاظت بارے خدشہ",
        "Workplace safety concern",
    ),
    "harassment": ("ہراسانی کی شکایت", "Harasani ki shikayat", "ہراسانی دی شکایت", "Reported harassment"),
    "wrongful_termination": (
        "ملازمت ختم کرنے پر اعتراض",
        "Mulazmat khatam karnay par aitraaz",
        "نوکری ختم کرن اُتے اعتراض",
        "Disputed termination",
    ),
    "other": ("دیگر معاملہ", "Doosra maamla", "ہور معاملہ", "Other issue"),
    "issue": ("آپ کا بتایا ہوا معاملہ", "Aap ka bataya hua maamla", "تہاڈا دسیا ہویا معاملہ", "Your reported issue"),
    "account": ("آپ کا بیان", "Aap ka bayan", "تہاڈا بیان", "Your account"),
    "resolution": (
        "آپ کیا حل چاہتے ہیں",
        "Aap kya hal chahtay hain",
        "تسی کیہڑا حل چاہندے او",
        "What you want to happen",
    ),
    "balance": (
        "ریکارڈ سے حساب کی گئی بقایا رقم (روپے)",
        "Record se hisaab ki gayi baqaya raqam (rupay)",
        "ریکارڈ دے حساب نال بقایا رقم (روپے)",
        "Balance calculated from records (PKR)",
    ),
    "review": (
        "شکایت جمع کرانے سے پہلے بیان، حساب اور ثبوت دیکھیں۔ مسودے کی منظوری یا پورٹل کھولنے سے شکایت جمع نہیں ہوتی۔",
        "Shikayat jama karanay se pehle bayan, hisaab aur saboot dekhein. "
        "Maswaday ki manzoori ya portal kholnay se shikayat jama nahi hoti.",
        "شکایت جمع کراؤن توں پہلاں بیان، حساب تے ثبوت ویکھ لو۔ "
        "مسودہ منظور کرن یا پورٹل کھولن نال شکایت جمع نئیں ہوندی۔",
        "Review the account, calculations and evidence before submitting. "
        "Approving the draft or opening the portal does not submit the complaint.",
    ),
    "disclaimer": (
        "یہ دستاویز کارکن کے ریکارڈ کا خلاصہ ہے۔ یہ کسی قانونی نتیجے یا سرکاری فیصلے کو ثابت نہیں کرتی۔",
        "Yeh dastawez karkun ke record ka khulasa hai. Yeh kisi "
        "qanooni nateeje ya sarkari faislay ko sabit nahi karti.",
        "ایہہ دستاویز کارکن دے ریکارڈ دا خلاصہ اے۔ ایہہ کسے قانونی نتیجے یا سرکاری فیصلے نوں ثابت نئیں کردی۔",
        "This document summarizes the worker’s records. It establishes no legal finding or official decision.",
    ),
}


def copy(locale: str, key: str) -> str:
    return _COPY[key][LOCALE_KEYS.index(locale)]
