"""Worker-facing rights and resolution copy in LOCALE_KEYS order."""

import unicodedata

from haqmera.automation.copy3 import pick
from haqmera.core.localization import Locale
from haqmera.schemas.rights import Jurisdiction, LegalTopic

_COPY = {
    "question": (
        "اپنے کام یا اجرت کے بارے میں کیا جاننا چاہتے ہیں؟",
        "Apne kaam ya ujrat ke bare mein kya janna chahte hain?",
        "تسی اپنے کم یا مزدوری بارے کی جاننا چاہندے او؟",
        "What would you like to know about your work or pay?",
    ),
    "no_source": (
        "اس سوال کے لیے مجھے کوئی تصدیق شدہ قانونی ذریعہ نہیں ملا۔",
        "Is sawal ke liye mujhe koi tasdeeq shuda qanooni zariya nahi mila.",
        "ایس سوال لئی مینوں کوئی تصدیق شدہ قانونی ذریعہ نئیں لبھا۔",
        "I couldn’t find a verified legal source for this question.",
    ),
    "no_topic_source": (
        "مجھے {topic} کے بارے میں ابھی کوئی تصدیق شدہ قانونی ذریعہ نہیں ملا۔",
        "{topic} ke bare mein abhi koi tasdeeq shuda qanooni zariya dastiyab nahi hai.",
        "{topic} بارے ہلے کوئی تصدیق شدہ قانونی ذریعہ موجود نئیں۔",
        "{topic} — I don’t have a verified legal source for this topic yet.",
    ),
    "guidance": (
        "اپنے کام، طے شدہ اجرت اور ادائیگیوں کا ریکارڈ سنبھالیں۔ اپنے معاملے کے لیے قانونی مدد لیں۔",
        "Apne kaam, tay shuda ujrat aur adaigiyon ka record sambhalein. Apne mamlay ke liye qanooni madad lein.",
        "اپنے کم، طے کیتی مزدوری تے ادائیگیاں دا ریکارڈ سانبھ کے رکھو۔ اپنے معاملے لئی قانونی مدد لو۔",
        "Keep records of your work, agreed pay and payments. Seek legal aid for advice about your situation.",
    ),
    "disclaimer": (
        "یہ عام معلومات ہیں۔ قانونی امداد کے کسی مشیر سے پوچھیں کہ آپ کے کام پر کون سے قواعد لاگو ہوتے ہیں۔",
        "Yeh aam maloomat hain. Qanooni imdad ke kisi musheer se "
        "poochein ke aap ke kaam par kaun se qawaid laagu hotay hain.",
        "ایہہ عام معلومات نیں۔ قانونی مدد دے کسے صلاح کار توں پچھو کہ تہاڈے کم اُتے کیہڑے قاعدے لاگو ہوندے نیں۔",
        "This is general information. Ask a legal aid adviser which rules apply to your work.",
    ),
    "user_rate": (
        "آپ کے ریکارڈ میں طے شدہ شرحِ اجرت {rate} روپے درج ہے۔",
        "Aap ke record mein tay shuda sharah-e-ujrat {rate} rupay darj hai.",
        "تہاڈے ریکارڈ وچ مزدوری دی طے کیتی شرح {rate} روپے درج اے۔",
        "Your records show an agreed pay rate of PKR {rate}.",
    ),
    "potential_shortfall": (
        "{start} سے {end} تک آپ کے ریکارڈ کے مطابق طے شدہ اجرت سے {amount} روپے کی ممکنہ کمی ہے۔",
        "{start} se {end} tak aap ke record ke mutabiq tay shuda ujrat se {amount} rupay ki mumkin kami hai.",
        "{start} توں {end} تک تہاڈے ریکارڈ دے مطابق طے کیتی مزدوری توں {amount} روپے گھٹ ہو سکدے نیں۔",
        "From {start} to {end}, your records show a possible PKR {amount} shortfall against your agreed pay.",
    ),
    "source_summary": (
        "تصدیق شدہ ذریعے کا سادہ خلاصہ",
        "Tasdeeq shuda zariye ka saada khulasa",
        "تصدیق شدہ ذریعے دا سوکھا خلاصہ",
        "Plain-language summary of a verified source",
    ),
    "source_quote": (
        "تصدیق شدہ ذریعے سے اصل اقتباس",
        "Tasdeeq shuda zariye se asal iqtibas",
        "تصدیق شدہ ذریعے توں اصل اقتباس",
        "Original excerpt from a verified source",
    ),
    "source_open": (
        "مزید تفصیل کے لیے تصدیق شدہ ذریعہ کھولیں۔",
        "Mazeed tafseel ke liye tasdeeq shuda zariya kholein.",
        "ہور تفصیل لئی تصدیق شدہ ذریعہ کھولو۔",
        "Open the verified source for more detail.",
    ),
    "source_details": (
        "دائرۂ اختیار: {jurisdiction}۔ تاریخِ نفاذ: {date}۔",
        "Daira-e-ikhtiyar: {jurisdiction}. Tareekh-e-nafaaz: {date}.",
        "دائرۂ اختیار: {jurisdiction}۔ لاگو ہون دی تاریخ: {date}۔",
        "Jurisdiction: {jurisdiction}. Effective date: {date}.",
    ),
    "unknown_date": ("دستیاب نہیں", "dastiyab nahi", "موجود نئیں", "unavailable"),
    "contract_ask": (
        "معاہدے کا مسودہ تیار کرنے کے لیے {field} بتائیں۔",
        "Muahiday ka musawada tayyar karne ke liye {field} batayein.",
        "معاہدے دا مسودہ تیار کرن لئی {field} دسو۔",
        "To prepare your draft agreement, please provide {field}.",
    ),
    "contract_review": (
        "جائزے کے لیے اپنا معاہدہ معاہدوں والے حصے یا ثبوتوں کے محفوظ ریکارڈ میں کھولیں۔",
        "Jaizay ke liye apna moahida moahidon walay hissay ya sabooton ke mehfooz record mein kholein.",
        "جائزے لئی اپنا معاہدہ معاہدیاں والے حصے یا ثبوتاں دے محفوظ ریکارڈ وچ کھولو۔",
        "Open your agreement in Contracts or the evidence vault to review it.",
    ),
    "contract_ready": (
        "یہ تفصیلات دیکھیں۔ آپ کی تصدیق کے بعد ایپ معاہدے کا مسودہ تیار کرے گی۔",
        "Yeh tafseelaat dekhein. Aap ki tasdeeq ke baad app moahiday ka maswada tayyar karegi.",
        "ایہہ تفصیل ویکھ لو۔ تہاڈی تصدیق توں بعد ایپ معاہدے دا مسودہ تیار کرے گی۔",
        "Review these details. The app will generate a draft agreement when you confirm.",
    ),
    "contract_input": (
        "معاہدے کے مسودے کے لیے اپنی تفصیل یہاں دیں",
        "Moahiday ke maswaday ke liye apni tafseel yahan dein",
        "معاہدے دے مسودے لئی اپنی تفصیل ایتھے دیو",
        "Enter details for your agreement draft",
    ),
    "contract_cancel": (
        "معاہدے کے لیے تفصیلات جمع کرنے کا عمل روک دیا ہے۔",
        "Moahiday ke liye tafseelaat jama karne ka amal rok diya hai.",
        "معاہدے لئی تفصیل اکٹھی کرنی روک دِتی اے۔",
        "I’ve stopped collecting details for the agreement.",
    ),
    "worker_name": ("اپنا نام", "apna naam", "اپنا ناں", "your name"),
    "employer_name": ("آجر کا نام", "aajir ka naam", "کم دین والے دا ناں", "your employer’s name"),
    "job_title": ("کام کا نام", "kaam ka naam", "کم دا ناں", "your job title"),
    "work_location": ("کام کی جگہ", "kaam ki jagah", "کم دی تھاں", "where you work"),
    "pay_arrangement": (
        "اجرت کی بنیاد (روزانہ، فی گھنٹہ، ہفتہ وار، ماہانہ یا فی نگ)",
        "ujrat ki bunyaad (rozana, fi ghanta, hafta-war, mahana ya fi nag)",
        "مزدوری دی بنیاد (روزانہ، فی گھنٹہ، ہفتہ وار، مہینہ وار یا فی نگ)",
        "how your pay is set (daily, hourly, weekly, monthly or piece rate)",
    ),
    "rate_pkr": (
        "طے شدہ شرحِ اجرت روپے میں",
        "tay shuda sharah-e-ujrat rupay mein",
        "مزدوری دی طے کیتی شرح روپیاں وچ",
        "the agreed rate in rupees",
    ),
    "payment_schedule": ("ادائیگی کب ہوتی ہے", "adaigi kab hoti hai", "پیسے کدوں ملدے نیں", "when you get paid"),
    "start_date": (
        "کام شروع کرنے کی تاریخ (سال-مہینہ-دن)",
        "kaam shuru karne ki tareekh (saal-mahina-din)",
        "کم شروع کرن دی تاریخ (سال-مہینہ-دن)",
        "the start date (year-month-day)",
    ),
    "vault": (
        "فائل یا ریکارڈنگ شامل کرنے کے لیے ثبوتوں کا محفوظ ریکارڈ کھولیں۔",
        "File ya recording shamil karne ke liye sabooton ka mehfooz record kholein.",
        "فائل یا ریکارڈنگ پاؤن لئی ثبوتاں دا محفوظ ریکارڈ کھولو۔",
        "Open your evidence vault to add a file or recording.",
    ),
    "extraction_review": (
        "تجویز کردہ ہر تفصیل کا جائزہ لیں اور خود تصدیق کریں۔ صرف "
        "یہ کہ تحریر پڑھی جا سکتی ہے، اس کے اصل ہونے کا ثبوت نہیں۔",
        "Tajweez karda har tafseel ka jaiza lein aur khud tasdeeq karein. Sirf "
        "yeh ke tehreer parhi ja sakti hai, us ke asal honay ka saboot nahi.",
        "دسی گئی ہر تفصیل ویکھو تے آپ تصدیق کرو۔ صرف ایہہ کہ لکھت پڑھی جا سکدی اے، اوہدے اصلی ہون دا ثبوت نئیں۔",
        "Review and confirm each suggested detail yourself. Readable text alone cannot establish authenticity.",
    ),
    "extraction_empty": (
        "ابھی جائزے کے لیے کوئی تجویز نہیں۔ ایک فائل منتخب کریں اور ایپ سے اسے پڑھنے کے لیے کہیں۔",
        "Abhi jaizay ke liye koi tajweez nahi. Ek file muntakhib karein aur app se usay parhne ke liye kahein.",
        "حالے جائزے لئی کوئی تجویز نئیں۔ اک فائل چنو تے ایپ نوں اوہ پڑھن لئی آکھو۔",
        "There are no suggestions to review yet. Select a file and ask the app to read it.",
    ),
    "complaint": (
        "پہلے اپنا ریکارڈ اور ثبوت دیکھیں، پھر شکایت کا مسودہ تیار کریں اور اس کا جائزہ لیں۔",
        "Pehle apna record aur saboot dekhein, phir shikayat ka maswada tayyar karein aur us ka jaiza lein.",
        "پہلاں اپنا ریکارڈ تے ثبوت ویکھو، فیر شکایت دا مسودہ تیار کرو تے اوہدا جائزہ لو۔",
        "Review your records and evidence, then prepare and check a complaint draft.",
    ),
    "investigate": ("ریکارڈ دیکھیں", "Record dekhein", "ریکارڈ ویکھو", "Review records"),
    "generate": ("مسودہ بنائیں", "Musawada banayein", "مسودہ بناؤ", "Prepare draft"),
    "review": ("مسودہ دیکھیں", "Musawada dekhein", "مسودہ ویکھو", "Review draft"),
    "tracking": (
        "یہ آپ کی شکایات اور مقدمات کے بارے میں درج تازہ معلومات ہیں۔",
        "Yeh aap ki shikayaat aur muqadmaat ke bare mein darj taaza maloomat hain.",
        "ایہہ تہاڈیاں شکایتاں تے کیساں بارے درج نویں معلومات نیں۔",
        "Here are the recorded updates for your complaints and cases.",
    ),
    "tracking_empty": (
        "آپ کی کوئی شکایت یا مقدمہ یہاں درج نہیں ہے۔",
        "Aap ki koi shikayat ya muqadma yahan darj nahi hai.",
        "تہاڈی کوئی شکایت یا کوئی کیس ایتھے درج نئیں۔",
        "You have no complaints or cases recorded here.",
    ),
    "referrals": (
        "یہ مدد کے لیے تصدیق شدہ رابطے ہیں۔ رابطہ کرنے سے پہلے دیکھیں کہ آپ کا معاملہ کون سا ادارہ دیکھتا ہے۔",
        "Yeh madad ke liye tasdeeq shuda rabtay hain. Rabta karne "
        "se pehle dekhein ke aap ka maamla kaun sa idara dekhta hai.",
        "ایہہ مدد لئی تصدیق شدہ رابطے نیں۔ رابطہ کرن توں پہلاں ویکھو کہ تہاڈا معاملہ کیہڑا ادارہ ویکھدا اے۔",
        "These are verified referrals. Check which organisation handles your issue before contacting it.",
    ),
    "referrals_empty": (
        "اس معاملے کے لیے کوئی تصدیق شدہ رابطہ نہیں ملا۔ قریبی قانونی مدد کے مرکز سے رہنمائی لیں۔",
        "Is maamlay ke liye koi tasdeeq shuda rabta nahi mila. Qareebi qanooni madad ke markaz se rehnumai lein.",
        "ایس معاملے لئی کوئی تصدیق شدہ رابطہ نئیں لبھا۔ نیڑے دے قانونی مدد دے مرکز توں رہنمائی لو۔",
        "I couldn’t find a verified referral. Ask a local legal aid service for guidance.",
    ),
    "navigation": (
        "وہاں جانے کا طریقہ طے کرنے سے پہلے دفتر کا تصدیق شدہ پتہ دیکھیں۔",
        "Wahan janay ka tareeqa tay karne se pehle daftar ka tasdeeq shuda pata dekhein.",
        "اوتھے جان دا طریقہ طے کرن توں پہلاں دفتر دا تصدیق شدہ پتہ ویکھو۔",
        "Check the verified office address before deciding how to travel there.",
    ),
}


_JURISDICTIONS = {
    Jurisdiction.FEDERAL: ("وفاق", "Wifaq", "وفاق", "Federal"),
    Jurisdiction.PUNJAB: ("پنجاب", "Punjab", "پنجاب", "Punjab"),
    Jurisdiction.SINDH: ("سندھ", "Sindh", "سندھ", "Sindh"),
    Jurisdiction.KHYBER_PAKHTUNKHWA: ("خیبر پختونخوا", "Khyber Pakhtunkhwa", "خیبر پختونخوا", "Khyber Pakhtunkhwa"),
    Jurisdiction.BALOCHISTAN: ("بلوچستان", "Balochistan", "بلوچستان", "Balochistan"),
    Jurisdiction.ISLAMABAD: ("اسلام آباد", "Islamabad", "اسلام آباد", "Islamabad"),
    Jurisdiction.GILGIT_BALTISTAN: ("گلگت بلتستان", "Gilgit-Baltistan", "گلگت بلتستان", "Gilgit-Baltistan"),
    Jurisdiction.AZAD_KASHMIR: ("آزاد کشمیر", "Azad Kashmir", "آزاد کشمیر", "Azad Kashmir"),
}

_TOPICS = {
    LegalTopic.MINIMUM_WAGE: ("کم از کم اجرت", "Kam az kam ujrat", "گھٹ توں گھٹ مزدوری", "Minimum wage"),
    LegalTopic.WORKING_HOURS: ("کام کے اوقات", "Kaam ke auqat", "کم دے گھنٹے", "Working hours"),
    LegalTopic.OVERTIME: ("اوور ٹائم", "Overtime", "اوور ٹائم", "Overtime"),
    LegalTopic.WAGE_PAYMENT: ("اجرت کی ادائیگی", "Ujrat ki adaigi", "مزدوری دی ادائیگی", "Wage payment"),
    LegalTopic.DEDUCTIONS: ("اجرت میں کٹوتی", "Ujrat mein katoti", "مزدوری وچ کٹوتی", "Pay deductions"),
    LegalTopic.EMPLOYMENT_CONDITIONS: (
        "ملازمت کی شرائط",
        "Mulazmat ki sharait",
        "نوکری دیاں شرطاں",
        "Employment terms",
    ),
    LegalTopic.TERMINATION: ("ملازمت کا خاتمہ", "Mulazmat ka khatma", "نوکری دا خاتمہ", "Termination"),
    LegalTopic.HEALTH_SAFETY: (
        "کام پر صحت اور حفاظت",
        "Kaam par sehat aur hifazat",
        "کم والی تھاں تے صحت تے حفاظت",
        "Workplace health and safety",
    ),
    LegalTopic.LEAVE: ("چھٹی", "Chhutti", "چھٹی", "Leave"),
    LegalTopic.HARASSMENT: ("ہراسانی", "Harasani", "ہراسانی", "Harassment"),
    LegalTopic.FORCED_LABOUR: ("جبری مشقت", "Jabri mashaqqat", "جبری مزدوری", "Forced labour"),
    LegalTopic.CHILD_LABOUR: ("بچوں سے مزدوری", "Bachon se mazdoori", "بچیاں توں مزدوری کروانا", "Child labour"),
    LegalTopic.DOMESTIC_WORK: ("گھریلو کام", "Gharelu kaam", "گھریلو کم", "Domestic work"),
    LegalTopic.COMPLAINT_PROCEDURE: ("شکایت کا طریقہ", "Shikayat ka tareeqa", "شکایت دا طریقہ", "Complaint procedure"),
}


def jurisdiction_text(locale: Locale, jurisdiction: Jurisdiction) -> str:
    return pick(_JURISDICTIONS[jurisdiction], locale)


def topic_text(locale: Locale, topic: LegalTopic) -> str:
    return pick(_TOPICS[topic], locale)


def matches_reply_script(locale: str, text: str) -> bool:
    script = "ARABIC " if locale in {"ur", "pa"} else "LATIN "
    letters = [char for char in text if char.isalpha()]
    return bool(letters) and all(unicodedata.name(char, "").startswith(script) for char in letters)


def rights_text(locale: Locale, key: str, **values: str) -> str:
    return pick(_COPY[key], locale).format(**values)
