"""Worker-facing copy for the Personal Assistant: onboarding, greetings, tour.

Every entry is (ur, ur-roman, pa, en) — the order of localization.LOCALE_KEYS. Punjabi is Pakistani Punjabi in
Shahmukhi. Short sentences, one question at a time, for low-literacy users. The assistant persona is male: Urdu/Punjabi
first-person verbs use masculine forms ("پوچھوں گا").
Native-speaker review is still required before launch.
"""

from __future__ import annotations

from haqmera.core.localization import LOCALE_KEYS, Locale
from haqmera.schemas.assistant import AssistantVoice

T = tuple[str, str, str, str]

QUESTIONS: dict[str, T] = {
    "language": (
        "السلام علیکم! میں حق میرا ہوں۔ آپ کون سی زبان استعمال کرنا پسند کریں گے؟ اردو، پنجابی یا انگریزی؟",
        "Assalam-o-Alaikum! Main HaqMera hoon. Aap kaun si zaban istemal karna pasand karein ge? Urdu, Punjabi ya English?",
        "السلام علیکم! میں حق میرا آں۔ تسی کیہڑی بولی ورتنا پسند کرو گے؟ اردو، پنجابی یا انگریزی؟",
        "Assalam-o-Alaikum! I am HaqMera. Which language would you like to use: Urdu, Punjabi or English?",
    ),
    "name": (
        "آپ کا نام کیا ہے؟",
        "Aap ka naam kya hai?",
        "تہاڈا ناں کی اے؟",
        "What is your name?",
    ),
    "occupation": (
        "آپ کیا کام کرتے ہیں؟",
        "Aap kya kaam karte hain?",
        "تسی کی کم کردے او؟",
        "What work do you do?",
    ),
    "province": (
        "آپ کس صوبے یا علاقے میں کام کرتے ہیں؟",
        "Aap kis soobay ya ilaqay mein kaam karte hain?",
        "تسی کیہڑے صوبے یا علاقے وچ کم کردے او؟",
        "Which province or region do you work in?",
    ),
    "district": (
        "کس ضلع یا شہر میں؟",
        "Kis zilay ya shehar mein?",
        "کیہڑے ضلعے یا شہر وچ؟",
        "Which district or city?",
    ),
    "employment_type": (
        "ان میں سے کون سا انتخاب آپ کے کام یا اجرت کے مطابق ہے؟ دیہاڑی، ہفتہ وار اجرت، ماہانہ تنخواہ، ٹھیکیدار کے ذریعے، فی نگ یا گھریلو کام؟",
        "In mein se kaun sa intikhab aap ke kaam ya ujrat ke mutabiq hai? Dihari, hafta-war ujrat, mahana tankhwah, thekedar ke zariye, fi nag ya gharelu kaam?",
        "ایہناں وچوں کیہڑی گل تہاڈے کم یا مزدوری اُتے لاگو ہوندی اے؟ دیہاڑی، ہفتہ وار مزدوری، مہینے دی تنخواہ، ٹھیکیدار راہیں، فی نگ یا گھر دا کم؟",
        "Which option best describes your work or how you’re paid? Daily wage, weekly wage, monthly salary, through a contractor, per piece or domestic work?",
    ),
    "start_date": (
        "آپ نے یہ کام کب شروع کیا؟ مثلاً دو سال پہلے یا جنوری 2025 میں۔",
        "Aap ne yeh kaam kab shuru kiya? Maslan do saal pehle ya January 2025 mein.",
        "تسی ایہہ کم کدوں شروع کیتا؟ مثلاً دو سال پہلاں یا جنوری 2025 وچ۔",
        "When did you start this job? For example, two years ago or in January 2025.",
    ),
    "wage": (
        "آپ کی طے شدہ اجرت کتنی ہے؟ مثلاً روزانہ 1,200 روپے یا ماہانہ 35,000 روپے۔",
        "Aap ki tay shuda ujrat kitni hai? Maslan rozana 1,200 rupay ya mahana 35,000 rupay.",
        "تہاڈی طے شدہ مزدوری کنی اے؟ مثلاً روز دے 1,200 روپے یا مہینے دے 35,000 روپے۔",
        "What is your agreed pay? For example, Rs 1,200 per day or Rs 35,000 per month.",
    ),
    "hours": (
        "آپ روزانہ کتنے گھنٹے کام کرتے ہیں؟",
        "Aap rozana kitne ghantay kaam karte hain?",
        "تسی روز کنے گھنٹے کم کردے او؟",
        "How many hours do you work each day?",
    ),
    "payment_schedule": (
        "آپ کو پیسے کب ملتے ہیں؟ روزانہ، ہر ہفتے، ہر پندرہ دن بعد یا ہر مہینے؟",
        "Aap ko paise kab milte hain? Rozana, har haftay, har pandrah din baad ya har mahinay?",
        "تہانوں پیسے کدوں ملدے نیں؟ روز، ہر ہفتے، ہر پندرہ دن بعد یا ہر مہینے؟",
        "When are you paid? Daily, weekly, every fifteen days or monthly?",
    ),
    "weekly_holidays": (
        "ہفتے میں کس دن چھٹی ہوتی ہے؟ اگر کوئی چھٹی نہیں تو 'کوئی نہیں' کہیں۔",
        "Haftay mein kis din chutti hoti hai? Agar koi chutti nahi to 'koi nahi' kahein.",
        "ہفتے وچ کیہڑے دن چھٹی ہوندی اے؟ جے کوئی چھٹی نئیں تے 'کوئی نئیں' آکھو۔",
        "Which day of the week is your day off? If none, say 'none'.",
    ),
    "employer": (
        "آپ اپنے آجر یا کمپنی کا نام بتا سکتے ہیں۔ چاہیں تو یہ سوال چھوڑ دیں۔",
        "Aap apne aajir ya company ka naam bata sakte hain. Chahein to yeh sawal chhor dein.",
        "تسی کم دین والے یا کمپنی دا ناں دس سکدے او۔ چاہو تے ایہہ سوال چھڈ دیو۔",
        "You can tell me the name of your employer or company, or skip this question.",
    ),
    "review": (
        "کیا یہ سب درست ہے؟ اگر ہاں، تو 'جی ہاں' کہیں، ہم آپ کی پروفائل اور کام کی تفصیل محفوظ کر لیں گے۔ اگر کچھ بدلنا ہے تو بتائیں کیا بدلنا ہے۔",
        "Kya yeh sab durust hai? Agar haan, to 'ji haan' kahein, hum aap ki profile aur kaam ki tafseel mehfooz kar lein ge. Agar kuch badalna hai to batayein kya badalna hai.",
        "کی ایہہ سب ٹھیک اے؟ جے ہاں، تے 'جی ہاں' آکھو، اسی تہاڈی پروفائل تے کم دی تفصیل سانبھ لواں گے۔ جے کجھ بدلنا اے تے دسو کی بدلنا اے۔",
        "Is everything correct? If so, say 'yes' and we'll save your profile and work details. If something needs changing, tell me what.",
    ),
    "completed": (
        "شکریہ! آپ کی معلومات محفوظ ہو گئیں۔ اب آپ ہر روز اپنی اجرت درج کر سکتے ہیں۔",
        "Shukriya! Aap ki maloomat mehfooz ho gayin. Ab aap har roz apni ujrat darj kar sakte hain.",
        "شکریہ! تہاڈی معلومات سانبھ لئیاں گئیاں نیں۔ ہن تسی روز اپنی مزدوری درج کر سکدے او۔",
        "Thank you! Your details are saved. You can now record your pay each day.",
    ),
}

ACKNOWLEDGEMENTS: dict[str, T] = {
    "language": (
        "جی، اب ہم {value} میں بات کریں گے۔",
        "Ji, ab hum {value} mein baat karein ge.",
        "جی، ہن اسی {value} وچ گل کراں گے۔",
        "Sure, we'll speak in {value}.",
    ),
    "name": (
        "جی، {value}۔ آپ کا نام ہم نے درج کر لیا ہے۔",
        "Ji, {value}. Aap ka naam hum ne darj kar liya hai.",
        "جی، {value}۔ تہاڈا ناں درج ہو گیا اے۔",
        "Thank you, {value}. I've noted your name.",
    ),
    "occupation": (
        "جی، آپ نے اپنا کام {value} بتایا ہے۔",
        "Ji, aap ne apna kaam {value} bataya hai.",
        "جی، تسی اپنا کم {value} دسیا اے۔",
        "Got it. I've noted your occupation as {value}.",
    ),
    "work_location": (
        "جی، آپ {value} میں کام کرتے ہیں۔",
        "Ji, aap {value} mein kaam karte hain.",
        "جی، تسی {value} وچ کم کردے او۔",
        "Got it. You work in {value}.",
    ),
    "province_and_district": (
        "جی، آپ {district}، {value} میں کام کرتے ہیں۔",
        "Ji, aap {district}, {value} mein kaam karte hain.",
        "جی، تسی {district}، {value} وچ کم کردے او۔",
        "Got it. You work in {district}, {value}.",
    ),
    "employment_type": (
        "جی، آپ نے {value} بتایا ہے۔",
        "Ji, aap ne {value} bataya hai.",
        "جی، تسی {value} دسیا اے۔",
        "Got it. I've noted {value} for your work arrangement.",
    ),
    "start_date": (
        "جی، آپ نے یہ کام {value} کو شروع کیا۔",
        "Ji, aap ne yeh kaam {value} ko shuru kiya.",
        "جی، تسی ایہہ کم {value} نوں شروع کیتا۔",
        "Got it. You started this job on {value}.",
    ),
    "approximate_start_date": (
        "جی، آپ نے یہ کام {value} کے آس پاس شروع کیا۔",
        "Ji, aap ne yeh kaam {value} ke aas paas shuru kiya.",
        "جی، تسی ایہہ کم {value} دے نیڑے شروع کیتا۔",
        "Got it. You started this job around {value}.",
    ),
    "wage": (
        "جی، آپ کی طے شدہ اجرت {period} {amount} روپے ہے۔",
        "Ji, aap ki tay shuda ujrat {period} {amount} rupay hai.",
        "جی، تہاڈی طے شدہ مزدوری {period} {amount} روپے اے۔",
        "Got it. Your agreed pay is Rs {amount} {period}.",
    ),
    "hours": (
        "جی، آپ روزانہ {value} گھنٹے کام کرتے ہیں۔",
        "Ji, aap rozana {value} ghantay kaam karte hain.",
        "جی، تسی روز {value} گھنٹے کم کردے او۔",
        "Got it. You work {value} hours a day.",
    ),
    "payment_schedule": (
        "جی، آپ کو {value} پیسے ملتے ہیں۔",
        "Ji, aap ko {value} paise milte hain.",
        "جی، تہانوں {value} پیسے ملدے نیں۔",
        "Got it. You get paid {value}.",
    ),
    "weekly_holidays": (
        "جی، ہفتے کی چھٹی {value} کو ہوتی ہے۔",
        "Ji, haftay ki chutti {value} ko hoti hai.",
        "جی، ہفتے دی چھٹی {value} نوں ہوندی اے۔",
        "Got it. Your days off are {value}.",
    ),
    "no_weekly_holidays": (
        "جی، آپ کی ہفتے میں کوئی چھٹی نہیں ہوتی۔",
        "Ji, aap ki haftay mein koi chutti nahi hoti.",
        "جی، تہاڈی ہفتے وچ کوئی چھٹی نئیں ہوندی۔",
        "Got it. You don't have a weekly day off.",
    ),
    "employer": (
        "جی، آپ {value} کے لیے کام کرتے ہیں۔",
        "Ji, aap {value} ke liye kaam karte hain.",
        "جی، تسی {value} لئی کم کردے او۔",
        "Got it. You work for {value}.",
    ),
    "skipped": (
        "ٹھیک ہے، یہ سوال چھوڑ دیا۔",
        "Theek hai, yeh sawal chhor diya.",
        "ٹھیک اے، ایہہ سوال چھڈ دِتا اے۔",
        "All right, we'll skip this question.",
    ),
    "completed": (
        "جی، {name}۔ آپ کی پروفائل مکمل ہو گئی ہے۔",
        "Ji, {name}. Aap ki profile mukammal ho gayi hai.",
        "جی، {name}۔ تہاڈا پروفائل پورا ہو گیا اے۔",
        "{name}, your profile is all set.",
    ),
    "completed_without_name": (
        "جی، آپ کی پروفائل مکمل ہو گئی ہے۔",
        "Ji, aap ki profile mukammal ho gayi hai.",
        "جی، تہاڈا پروفائل پورا ہو گیا اے۔",
        "Your profile is all set.",
    ),
}

ERRORS: dict[str, T] = {
    "voice_unclear": (
        "معاف کیجیے، آواز صاف نہیں آئی۔ براہ کرم دوبارہ بتائیں۔",
        "Maaf kijiye, awaaz saaf nahi aayi. Dobara batayein.",
        "معاف کرنا، آواز صاف نئیں آئی۔ مہربانی کر کے فیر دسو۔",
        "Sorry, I couldn't hear you clearly. Please try again.",
    ),
    "voice_cannot_skip": (
        "جی، یہ جواب ضروری ہے۔ براہ کرم بتائیے۔",
        "Ji, yeh jawab zaroori hai. Barah-e-karam batayein.",
        "جی، ایہہ جواب ضروری اے۔ مہربانی کر کے دسو۔",
        "Please answer this question so we can continue.",
    ),
    "voice_unavailable": (
        "جی، آواز کی سہولت ابھی دستیاب نہیں۔ تھوڑی دیر بعد دوبارہ کوشش کریں۔",
        "Ji, awaaz ki sahulat abhi dastiyab nahi. Thori dair baad dobara koshish karein.",
        "جی، آواز دی سہولت ہن نئیں چل رہی۔ تھوڑی دیر پچھوں فیر کوشش کرو۔",
        "Voice input is temporarily unavailable. Please try again shortly.",
    ),
    "not_understood": (
        "معاف کیجیے، میں سمجھ نہیں سکا۔ دوبارہ بتائیں۔",
        "Maaf kijiye, main samajh nahi saka. Dobara batayein.",
        "معاف کرنا، میں سمجھ نئیں سکیا۔ فیر دسو۔",
        "Sorry, I didn't understand. Please tell me again.",
    ),
    "no_numbers_in_name": (
        "نام میں نمبر نہ لکھیں۔ صرف نام بتائیں۔",
        "Naam mein number na likhein. Sirf naam batayein.",
        "ناں وچ نمبر نہ لکھو۔ صرف ناں دسو۔",
        "Please enter your name without numbers.",
    ),
    "no_phone_or_id": (
        "فون نمبر یا قومی شناختی کارڈ نمبر نہ بتائیں۔ ان کی ضرورت نہیں ہے۔",
        "Phone number ya qaumi shanakhti card number na batayein. In ki zaroorat nahi hai.",
        "فون نمبر یا قومی شناختی کارڈ نمبر نہ دسو۔ ایہناں دی لوڑ نئیں۔",
        "Please don't share phone or CNIC numbers — they are not needed.",
    ),
    "wage_period": (
        "یہ رقم روزانہ، ہفتہ وار یا ماہانہ ہے؟",
        "Yeh raqam rozana, hafta-war ya mahana hai?",
        "ایہہ رقم روز دی اے، ہفتے دی یا مہینے دی؟",
        "Is that amount per day, per week or per month?",
    ),
    "cannot_skip": (
        "اس سوال کا جواب دینا ضروری ہے۔",
        "Is sawal ka jawab dena zaroori hai.",
        "ایس سوال دا جواب دینا ضروری اے۔",
        "You must answer this question.",
    ),
    "future_date": (
        "یہ تاریخ مستقبل کی ہے۔ بتائیں آپ نے کام کب شروع کیا تھا۔",
        "Yeh tareekh mustaqbil ki hai. Batayein aap ne kaam kab shuru kiya tha.",
        "ایہہ تاریخ ہجے آئی نئیں۔ دسو تسی کم کدوں شروع کیتا سی۔",
        "That date is in the future. Tell me when you started.",
    ),
    "consent_needed": (
        "یہ معلومات محفوظ کرنے کے لیے آپ کی اجازت چاہیے۔",
        "Yeh maloomat mehfooz karne ke liye aap ki ijazat chahiye.",
        "ایہہ معلومات سانبھن لئی تہاڈی اجازت چاہیدی اے۔",
        "I need your permission to save these details.",
    ),
}

VOICE_ACKNOWLEDGEMENTS: dict[str, T] = {
    "correction": (
        "جی، آئیں {label} دوبارہ درج کرتے ہیں۔",
        "Ji, aaiye {label} dobara darj karte hain.",
        "جی، آؤ {label} فیر درج کریے۔",
        "Sure, let's go over your {label} again.",
    ),
    "choose_correction": (
        "جی، بتائیے کیا بدلنا ہے۔",
        "Ji, batayein kya badalna hai.",
        "جی، دسو کی بدلنا اے۔",
        "Sure, tell me what you'd like to change.",
    ),
    "skipped": (
        "جی، یہ سوال چھوڑ دیا۔",
        "Ji, yeh sawal chhor diya.",
        "جی، ایہہ سوال چھڈ دِتا اے۔",
        "Okay, we'll skip that.",
    ),
}

VOICE_REVIEW_FIELD: dict[str, T] = {
    "field": ("{label}، {value}۔", "{label}, {value}.", "{label}، {value}۔", "{label}, {value}."),
}
VOICE_REVIEW_WAGE: dict[str, T] = {
    "wage": ("{period} {amount} روپے", "{period} {amount} rupay", "{period} {amount} روپے", "{amount} rupees {period}"),
}

GREETING: dict[str, T] = {
    "hello_name": (
        "السلام علیکم {name}!",
        "Assalam-o-Alaikum {name}!",
        "السلام علیکم {name}!",
        "Assalam-o-Alaikum, {name}!",
    ),
    "hello": ("السلام علیکم!", "Assalam-o-Alaikum!", "السلام علیکم!", "Assalam-o-Alaikum!"),
    "today_recorded": (
        "آج کی درج اجرت {amount} روپے ہے۔",
        "Aaj ki darj ujrat {amount} rupay hai.",
        "اج دی درج مزدوری {amount} روپے اے۔",
        "Today's recorded pay is Rs {amount}.",
    ),
    "today_missing": (
        "آج کی کوئی ادائیگی ابھی درج نہیں ہوئی۔",
        "Aaj ki koi adaigi abhi darj nahi hui.",
        "اج دی کوئی ادائیگی حالے درج نئیں ہوئی۔",
        "No payments have been recorded for today yet.",
    ),
    "month_total": (
        "اس مہینے آپ نے {amount} روپے کمائے ہیں۔",
        "Is mahine aap ne {amount} rupay kamaye hain.",
        "ایس مہینے تسی {amount} روپے کمائے نیں۔",
        "This month you have earned Rs {amount}.",
    ),
    "month_none": (
        "اس مہینے کی کوئی ادائیگی ابھی درج نہیں۔",
        "Is mahine ki koi adaigi abhi darj nahi.",
        "ایس مہینے دی کوئی ادائیگی حالے نئیں لکھی۔",
        "No payments are recorded for this month yet.",
    ),
    "shortfall": (
        "اس مہینے آپ کو طے شدہ اجرت سے {amount} روپے کم ملے۔",
        "Is mahinay aap ko tay shuda ujrat se {amount} rupay kam milay.",
        "ایس مہینے تہانوں طے کیتی مزدوری توں {amount} روپے گھٹ ملے نیں۔",
        "You received Rs {amount} less than the agreed pay this month.",
    ),
    "pending": (
        "آپ کی تصدیق کی منتظر تبدیلیوں کی تعداد: {count}۔",
        "Aap ki tasdeeq ki muntazir tabdeeliyon ki tadaad: {count}.",
        "تہاڈی تصدیق دی اڈیک وچ پئیاں تبدیلیاں دی گنتی: {count}۔",
        "Changes awaiting your confirmation: {count}.",
    ),
    "invite": (
        "کیا میں کسی اور بات میں آپ کی مدد کر سکتا ہوں؟",
        "Kya main kisi aur baat mein aap ki madad kar sakta hoon?",
        "کی میں کسے ہور گل وچ تہاڈی مدد کر سکدا آں؟",
        "Is there anything else I can help you with?",
    ),
    "tap_to_hear": (
        "اپنا خلاصہ سننے کے لیے دبائیں",
        "Apna khulasa sunne ke liye dabayein",
        "اپنا خلاصہ سنن لئی دباؤ",
        "Tap to hear your summary",
    ),
}

ACTION_LABELS: dict[str, T] = {
    "record_wage": (
        "آج ملی اجرت درج کریں",
        "Aaj mili ujrat darj karein",
        "اج ملی مزدوری لکھو",
        "Record pay received today",
    ),
    "wage_check": (
        "اپنی اجرت کا حساب دیکھیں",
        "Apni ujrat ka hisaab dekhein",
        "اپنی مزدوری دا حساب ویکھو",
        "Check my pay",
    ),
    "review_pending": (
        "زیرِ التوا تبدیلیاں دیکھیں",
        "Zer-e-iltiwa tabdeeliyan dekhein",
        "باقی پئیاں تبدیلیاں ویکھو",
        "Review pending changes",
    ),
    "open_tour": ("ایپ کا تعارف", "App ka taaruf", "ایپ دا تعارف", "App tour"),
    "open_onboarding": (
        "اپنا پروفائل مکمل کریں",
        "Apna profile mukammal karein",
        "اپنا پروفائل پورا کرو",
        "Complete your profile",
    ),
    "speak": ("بولیں", "Bolein", "بولو", "Speak"),
    "wage_history": ("پچھلی ادائیگیاں", "Pichli adaigiyan", "پچھلیاں ادائیگیاں", "Past payments"),
    "rights": ("اپنے حقوق", "Apne huqooq", "اپنے حق", "My rights"),
    "complaint": ("شکایت", "Shikayat", "شکایت", "Complaint"),
    "help_centres": ("قریب میں مدد تلاش کریں", "Qareeb mein madad talash karein", "نیڑے مدد لبھو", "Find help nearby"),
    "records": ("میرا ریکارڈ", "Mera record", "میرا ریکارڈ", "My records"),
}

TOUR: list[tuple[str, str | None, T, T]] = [
    (
        "what",
        None,
        ("حق میرا کی سہولتیں", "HaqMera ki sahulatein", "حق میرا دیاں سہولتاں", "What HaqMera does"),
        (
            "حق میرا آپ کی اجرت کا حساب رکھنے اور یہ دیکھنے میں مدد کرتی ہے کہ طے شدہ رقم پوری ملی یا نہیں۔",
            "HaqMera aap ki ujrat ka hisaab rakhne aur yeh dekhne mein madad karti hai ke tay shuda raqam poori mili ya nahi.",
            "حق میرا تہاڈی مزدوری دا حساب رکھن تے ایہہ ویکھن وچ مدد کردی اے کہ طے کیتی رقم پوری ملی یا نئیں۔",
            "HaqMera helps you keep track of your pay and check whether you received the full agreed amount.",
        ),
    ),
    (
        "speak",
        "speak",
        ("مجھ سے بات کیسے کریں", "Mujh se baat kaise karein", "میرے نال گل کیویں کرو", "How to talk to me"),
        (
            "مائیک کا بٹن دبائیں اور اپنی زبان میں بولیں۔ آپ لکھ بھی سکتے ہیں۔",
            "Mic ka button dabayein aur apni zaban mein bolein. Aap likh bhi sakte hain.",
            "مائیک دا بٹن دباؤ تے اپنی بولی وچ بولو۔ تسی لکھ وی سکدے او۔",
            "Press the microphone button and speak in your language. You can also type.",
        ),
    ),
    (
        "record",
        "record_wage",
        ("اجرت درج کرنا", "Ujrat darj karna", "مزدوری درج کرنا", "Recording your pay"),
        (
            "کہیں، ”آج مجھے آٹھ سو روپے ملے۔“ کچھ بھی محفوظ کرنے سے پہلے میں آپ سے ضرور پوچھوں گا۔",
            "Kahein, “Aaj mujhe aath sau rupay milay.” Kuch bhi mehfooz karne se pehle main aap se zaroor poochunga.",
            "آکھو، ”اج مینوں اٹھ سو روپے ملے۔“ کجھ وی سانبھن توں پہلاں میں تہاڈے توں ضرور پچھاں گا۔",
            "Say, “I got eight hundred rupees today.” I’ll always ask before saving anything.",
        ),
    ),
    (
        "rights",
        "rights",
        ("اپنے حقوق جانیں", "Apne huqooq janein", "اپنے حق جانو", "Knowing your rights"),
        (
            "اپنے حقوق کے بارے میں سوال پوچھیں۔ جہاں تصدیق شدہ حوالہ ملے گا، وہ بھی دکھایا جائے گا۔",
            "Apne huqooq ke baray mein sawaal poochhein. Jahan tasdeeq shuda hawala milay, woh bhi dikhaya jayega.",
            "اپنے حقاں بارے پچھو۔ جتھے تصدیق شدہ حوالہ لبھے، اوہ وی وکھایا جائے گا۔",
            "Ask about your rights. When a verified source is available, you can see it with the answer.",
        ),
    ),
    (
        "complaint",
        "complaint",
        ("شکایت تیار کرنا", "Shikayat tayyar karna", "شکایت تیار کرنا", "Preparing a complaint"),
        (
            "اپنے ریکارڈ سے شکایت کا مسودہ تیار کریں۔ اسے پڑھیں اور خود فیصلہ کریں کہ شکایت جمع کرنی ہے یا نہیں۔",
            "Apne record se shikayat ka musawada tayyar karein. Isay parhein aur khud faisla karein ke shikayat jama karni hai ya nahi.",
            "اپنے ریکارڈ توں شکایت دا مسودہ تیار کرو۔ اوہنوں پڑھو تے آپ فیصلہ کرو کہ شکایت جمع کرانی اے یا نئیں۔",
            "Prepare a complaint draft from your records. Review it and decide whether to submit it yourself.",
        ),
    ),
    (
        "help",
        "help_centres",
        ("قریب میں مدد تلاش کرنا", "Qareeb mein madad talash karna", "نیڑے مدد لبھنا", "Finding help nearby"),
        (
            "قریب میں مزدوروں کی مدد کے لیے دفتر تلاش کریں اور دستیاب ہو تو اس کا راستہ دیکھیں۔",
            "Qareeb mein mazdooron ki madad ke liye daftar talash karein aur dastiyab ho to us ka rasta dekhein.",
            "مزدوراں دی مدد لئی نیڑے دا دفتر لبھو تے جے رستہ ملے تے اوہ وی ویکھو۔",
            "Find a nearby worker support office and see directions where available.",
        ),
    ),
    (
        "records",
        "records",
        ("آپ کا ریکارڈ", "Aap ka record", "تہاڈا ریکارڈ", "Your records"),
        (
            "اپنا پورا ریکارڈ 'میرا ریکارڈ' میں دیکھیں۔ آپ اسے ڈاؤن لوڈ یا مٹا بھی سکتے ہیں۔",
            "Apna poora record 'Mera record' mein dekhein. Aap isay download ya mita bhi sakte hain.",
            "اپنا سارا ریکارڈ 'میرا ریکارڈ' وچ ویکھو۔ تسی ایہنوں ڈاؤن لوڈ یا مٹا وی سکدے او۔",
            "See all your records under 'My records'. You can also download or delete them.",
        ),
    ),
]
TOUR_VERSION = "2026-12-02.1"

# Option labels for choice questions: value -> (ur, ur-roman, pa, en)
OPTIONS: dict[str, dict[str, T]] = {
    "language": {
        "ur": ("اردو", "Urdu", "اردو", "Urdu"),
        "pa": ("پنجابی", "Punjabi", "پنجابی", "Punjabi"),
        "en": ("انگریزی", "English", "انگریزی", "English"),
    },
    "province": {
        "punjab": ("پنجاب", "Punjab", "پنجاب", "Punjab"),
        "sindh": ("سندھ", "Sindh", "سندھ", "Sindh"),
        "khyber_pakhtunkhwa": ("خیبر پختونخوا", "Khyber Pakhtunkhwa", "خیبر پختونخوا", "Khyber Pakhtunkhwa"),
        "balochistan": ("بلوچستان", "Balochistan", "بلوچستان", "Balochistan"),
        "islamabad_capital_territory": (
            "اسلام آباد (وفاقی علاقہ)",
            "Islamabad (wafaqi ilaqa)",
            "اسلام آباد (وفاقی علاقہ)",
            "Islamabad Capital Territory",
        ),
        "gilgit_baltistan": ("گلگت بلتستان", "Gilgit-Baltistan", "گلگت بلتستان", "Gilgit-Baltistan"),
        "azad_jammu_kashmir": (
            "آزاد جموں و کشمیر",
            "Azad Jammu o Kashmir",
            "آزاد جموں تے کشمیر",
            "Azad Jammu & Kashmir",
        ),
    },
    "employment_type": {
        "daily_wage": ("دیہاڑی", "Dihari", "دیہاڑی", "Daily wage"),
        "weekly_wage": ("ہفتہ وار اجرت", "Hafta-war ujrat", "ہفتہ وار مزدوری", "Weekly wage"),
        "monthly_salary": ("ماہانہ تنخواہ", "Mahana tankhwah", "مہینے دی تنخواہ", "Monthly salary"),
        "contract": ("ٹھیکیدار کے ذریعے", "Thekedar ke zariye", "ٹھیکیدار راہیں", "Through a contractor"),
        "piece_rate": ("فی نگ", "Fi nag", "فی نگ", "Per piece"),
        "domestic_work": ("گھریلو کام", "Gharelu kaam", "گھر دا کم", "Domestic work"),
    },
    "wage_period": {
        "daily": ("روزانہ", "Rozana", "روز", "Per day"),
        "weekly": ("ہفتہ وار", "Hafta-war", "فی ہفتہ", "Per week"),
        "monthly": ("ماہانہ", "Mahana", "فی مہینہ", "Per month"),
    },
    "payment_schedule": {
        "daily": ("روزانہ", "Rozana", "روز", "Daily"),
        "weekly": ("ہر ہفتے", "Har haftay", "ہر ہفتے", "Weekly"),
        "fortnightly": ("ہر پندرہ دن بعد", "Har pandrah din baad", "ہر پندرہ دن بعد", "Every 15 days"),
        "monthly": ("ہر مہینے", "Har mahinay", "ہر مہینے", "Monthly"),
    },
    "weekday": {
        "monday": ("پیر", "Peer", "سوموار", "Monday"),
        "tuesday": ("منگل", "Mangal", "منگل", "Tuesday"),
        "wednesday": ("بدھ", "Budh", "بدھ", "Wednesday"),
        "thursday": ("جمعرات", "Jumeraat", "جمعرات", "Thursday"),
        "friday": ("جمعہ", "Jumma", "جمعہ", "Friday"),
        "saturday": ("ہفتہ", "Hafta", "چھنچھر", "Saturday"),
        "sunday": ("اتوار", "Itwaar", "ایتوار", "Sunday"),
        "none": ("کوئی چھٹی نہیں", "Koi chutti nahi", "کوئی چھٹی نئیں", "No day off"),
    },
    "occupation": {
        "construction_mason": ("راج مستری", "Raj mistri", "راج مستری", "Mason"),
        "construction_labourer": ("تعمیراتی مزدور", "Tameerati mazdoor", "اُساری دا مزدور", "Construction labourer"),
        "domestic_worker": ("گھریلو ملازم", "Gharelu mulazim", "گھر دا ملازم", "Domestic worker"),
        "factory_worker": ("فیکٹری ورکر", "Factory worker", "فیکٹری ورکر", "Factory worker"),
        "brick_kiln_worker": ("بھٹہ مزدور", "Bhatta mazdoor", "بھٹہ مزدور", "Brick kiln worker"),
        "farm_worker": ("کھیت مزدور", "Khet mazdoor", "کھیت مزدور", "Farm worker"),
        "driver": ("ڈرائیور", "Driver", "ڈرائیور", "Driver"),
        "tailor": ("درزی", "Darzi", "درزی", "Tailor"),
        "security_guard": ("چوکیدار / گارڈ", "Chowkidar / guard", "چوکیدار / گارڈ", "Security guard"),
        "cleaner": ("صفائی کرنے والا کارکن", "Safai karne wala karkun", "صفائی دا کم کرن والا", "Cleaner"),
        "shop_helper": ("دکان کا معاون", "Dukaan ka muawin", "دکان دا مددگار", "Shop helper"),
    },
}

FIELD_LABELS: dict[str, T] = {
    "language": ("زبان", "Zaban", "بولی", "Language"),
    "name": ("نام", "Naam", "ناں", "Name"),
    "occupation": ("کام", "Kaam", "کم", "Work"),
    "province": ("صوبہ", "Soobah", "صوبہ", "Province"),
    "district": ("ضلع", "Zila", "ضلع", "District"),
    "employment_type": ("کام یا اجرت کی قسم", "Kaam ya ujrat ki qisam", "کم یا مزدوری دی قسم", "Work or pay type"),
    "start_date": ("کام شروع کرنے کی تاریخ", "Kaam shuru karne ki tareekh", "کم شروع کرن دی تاریخ", "Work start date"),
    "wage": ("طے شدہ اجرت", "Tay shuda ujrat", "طے شدہ مزدوری", "Agreed pay"),
    "hours": ("روزانہ کام کے گھنٹے", "Rozana kaam ke ghantay", "روز دے کم دے گھنٹے", "Hours per day"),
    "payment_schedule": ("ادائیگی کا شیڈول", "Adaigi ka schedule", "ادائیگی دا شیڈول", "Pay schedule"),
    "weekly_holidays": ("ہفتہ وار چھٹی", "Hafta-war chutti", "ہفتے دی چھٹی", "Weekly day off"),
    "employer": ("آجر", "Aajir", "کم دین والا", "Employer"),
}


def pick(table: dict[str, T], key: str, locale: Locale, voice: AssistantVoice = AssistantVoice.FEMALE) -> str:
    return persona(table[key][LOCALE_KEYS.index(locale.key)], voice)


def option_label(group: str, value: str, locale: Locale) -> str:
    return OPTIONS[group][value][LOCALE_KEYS.index(locale.key)]


_MALE_FORMS = {
    "پوچھوں گا": "پوچھوں گا",
    "کر سکتا ہوں": "کر سکتا ہوں",
    "سمجھ نہیں سکی": "سمجھ نہیں سکا",
    "کروں گا": "کروں گا",
    "سناتا ہوں": "سناتا ہوں",
    "پچھاں گا": "پچھاں گا",
    "کر سکدا آں": "کر سکدا آں",
    "سمجھ نئیں سکی": "سمجھ نئیں سکیا",
    "کراں گا": "کراں گا",
    "لکھاں گا": "لکھاں گا",
    "سناندا آں": "سناندا آں",
    "poochungi": "poochunga",
    "kar sakta hoon": "kar sakta hoon",
    "samajh nahi saki": "samajh nahi saka",
    "karungi": "karunga",
    "sunati hoon": "sunata hoon",
}


def persona(text: str, voice: AssistantVoice) -> str:
    """Urdu/Punjabi verbs agree with the speaker's gender; the persona is male."""
    if voice == AssistantVoice.MALE:
        for female, male in _MALE_FORMS.items():
            text = text.replace(female, male)
    return text
