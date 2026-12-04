# ruff: noqa: E501 - reviewed catalogue text in Urdu and Punjabi reads best unwrapped
"""Help for each profile question, approvals, case statuses, documents, reports and everyday conversation."""

from __future__ import annotations

from haqmera.assistant.knowledge import Entry


def K(
    id: str, topic: str, asks: list[str], ur: str, pa: str, en: str, *, action: str | None = None, fast: bool = True
) -> Entry:
    return Entry(id=id, topic=topic, asks=tuple(asks), say={"ur": ur, "pa": pa, "en": en}, action=action, fast=fast)


QUESTION_HELP = [
    K(
        "q.employment_type",
        "profile_question",
        [
            "what does work type mean",
            "which option should i choose",
            "dihari ya mahana",
            "اجرت کی قسم کا کیا مطلب ہے",
            "کون سا انتخاب کروں",
            "کیہڑا چناں",
        ],
        'اگر روز کے حساب سے پیسے ملتے ہیں تو "دیہاڑی"، ہفتے کے حساب سے "ہفتہ وار"، مہینے کی تنخواہ ہو تو "ماہانہ"، ٹھیکیدار کے ذریعے کام ہو تو "ٹھیکیدار"، '
        'ہر چیز کے حساب سے ہو تو "فی نگ"، اور گھروں میں کام ہو تو "گھریلو کام" کہیں۔',
        'جے روز دے حساب نال پیسے ملدے نیں تے "دیہاڑی"، ہفتے دے حساب نال "ہفتہ وار"، مہینے دی تنخواہ ہووے تے "مہینے دی تنخواہ"، ٹھیکیدار راہیں کم ہووے تے "ٹھیکیدار"، '
        'ہر شے دے حساب نال ہووے تے "فی نگ"، تے گھراں وچ کم ہووے تے "گھر دا کم" آکھو۔',
        'Say "daily wage" if you are paid by the day, "weekly" by the week, "monthly salary" by the month, '
        '"contractor" if you work through a contractor, "per piece" if paid per item, and "domestic work" for '
        "work in homes.",
    ),
    K(
        "q.piece_rate",
        "profile_question",
        ["what is piece rate", "per piece", "fi nag kya hai", "فی نگ کیا ہے", "فی نگ کا مطلب", "فی نگ کی اے"],
        "فی نگ کا مطلب ہے کہ پیسے کام کے دنوں کے بجائے بنائی گئی چیزوں کی گنتی پر ملتے ہیں، جیسے فی اینٹ یا فی سوٹ۔",
        "فی نگ دا مطلب اے کہ پیسے کم دے دناں دی تھاں بنائیاں شیواں دی گنتی اُتے ملدے نیں، جیویں فی اٹ یا فی سوٹ۔",
        "Per piece means you are paid for each item you make, like per brick or per suit, not per day.",
    ),
    K(
        "q.contractor",
        "profile_question",
        [
            "what does through a contractor mean",
            "thekedar",
            "ٹھیکیدار کے ذریعے کا مطلب",
            "ٹھیکیدار والا کام",
            "ٹھیکیدار راہیں دا مطلب",
            "thekedar ke zariye ka matlab",
        ],
        'اگر آپ کو کام اور پیسے کسی ٹھیکیدار یا جمعدار کے ذریعے ملتے ہیں، مالک سے سیدھے نہیں، تو "ٹھیکیدار کے ذریعے" چنیں۔',
        'جے تہانوں کم تے پیسے کسے ٹھیکیدار یا جمعدار راہیں ملدے نیں، مالک توں سدھے نئیں، تے "ٹھیکیدار راہیں" چنو۔',
        'Choose "through a contractor" if your work and pay come through a contractor or jamadar, not directly '
        "from the owner.",
    ),
    K(
        "q.start_unknown",
        "profile_question",
        [
            "i don't remember when i started",
            "exact date yaad nahi",
            "شروع کی تاریخ یاد نہیں",
            "ٹھیک تاریخ یاد نہیں",
            "تاریخ یاد نئیں",
            "can i give an approximate job start date",
        ],
        'کوئی بات نہیں، اندازہ بتا دیں، جیسے "دو سال پہلے" یا "پچھلی عید کے بعد"۔ میں اسے تقریباً تاریخ کے طور پر محفوظ کروں گا۔',
        'کوئی گل نئیں، اندازہ دس دیو، جیویں "دو سال پہلاں" یا "پچھلی عید توں بعد"۔ میں ایہنوں لگ بھگ تاریخ دے طور تے محفوظ کراں گا۔',
        'That\'s fine. Give an estimate, like "two years ago". I save it as an approximate date.',
    ),
    K(
        "q.wage_changes",
        "profile_question",
        [
            "my pay is different every day",
            "wage is not fixed",
            "ujrat badalti rehti",
            "میری اجرت روز بدلتی ہے",
            "طے شدہ اجرت نہیں ہے",
            "مزدوری روز بدلدی اے",
        ],
        "جو عام طور پر طے ہوتی ہے وہ بتائیں۔ بعد میں ہر دن جتنا ملا وہی درج کریں؛ اجرت بدل جائے تو بتا دیں، میں منظوری کے بعد نئی رقم محفوظ کروں گا۔",
        "جیہڑی عام طور تے طے ہوندی اے اوہ دسو۔ بعد وچ ہر دن جنا ملیا اوہی لکھواؤ؛ مزدوری بدل جاوے تے دس دیو، میں منظوری توں بعد نویں رقم محفوظ کراں گا۔",
        "Tell me the usual agreed amount. Then record what you actually get each day. If the agreed pay changes, "
        "tell me and I will save the new amount after you approve.",
    ),
    K(
        "q.no_holiday",
        "profile_question",
        [
            "i get no day off",
            "no holiday",
            "koi chutti nahi",
            "کوئی چھٹی نہیں ملتی",
            "چھٹی نہیں ہوتی",
            "کوئی چھٹی نئیں",
        ],
        'تو بس "کوئی نہیں" کہہ دیں، میں یہی محفوظ کروں گا۔',
        'تے بس "کوئی نئیں" آکھ دیو، میں ایہی محفوظ کراں گا۔',
        'Then just say "none" and I will save that.',
    ),
    K(
        "q.hours_vary",
        "profile_question",
        [
            "my hours change every day",
            "hours not fixed",
            "ghante badalte hain",
            "گھنٹے روز بدلتے ہیں",
            "گھنٹے طے نہیں",
            "گھنٹے بدلدے رہندے نیں",
        ],
        'عام دن کے گھنٹے بتا دیں، جیسے "آٹھ گھنٹے"۔ کسی دن زیادہ کام ہو تو دیہاڑی کے ساتھ گھنٹے بھی بتا دیں۔',
        'عام دن دے گھنٹے دس دیو، جیویں "اٹھ گھنٹے"۔ کسے دن بہتا کم ہووے تے دیہاڑی نال گھنٹے وی دس دیو۔',
        'Tell me the usual hours, like "eight hours". On a longer day, mention the hours when you record your pay.',
    ),
    K(
        "q.employer_optional",
        "profile_question",
        [
            "do i have to give my employer's name",
            "employer name zaroori",
            "مالک کا نام ضروری ہے",
            "مالک کا نام نہیں بتانا",
            "مالک دا ناں ضروری اے",
            "malik ka naam na bataun to chalega",
        ],
        'نہیں، آجر کا نام اختیاری ہے۔ کہیں "یہ سوال چھوڑ دیں" تو میں آگے بڑھ جاؤں گا۔',
        'نئیں، مالک دا ناں اپنی مرضی اے۔ آکھو "ایہہ سوال چھڈ دیو" تے میں اگے ودھ جاواں گا۔',
        'No, the employer\'s name is optional. Say "skip this question" and I move on.',
    ),
    K(
        "q.many_places",
        "profile_question",
        [
            "i work in different cities",
            "no fixed place",
            "alag alag jagah",
            "مختلف شہروں میں کام کرتا ہوں",
            "جگہ بدلتی رہتی ہے",
            "وکھرے وکھرے شہراں وچ",
        ],
        'جہاں آپ زیادہ کام کرتے ہیں وہ شہر بتا دیں۔ بعد میں بدلنا ہو تو کہیں "میرا شہر بدلیں"۔',
        'جتھے تسی بہتا کم کردے او اوہ شہر دس دیو۔ بعد وچ بدلنا ہووے تے آکھو "میرا شہر بدلو"۔',
        'Tell me the city where you work most. You can change it later by saying "change my city".',
    ),
    K(
        "q.jobs_list",
        "profile_question",
        [
            "which jobs can i choose",
            "is my work listed",
            "kaun se kaam",
            "کون سے کام چن سکتا ہوں",
            "میرا کام فہرست میں ہے",
            "کیہڑے کم چن سکدا واں",
        ],
        "آپ اپنے الفاظ میں کام بتائیں، جیسے مستری، مزدور، گھریلو ملازمہ، فیکٹری ورکر، بھٹہ مزدور، کھیت مزدور، ڈرائیور، درزی، چوکیدار، صفائی یا دکان کا ملازم۔",
        "تسی اپنے لفظاں وچ کم دسو، جیویں مستری، مزدور، گھریلو کامی، فیکٹری ورکر، بھٹے دا مزدور، کھیت مزدور، ڈرائیور، درزی، چوکیدار، صفائی یا دکان دا کامی۔",
        "Just say your work in your own words, like mason, labourer, domestic worker, factory worker, brick-kiln "
        "worker, farm worker, driver, tailor, guard, cleaner or shop helper.",
    ),
    K(
        "q.short_answers",
        "profile_question",
        [
            "how should i answer",
            "long answer",
            "jawab kaise dun",
            "جواب کیسے دوں",
            "کتنا لمبا بولوں",
            "جواب کیویں دیاں",
        ],
        "ایک وقت میں ایک مختصر جواب دیں، جیسے اپنے شہر کا نام۔ جو بات سنائی نہ دے اسے دوبارہ بولیں یا لکھ دیں۔",
        "اک ویلے اک چھوٹا جواب دیو، جیویں اپنے شہر دا ناں۔ جیہڑی گل نہ سنی جاوے اوہ فیر بولو یا لکھ دیو۔",
        "Give one short answer at a time, such as the name of your city. If your answer isn’t picked up, try again or type it.",
    ),
]

APPROVALS = [
    K(
        "pending.what",
        "approvals",
        [
            "what are pending changes",
            "review pending",
            "pending kya hai",
            "زیر التوا تبدیلیاں کیا ہیں",
            "منظوری والی تبدیلیاں",
            "رکیاں تبدیلیاں",
            "where are the changes that are waiting for my approval",
        ],
        'یہ وہ ریکارڈ ہیں جو میں نے سمجھ کر تیار کیے مگر آپ نے ابھی منظور نہیں کیے۔ "زیر التوا تبدیلیاں دیکھیں" میں انہیں منظور یا رد کریں۔',
        'ایہہ اوہ ریکارڈ نیں جیہڑے میں سمجھ کے تیار کیتے پر تسی حالے منظور نئیں کیتے۔ "رکیاں تبدیلیاں ویکھو" وچ ایہناں نوں منظور یا رد کرو۔',
        "These are records I prepared but you have not approved yet. Open Review pending changes to approve or "
        "decline them.",
        action="review_pending",
    ),
    K(
        "pending.expire",
        "approvals",
        [
            "what if i don't approve",
            "pending change disappeared",
            "manzoori na di",
            "اگر منظوری نہ دوں",
            "تبدیلی غائب ہو گئی",
            "جے منظوری نہ دیواں",
        ],
        "بغیر منظوری کے کچھ محفوظ نہیں ہوتا۔ تیار شدہ تبدیلی پندرہ منٹ بعد ختم ہو جاتی ہے؛ ضرورت ہو تو دوبارہ بتا دیں۔",
        "منظوری توں بغیر کجھ محفوظ نئیں ہوندا۔ تیار تبدیلی پندراں منٹ بعد مک جاندی اے؛ لوڑ ہووے تے فیر دس دیو۔",
        "Nothing is saved without your approval. A prepared change expires after fifteen minutes; just say it "
        "again if needed.",
    ),
    K(
        "pending.decline",
        "approvals",
        [
            "how do i cancel this",
            "decline change",
            "nahi chahiye",
            "یہ منسوخ کریں",
            "یہ محفوظ نہ کریں",
            "ایہہ محفوظ نہ کرو",
        ],
        '"نہیں" کہیں یا "تبدیلی رد کریں" دبائیں۔ کچھ محفوظ نہیں ہو گا۔',
        '"نئیں" آکھو یا "تبدیلی رد کرو" دباؤ۔ کجھ محفوظ نئیں ہووے گا۔',
        'Say "no" or press Decline change. Nothing will be saved.',
    ),
    K(
        "pending.edit_amount",
        "approvals",
        [
            "the amount is wrong before saving",
            "edit amount",
            "raqam badlo",
            "رقم غلط ہے بدلیں",
            "رقم میں تبدیلی",
            "رقم بدلو",
        ],
        'محفوظ کرنے سے پہلے "رقم بدلیں" دبائیں یا درست رقم بول دیں، میں نئی رقم دکھا کر پھر پوچھوں گا۔',
        'محفوظ کرن توں پہلاں "رقم بدلو" دباؤ یا ٹھیک رقم بول دیو، میں نویں رقم وکھا کے فیر پچھاں گا۔',
        "Before saving, press Edit amount or say the right amount. I show the new amount and ask again.",
    ),
]

CASE_DETAIL = [
    K(
        "case.awaiting_user",
        "cases",
        [
            "what does waiting for your action mean",
            "awaiting user",
            "meri karwai",
            "آپ کی کارروائی کا انتظار کا مطلب",
            "میری کارروائی کیا ہے",
            "کیس میرے جواب دی اڈیک وچ کیوں اے؟",
            "case ko mera jawab chahiye kya",
        ],
        "اس کا مطلب ہے کہ اگلا قدم آپ کا ہے، جیسے مسودہ دیکھنا، کوئی ثبوت جوڑنا یا خود جمع کرانے کا فیصلہ۔ کیس کھول کر دیکھیں۔",
        "ایہدا مطلب اے کہ اگلا قدم تہاڈا اے، جیویں مسودہ ویکھنا، کوئی ثبوت جوڑنا یا آپ جمع کران دا فیصلہ۔ کیس کھول کے ویکھو۔",
        "It means the next step is yours, such as reviewing the draft, adding evidence or deciding to submit it. "
        "Open the case to see.",
    ),
    K(
        "case.waiting_authority",
        "cases",
        [
            "what does waiting for the authority mean",
            "idare ka intezar",
            "ادارے کا انتظار کا مطلب",
            "ادارے کا جواب",
            "ادارے دے جواب دی اڈیک دا کی مطلب اے؟",
            "ادارے کے جواب کے انتظار والی حالت کیا ہے؟",
        ],
        "اس کا مطلب ہے آپ کے کیس میں ادارے کے جواب کا انتظار درج ہے۔ اصل خبر جاننے کے لیے کیس کی تفصیل دیکھیں۔",
        "ایہدا مطلب اے کیس وچ ادارے دے جواب دی اڈیک درج اے۔ درج خبر جانن لئی کیس دی تفصیل ویکھو۔",
        "Your case is marked as waiting for an authority’s reply. Open the case to see what was recorded.",
    ),
    K(
        "case.resolved",
        "cases",
        [
            "what does resolved mean",
            "case closed",
            "hal ho gaya",
            "حل شدہ کا مطلب",
            "کیس بند کیسے کروں",
            "کیس بند کیویں کراں",
        ],
        "«حل شدہ» کا مطلب ہے کیس کو حل شدہ نشان دیا گیا ہے۔ «بند» کا مطلب ہے ایپ میں کیس بند ہے۔",
        "«حل ہو گیا» دا مطلب اے کیس نوں حل ہویا نشان لایا گیا اے۔ «بند» دا مطلب اے ایپ وچ کیس بند اے۔",
        "Resolved means the case was marked as resolved. Closed means the case is closed in the app.",
    ),
    K(
        "complaint.edit",
        "cases",
        [
            "can i change the complaint draft",
            "edit complaint",
            "shikayat badlo",
            "شکایت کا مسودہ بدل سکتا ہوں",
            "شکایت میں تبدیلی",
            "شکایت بدل سکدا واں",
        ],
        "اپنی محفوظ شکایت میں «مسودہ بدلیں» دبائیں۔ تفصیل درست کر کے «تبدیلیاں محفوظ کریں» دبائیں۔",
        "اپنی محفوظ شکایت وچ «مسودہ بدلو» دباؤ۔ تفصیل ٹھیک کر کے «بدلاں سانبھو» دباؤ۔",
        "Open your saved complaint and tap Edit draft. Change the details, then tap Save edits.",
    ),
    K(
        "complaint.where",
        "cases",
        [
            "where do i submit the complaint",
            "which office",
            "shikayat kahan jama karun",
            "شکایت کہاں جمع کراؤں",
            "کس دفتر میں جاؤں",
            "شکایت کتھے جمع کراواں",
        ],
        "شکایت میں اگر «سرکاری پورٹل کھولیں» دکھے تو اسے کھول کر شکایت خود جمع کریں۔ تصدیق شدہ جگہوں کی فہرست «سرکاری پورٹل» میں بھی ہے۔",
        "شکایت وچ جے «سرکاری پورٹل کھولو» دسے تے اوہ کھول کے شکایت آپ جمع کرو۔ تصدیق شدہ تھاواں دی لسٹ «سرکاری پورٹل» وچ وی اے۔",
        "If your complaint shows Open official portal, use it to file the complaint yourself. You can also look under Official portals.",
        fast=False,
    ),
]

DOCS_REPORTS = [
    K(
        "docs.types",
        "documents",
        [
            "which files can i upload",
            "can i upload pdf",
            "kaun si file",
            "کون سی فائل اپلوڈ ہو سکتی ہے",
            "تصویر یا پی ڈی ایف",
            "کیہڑی فائل",
        ],
        "ثبوت کے ذخیرے میں تصویر، پی ڈی ایف، لکھی یا صوتی فائل رکھ سکتے ہیں۔ ڈائری کی رسید کے لیے تصویر یا پی ڈی ایف چنیں۔",
        "ثبوتاں دے ذخیرے وچ تصویر، پی ڈی ایف، لکھت یا آواز دی فائل رکھ سکدے او۔ ڈائری دی رسید لئی تصویر یا پی ڈی ایف چنو۔",
        "The Evidence vault accepts images, PDFs, text and supported audio. For a Diary receipt, choose an image or a PDF.",
    ),
    K(
        "docs.safe",
        "documents",
        [
            "is uploading safe",
            "who sees my documents",
            "kagaz mehfooz",
            "کیا اپلوڈ محفوظ ہے",
            "میرے کاغذ کون دیکھے گا",
            "کاغذ محفوظ نیں",
        ],
        "اپ لوڈ کیا ہوا ثبوت آپ کے اکاؤنٹ میں رہتا ہے۔ آپ خود طے کرتے ہیں کہ اسے شکایت میں جوڑنا ہے یا کسی کو دکھانا ہے۔",
        "اپ لوڈ کیتا ثبوت تہاڈے کھاتے وچ رہندا اے۔ تسی آپ فیصلہ کردے او اوہنوں شکایت نال جوڑنا اے یا کسے نوں وکھانا اے۔",
        "Uploaded evidence stays in your account. You choose whether to link it to a complaint or show it to someone.",
    ),
    K(
        "docs.cancel",
        "documents",
        ["cancel the upload", "stop uploading", "upload band", "اپلوڈ روکیں", "اپلوڈ منسوخ", "اپلوڈ روکو"],
        "اپ لوڈ چل رہا ہو تو «منسوخ کریں» دبائیں۔ اگر پتہ نہ چلے کہ فائل پہنچی یا نہیں تو اسی فائل پر دوبارہ کوشش کریں۔",
        "اپ لوڈ ہو ریا اے تے «منسوخ کرو» دباؤ۔ جے پتا نہ لگے فائل پُجی اے یا نئیں تے اوسے فائل اُتے فیر کوشش کرو۔",
        "Tap the cancel button while the file is uploading. If you’re unsure whether it reached the app, check by retrying the same upload.",
    ),
    K(
        "report.contents",
        "reports",
        [
            "what is in the report",
            "report mein kya hai",
            "رپورٹ میں کیا ہوتا ہے",
            "رپورٹ کس کام آئے گی",
            "رپورٹ وچ کی ہوندا اے",
            "which details are on a monthly earnings report",
        ],
        "ماہانہ رپورٹ میں چنی ہوئی مدت کا اجرت کا حساب دکھتا ہے۔ حاضری، بقایا یا فرق کی رپورٹ کے لیے اس کی الگ قسم چنیں۔",
        "مہینے دی رپورٹ وچ چنی مدت دی اجرت دا حساب دسدا اے۔ حاضری، بقایا یا فرق لئی اوہدی وکھری قسم چنو۔",
        "Monthly Earnings reports cover recorded pay for the chosen period. Pick Attendance, Outstanding or Wage discrepancies for those separate reports.",
    ),
    K(
        "report.share",
        "reports",
        [
            "can i share my report",
            "send report",
            "report bhejna",
            "رپورٹ کسی کو بھیج سکتا ہوں",
            "رپورٹ شیئر",
            "رپورٹ گھل سکدا واں",
        ],
        "رپورٹ ڈاؤن لوڈ کرنے کے بعد آپ خود جسے چاہیں دکھا یا بھیج سکتے ہیں۔ میں خود کسی کو کچھ نہیں بھیجتی۔",
        "رپورٹ ڈاؤن لوڈ کرن توں بعد تسی آپ جنہوں چاہو وکھا یا گھل سکدے او۔ میں آپ کسے نوں کجھ نئیں گھلدی۔",
        "After downloading the report you can show or send it to anyone you choose. I never send anything myself.",
    ),
    K(
        "maps.none",
        "maps",
        [
            "no offices found",
            "map is empty",
            "koi daftar nahi mila",
            "کوئی دفتر نہیں ملا",
            "نقشے پر کچھ نہیں",
            "کوئی دفتر نئیں لبھیا",
        ],
        "اس تلاش میں تصدیق شدہ دفتر نہیں ملا۔ نقشے میں ضلع یا خدمت کی قسم بدل کر دوبارہ دیکھیں۔",
        "ایس کھوج وچ تصدیق شدہ دفتر نئیں لبھیا۔ نقشے وچ ضلع یا سہولت دی قسم بدل کے فیر ویکھو۔",
        "No verified office matched the search. Try a different district or service category in Maps.",
        action="help_centres",
    ),
]

MORE_CHAT = [
    K(
        "chat.good_morning",
        "chat",
        [
            "good morning",
            "subah bakhair",
            "صبح بخیر",
            "صبح دی سلام",
            "morning haqmera",
            "اج دی صبح دا سلام",
            "subha achi ho",
        ],
        "صبح بخیر! آج کی دیہاڑی درج کرنی ہو یا کچھ پوچھنا ہو تو بتائیں۔",
        "صبح بخیر! اج دی دیہاڑی لکھوانی ہووے یا کجھ پچھنا ہووے تے دسو۔",
        "Good morning! Tell me if you want to record today's pay or ask anything.",
    ),
    K(
        "chat.ok",
        "chat",
        ["ok", "okay", "theek hai", "اچھا", "ٹھیک ہے", "چنگا"],
        "جی ٹھیک ہے۔ کچھ اور چاہیے تو بتائیں۔",
        "جی ٹھیک اے۔ ہور کجھ چاہیدا اے تے دسو۔",
        "All right. Tell me if you need anything else.",
    ),
    K(
        "chat.who_made",
        "chat",
        [
            "who made you",
            "who built this app",
            "kis ne banaya",
            "آپ کو کس نے بنایا",
            "یہ ایپ کس نے بنائی",
            "تہانوں کس بنایا",
        ],
        "حق میرا جی ڈی جی ڈیو فیسٹ پاکستان 2026 بلڈاتھون کے لیے بنائی گئی، تاکہ مزدوروں کو اپنی اجرت کا حساب اور حقوق آسانی سے مل سکیں۔",
        "حق میرا جی ڈی جی ڈیو فیسٹ پاکستان 2026 بلڈاتھون لئی بنائی گئی، تاں جو مزدوراں نوں اپنی مزدوری دا حساب تے حق سوکھے مل سکن۔",
        "HaqMera was built for the GDG DevFest Pakistan 2026 Buildathon, to give workers an easy record of their pay "
        "and access to their rights.",
    ),
    K(
        "chat.robot",
        "chat",
        [
            "are you a robot",
            "are you human",
            "kya aap insaan ho",
            "کیا آپ انسان ہیں",
            "کیا آپ روبوٹ ہیں",
            "تسی بندے او",
        ],
        "میں انسان نہیں، ایک اے آئی مددگار ہوں۔ اسی لیے میں کوئی بھی ریکارڈ آپ کی منظوری کے بغیر محفوظ نہیں کرتی۔",
        "میں بندہ نئیں، اک اے آئی مددگار آں۔ ایسے لئی میں کوئی وی ریکارڈ تہاڈی منظوری توں بغیر محفوظ نئیں کردی۔",
        "I'm not a person; I'm an AI assistant. That's why I never save a record without your approval.",
    ),
    K(
        "chat.upset",
        "chat",
        [
            "i am upset my employer is not paying",
            "malik paise nahi deta",
            "مالک پیسے نہیں دیتا",
            "میں اجرت نہ ملنے سے پریشان ہوں",
            "مالک پیسے نئیں دیندا",
            "kamai na milne se tang aa gaya hun",
        ],
        "مجھے افسوس ہے، آپ اکیلے نہیں۔ ہر دن کا کام اور ملنے والی رقم درج کرتے رہیں، یہ آپ کا ثبوت ہے۔ میں حساب دکھا سکتا ہوں اور چاہیں تو شکایت کا مسودہ تیار کر سکتا ہوں۔",
        "مینوں افسوس اے، تسی کلے نئیں۔ ہر دن دا کم تے ملی رقم لکھواندے رہو، ایہہ تہاڈا ثبوت اے۔ میں حساب وکھا سکدا آں تے چاہو تے شکایت دا مسودہ تیار کر سکدا آں۔",
        "I'm sorry, you are not alone. Keep recording each day's work and the money you get; that is your evidence. "
        "I can show you the account and, if you want, draft a complaint.",
        action="wage_check",
    ),
    K(
        "chat.off_topic",
        "chat",
        [
            "what is the weather today",
            "will it rain tomorrow",
            "what is the cricket score",
            "aaj mausam kaisa hai",
            "آج موسم کیسا ہے",
            "کل بارش ہوگی",
            "اج موسم کیسا اے",
            "کرکٹ میچ کا سکور کیا ہے",
        ],
        "معذرت، میں موسم، کھیل یا خبروں کا نہیں بتا سکتا۔ میں صرف آپ کی ایپ، کام کے حساب اور مزدور حقوق میں مدد کرتا ہوں۔",
        "معاف کرنا، میں موسم، کھیڈ یا خبراں بارے نئیں دس سکدا۔ میں صرف تہاڈی ایپ، کم دے حساب تے مزدور حقاں وچ مدد کردا آں۔",
        "Sorry, I can't tell you about the weather, sports or news. I only help with the app, your work records "
        "and workers' rights.",
    ),
    K(
        "chat.help",
        "chat",
        ["help", "madad", "مدد", "مدد چاہیے", "میری مدد کریں", "مدد کرو"],
        "میں حاضر ہوں۔ آپ دیہاڑی درج کر سکتے ہیں، پچھلا حساب دیکھ سکتے ہیں، اپنی محفوظ معلومات پوچھ سکتے ہیں، حقوق پوچھ سکتے ہیں یا قریبی مدد ڈھونڈ سکتے ہیں۔ آپ کیا کرنا چاہیں گے؟",
        "میں حاضر آں۔ تسی دیہاڑی لکھوا سکدے او، پچھلا حساب ویکھ سکدے او، اپنی محفوظ معلومات پچھ سکدے او، حق پچھ سکدے او یا نیڑے دی مدد لبھ سکدے او۔ تسی کی کرنا چاہو گے؟",
        "I'm here. You can record pay, see your past account, ask about your saved details, ask about your rights "
        "or find help nearby. What would you like to do?",
    ),
]

MORE_VOICE_PRIVACY = [
    K(
        "voice.mixed",
        "voice",
        [
            "can i mix urdu and english",
            "code mixing",
            "urdu english mila ke",
            "اردو انگریزی ملا کر بول سکتا ہوں",
            "اردو انگریزی رلا کے",
            "پنجابی تے انگریزی رلا کے بول سکدا واں؟",
            "zabanain mila ke sawaal kar sakta hun",
        ],
        "آپ اردو، پنجابی اور انگریزی کے لفظ ملا کر بول سکتے ہیں۔ اگر میں نہ سمجھوں تو دوبارہ کہیں یا لکھ دیں۔",
        "تسی اردو، پنجابی تے انگریزی دے لفظ رلا کے بول سکدے او۔ جے مینوں سمجھ نہ آوے تے فیر آکھو یا لکھ دیو۔",
        "You can mix words from Urdu, Punjabi and English. If I miss something, try again or type it.",
    ),
    K(
        "voice.numbers",
        "voice",
        [
            "do you understand numbers in words",
            "ginti alfaaz mein samajhte ho",
            "گنتی سمجھتی ہیں",
            "رقم ہندسوں کے بجائے لفظوں میں بتاؤں؟",
            "گنتی سمجھدے او",
            "do i have to say each digit separately",
        ],
        "آپ رقم لفظوں میں بھی بول سکتے ہیں۔ محفوظ کرنے سے پہلے میں جو رقم دکھاتا ہوں اسے دیکھ لیں۔",
        "تسی رقم لفظاں وچ وی بول سکدے او۔ سانبھن توں پہلاں میں جیہڑی رقم وکھاندا آں اوہ ویکھ لوو۔",
        "You can say a number in words. Check the amount I show before you approve the record.",
    ),
    K(
        "voice.live",
        "voice",
        ["what is live mode", "live conversation", "live baat", "لائیو موڈ کیا ہے", "سیدھی بات چیت", "لائیو گل بات"],
        "لائیو موڈ میں آپ مجھ سے فون کال کی طرح لگاتار بات کر سکتے ہیں۔ پھر بھی کوئی ریکارڈ آپ کی منظوری کے بغیر محفوظ نہیں ہوتا۔",
        "لائیو موڈ وچ تسی میرے نال فون کال وانگوں لگاتار گل کر سکدے او۔ فیر وی کوئی ریکارڈ تہاڈی منظوری توں بغیر محفوظ نئیں ہوندا۔",
        "In live mode you can talk to me continuously, like a phone call. Still, no record is saved without your "
        "approval.",
    ),
    K(
        "privacy.where_stored",
        "privacy",
        [
            "where is my data stored",
            "server",
            "data kahan rakha",
            "میرا ڈیٹا کہاں رکھا جاتا ہے",
            "سرور کہاں ہے",
            "ڈیٹا کتھے رکھیا جاندا",
        ],
        "آپ کا ڈیٹا گوگل کلاؤڈ پر آپ کے اکاؤنٹ کے ساتھ محفوظ رکھا جاتا ہے، اور اسے صرف آپ کا لاگ اِن ہی کھول سکتا ہے۔",
        "تہاڈا ڈیٹا گوگل کلاؤڈ اُتے تہاڈے اکاؤنٹ نال محفوظ رکھیا جاندا اے، تے ایہنوں صرف تہاڈا لاگ اِن ای کھول سکدا اے۔",
        "Your data is stored on Google Cloud with your account, and only your sign-in can open it.",
    ),
    K(
        "privacy.share_data",
        "privacy",
        [
            "do you sell my data",
            "share my data",
            "data bechte ho",
            "کیا آپ میرا ڈیٹا بیچتے ہیں",
            "ڈیٹا کسی کو دیتے ہیں",
            "ڈیٹا ویچدے او",
        ],
        "نہیں۔ حق میرا آپ کا ریکارڈ کسی کو نہیں دیتی؛ آپ خود ڈاؤن لوڈ کر کے جسے چاہیں دکھا سکتے ہیں۔",
        "نئیں۔ حق میرا تہاڈا ریکارڈ کسے نوں نئیں دیندی؛ تسی آپ ڈاؤن لوڈ کر کے جنہوں چاہو وکھا سکدے او۔",
        "No. HaqMera does not give your records to anyone; you can download them and show them to whoever you choose.",
    ),
    K(
        "privacy.lost_phone",
        "privacy",
        [
            "i lost my phone",
            "phone chori ho gaya",
            "فون گم ہو گیا",
            "فون چوری ہو گیا",
            "فون گواچ گیا",
            "mera mobile gum ho gaya",
        ],
        "آپ کا ریکارڈ فون میں نہیں، آپ کے اکاؤنٹ میں ہے۔ نئے فون پر اسی ای میل سے لاگ اِن کریں، اور احتیاطاً پاس ورڈ بدل لیں۔",
        "تہاڈا ریکارڈ فون وچ نئیں، تہاڈے اکاؤنٹ وچ اے۔ نویں فون اُتے ایسے ای میل نال لاگ اِن کرو، تے احتیاط لئی پاس ورڈ بدل لوو۔",
        "Your records are in your account, not on the phone. Log in on a new phone with the same email, and change "
        "your password to be safe.",
    ),
    K(
        "privacy.family",
        "privacy",
        [
            "can my family use my account",
            "shared phone",
            "ghar wale",
            "کیا گھر والے میرا اکاؤنٹ استعمال کر سکتے ہیں",
            "مشترکہ فون",
            "گھر والے ورت سکدے نیں",
        ],
        'بہتر ہے ہر مزدور کا اپنا اکاؤنٹ ہو تاکہ حساب نہ ملے۔ مشترکہ فون پر کام ختم کر کے "لاگ آؤٹ" کر دیں۔',
        'چنگا اے ہر مزدور دا اپنا اکاؤنٹ ہووے تاں جو حساب نہ رلے۔ سانجھے فون اُتے کم مکا کے "لاگ آؤٹ" کر دیو۔',
        "It's best for each worker to have their own account so records don't mix. On a shared phone, log out when "
        "you finish.",
    ),
]

MORE: list[Entry] = [*QUESTION_HELP, *APPROVALS, *CASE_DETAIL, *DOCS_REPORTS, *MORE_CHAT, *MORE_VOICE_PRIVACY]
