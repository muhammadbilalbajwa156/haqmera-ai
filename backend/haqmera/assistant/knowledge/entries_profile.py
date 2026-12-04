# ruff: noqa: E501 - reviewed catalogue text in Urdu and Punjabi reads best unwrapped
"""Profile set-up, corrections, and questions about the worker's own saved details."""

from __future__ import annotations

from haqmera.assistant.knowledge import Entry


def K(
    id: str, topic: str, asks: list[str], ur: str, pa: str, en: str, *, action: str | None = None, fast: bool = True
) -> Entry:
    return Entry(id=id, topic=topic, asks=tuple(asks), say={"ur": ur, "pa": pa, "en": en}, action=action, fast=fast)


def MINE(
    field: str, asks: list[str], say: tuple[str, str, str], missing: tuple[str, str, str], action: str | None = None
) -> Entry:
    return Entry(
        id=f"mine.{field}",
        topic="mine",
        asks=tuple(asks),
        say=dict(zip(("ur", "pa", "en"), say, strict=True)),
        missing=dict(zip(("ur", "pa", "en"), missing, strict=True)),
        field=field,
        action=action,
    )


MINE_ENTRIES = [
    MINE(
        "name",
        [
            "what is my name",
            "do you know my name",
            "mera naam kya hai",
            "میرا نام کیا ہے",
            "آپ کو میرا نام پتا ہے",
            "میرا ناں کی اے",
            "میرا نا کی ہے",
            "میرا ناں کی ہے",
            "میرا نام کیا محفوظ ہے",
        ],
        (
            "آپ کا محفوظ نام {value} ہے۔ غلط ہو تو بتائیں، میں درست کر دوں گا۔",
            "تہاڈا محفوظ ناں {value} اے۔ غلط ہووے تے دسو، میں ٹھیک کر دیاں گا۔",
            "Your saved name is {value}. If that is wrong, tell me and I will correct it.",
        ),
        (
            "آپ کا نام ابھی محفوظ نہیں۔ آپ کا نام کیا ہے؟",
            "تہاڈا ناں حالے محفوظ نئیں۔ تہاڈا ناں کی اے؟",
            "I don't have your name saved yet. What is your name?",
        ),
    ),
    MINE(
        "occupation",
        [
            "what is my job",
            "what work did i save",
            "mera kaam kya hai",
            "میرا کام کیا ہے",
            "میں کیا کام کرتا ہوں",
            "میرا پیشہ",
            "میرا کم کی اے",
            "main kya kaam karta hoon mere profile mein",
            "میں کیہڑا کم کردا آں",
        ],
        ("آپ کا محفوظ کام {value} ہے۔", "تہاڈا محفوظ کم {value} اے۔", "Your saved work is {value}."),
        (
            "آپ کا کام ابھی محفوظ نہیں۔ آپ کیا کام کرتے ہیں؟",
            "تہاڈا کم حالے محفوظ نئیں۔ تسی کی کم کردے او؟",
            "I don't have your work saved yet. What work do you do?",
        ),
    ),
    MINE(
        "city",
        [
            "what is my city",
            "which city did i save",
            "where do i work",
            "mera shehar kya hai",
            "میرا شہر کیا ہے",
            "میرا شہر کون سا ہے",
            "میں کہاں کام کرتا ہوں",
            "میرا ضلع",
            "میرا شہر کیہڑا اے",
            "which city is saved in my profile",
            "where do i work according to my profile",
            "mera shehar konsa hai",
            "میں کس شہر میں کام کرتا ہوں",
            "میں کس شہر میں رہتا ہوں",
            "میں کیہڑے شہر وچ کم کردا آں",
            "main kis shehar mein kaam karta hoon",
            "which city do i work in",
        ],
        ("آپ کا محفوظ شہر {value} ہے۔", "تہاڈا محفوظ شہر {value} اے۔", "Your saved city is {value}."),
        (
            "آپ کا شہر ابھی محفوظ نہیں۔ آپ کس شہر یا ضلع میں کام کرتے ہیں؟",
            "تہاڈا شہر حالے محفوظ نئیں۔ تسی کیہڑے شہر یا ضلعے وچ کم کردے او؟",
            "I don't have your city saved yet. Which city or district do you work in?",
        ),
    ),
    MINE(
        "province",
        [
            "what is my province",
            "which province did i save",
            "mera suba",
            "میرا صوبہ کون سا ہے",
            "میرا صوبہ کیا ہے",
            "میرا صوبہ کیہڑا اے",
        ],
        ("آپ کا محفوظ صوبہ {value} ہے۔", "تہاڈا محفوظ صوبہ {value} اے۔", "Your saved province is {value}."),
        (
            "آپ کا صوبہ ابھی محفوظ نہیں۔ آپ کس صوبے میں کام کرتے ہیں؟",
            "تہاڈا صوبہ حالے محفوظ نئیں۔ تسی کیہڑے صوبے وچ کم کردے او؟",
            "I don't have your province saved yet. Which province do you work in?",
        ),
    ),
    MINE(
        "wage",
        [
            "what is my agreed wage",
            "how much should i get",
            "meri tay shuda ujrat",
            "میری طے شدہ اجرت کتنی ہے",
            "مجھے کتنے پیسے ملنے چاہئیں",
            "میری دیہاڑی کتنی طے ہے",
            "what is my daily wage",
            "what is my wage",
            "meri dihari kitni hai",
            "میری دیہاڑی کتنی ہے",
            "میری دیہاڑی کنی اے",
            "میری طے شدہ مزدوری کنی اے",
            "what daily wage do you have saved for me",
            "میرا روزانہ کا ریٹ کتنا ہے",
            "meri rozana ki ujrat kitni hai",
            "what is my daily rate",
            "میری روزانہ اجرت کیا ہے",
        ],
        (
            "آپ کی محفوظ طے شدہ اجرت {value} ہے۔ اسی سے میں ہر ادائیگی کا حساب جانچتا ہوں۔",
            "تہاڈی محفوظ طے شدہ مزدوری {value} اے۔ ایسے نال میں ہر ادائیگی دا حساب جانچدا آں۔",
            "Your saved agreed pay is {value}. I check every payment against it.",
        ),
        (
            "آپ کی طے شدہ اجرت ابھی محفوظ نہیں۔ رقم اور بتائیں کہ یہ روز، ہفتے یا مہینے کی ہے؟",
            "تہاڈی طے شدہ مزدوری حالے محفوظ نئیں۔ رقم دسو تے ایہہ وی کہ روز، ہفتے یا مہینے دی اے؟",
            "I don’t have your agreed pay saved yet. What is the amount, and is it for a day, week or month?",
        ),
    ),
    MINE(
        "hours",
        [
            "how many hours did i save",
            "my working hours",
            "mere kaam ke ghante",
            "میرے کام کے گھنٹے کتنے ہیں",
            "میں روز کتنے گھنٹے کام کرتا ہوں",
            "میرے کم دے گھنٹے کنے نیں",
            "how many hours a day did i say i work",
        ],
        (
            "آپ کے محفوظ روزانہ کام کے گھنٹے {value} ہیں۔",
            "تہاڈے محفوظ روز دے کم دے گھنٹے {value} نیں۔",
            "Your saved working hours are {value} a day.",
        ),
        (
            "آپ کے کام کے گھنٹے ابھی محفوظ نہیں۔ آپ روزانہ کتنے گھنٹے کام کرتے ہیں؟",
            "تہاڈے کم دے گھنٹے حالے محفوظ نئیں۔ تسی روز کنے گھنٹے کم کردے او؟",
            "I don't have your hours saved yet. How many hours do you work each day?",
        ),
    ),
    MINE(
        "payment_schedule",
        [
            "when do i get paid",
            "my pay schedule",
            "paise kab milte hain",
            "مجھے پیسے کب ملتے ہیں",
            "میری ادائیگی کب ہوتی ہے",
            "مینوں پیسے کدوں ملدے نیں",
            "میرے کام کا معاوضہ کتنی بار ملتا ہے",
        ],
        (
            "آپ کے محفوظ ریکارڈ کے مطابق آپ کو پیسے {value} ملتے ہیں۔",
            "تہاڈے محفوظ ریکارڈ مطابق تہانوں پیسے {value} ملدے نیں۔",
            "According to your saved details, you are paid {value}.",
        ),
        (
            "یہ ابھی محفوظ نہیں کہ آپ کو پیسے کب ملتے ہیں۔ روزانہ، ہر ہفتے، ہر پندرہ دن یا ہر مہینے؟",
            "ایہہ حالے محفوظ نئیں کہ تہانوں پیسے کدوں ملدے نیں۔ روز، ہر ہفتے، ہر پندرہ دن یا ہر مہینے؟",
            "I don't have your pay schedule yet. Are you paid daily, weekly, every fifteen days or monthly?",
        ),
    ),
    MINE(
        "weekly_holidays",
        [
            "what is my day off",
            "which day is my holiday",
            "meri chutti kab hai",
            "میری چھٹی کس دن ہے",
            "ہفتہ وار چھٹی",
            "میری چھٹی کیہڑے دن اے",
        ],
        (
            "آپ کی محفوظ ہفتہ وار چھٹی {value} ہے۔",
            "تہاڈی محفوظ ہفتہ وار چھٹی {value} اے۔",
            "Your saved weekly day off is {value}.",
        ),
        (
            "آپ کی ہفتہ وار چھٹی ابھی محفوظ نہیں۔ ہفتے میں کس دن چھٹی ہوتی ہے؟",
            "تہاڈی ہفتہ وار چھٹی حالے محفوظ نئیں۔ ہفتے وچ کیہڑے دن چھٹی ہوندی اے؟",
            "I don't have your weekly day off saved yet. Which day of the week are you off?",
        ),
    ),
    MINE(
        "employer",
        [
            "who is my employer",
            "my company name",
            "mera malik kaun hai",
            "میرا مالک کون ہے",
            "میری کمپنی کا نام",
            "میرا آجر",
            "میرا مالک کون اے",
            "who is my employer according to my saved job",
        ],
        ("آپ کا محفوظ آجر {value} ہے۔", "تہاڈا محفوظ مالک {value} اے۔", "Your saved employer is {value}."),
        (
            "آپ کے آجر کا نام ابھی محفوظ نہیں، یہ ضروری بھی نہیں۔ بتانا چاہیں تو آپ کس کے پاس کام کرتے ہیں؟",
            "تہاڈے مالک دا ناں حالے محفوظ نئیں، ایہہ ضروری وی نئیں۔ دسنا چاہو تے تسی کس کول کم کردے او؟",
            "I don't have your employer's name saved. It is optional. Who do you work for, if you want to tell me?",
        ),
    ),
    MINE(
        "start_date",
        [
            "when did i start this job",
            "my start date",
            "kaam kab shuru kiya",
            "میں نے کام کب شروع کیا",
            "کام شروع کرنے کی تاریخ",
            "میں کم کدوں شروع کیتا",
        ],
        (
            "آپ کے محفوظ ریکارڈ میں کام شروع کرنے کی تاریخ {value} ہے۔",
            "تہاڈے محفوظ ریکارڈ وچ کم شروع کرن دی تاریخ {value} اے۔",
            "Your saved start date is {value}.",
        ),
        (
            "کام شروع کرنے کی تاریخ ابھی محفوظ نہیں۔ آپ نے یہ کام کب شروع کیا؟",
            "کم شروع کرن دی تاریخ حالے محفوظ نئیں۔ تسی ایہہ کم کدوں شروع کیتا؟",
            "I don't have your start date saved yet. When did you start this job?",
        ),
    ),
    MINE(
        "employment_type",
        [
            "what is my work type",
            "am i daily wage or monthly",
            "meri ujrat ki qisam",
            "میرے کام کی قسم کیا ہے",
            "میں دیہاڑی دار ہوں یا ماہانہ",
            "میری مزدوری دی قسم",
            "am i on daily wages or a monthly salary",
        ],
        (
            "آپ کے کام یا اجرت کی محفوظ قسم {value} ہے۔",
            "تہاڈے کم یا مزدوری دی محفوظ قسم {value} اے۔",
            "Your saved work or pay type is {value}.",
        ),
        (
            "یہ ابھی محفوظ نہیں۔ آپ دیہاڑی، ہفتہ وار، ماہانہ تنخواہ، ٹھیکیدار کے ذریعے، فی نگ یا گھریلو کام کرتے ہیں؟",
            "ایہہ حالے محفوظ نئیں۔ تسی دیہاڑی، ہفتہ وار، مہینے دی تنخواہ، ٹھیکیدار راہیں، فی نگ یا گھر دا کم کردے او؟",
            "I don't have that yet. Are you paid daily, weekly, monthly, through a contractor, per piece, or do you do "
            "domestic work?",
        ),
    ),
    MINE(
        "language",
        [
            "what language did i choose",
            "my app language",
            "meri zaban",
            "میری زبان کون سی ہے",
            "ایپ کی زبان کیا ہے",
            "میری بولی کیہڑی اے",
        ],
        (
            'آپ کی محفوظ زبان {value} ہے۔ بدلنی ہو تو کہیں "زبان بدلیں"۔',
            'تہاڈی محفوظ بولی {value} اے۔ بدلنی ہووے تے آکھو "بولی بدلو"۔',
            'Your saved language is {value}. To change it, say "change language".',
        ),
        (
            "آپ کون سی زبان استعمال کرنا چاہیں گے؟ اردو، پنجابی یا انگریزی؟",
            "تسی کیہڑی بولی ورتنا چاہو گے؟ اردو، پنجابی یا انگریزی؟",
            "Which language would you like: Urdu, Punjabi or English?",
        ),
    ),
    MINE(
        "summary",
        [
            "what do you know about me",
            "show my profile",
            "my details",
            "meri maloomat",
            "میری معلومات بتائیں",
            "میرے بارے میں کیا محفوظ ہے",
            "میری معلومات بتاؤ",
            "میری محفوظ معلومات",
            "میرا پروفائل دکھائیں",
            "میرے بارے کی محفوظ اے",
            "meri profile ki sari maloomat bata dein",
        ],
        (
            "آپ کی محفوظ معلومات: {value}۔ کچھ غلط ہو تو اس کا نام لے کر بتائیں، میں درست کر دوں گا۔",
            "تہاڈی محفوظ معلومات: {value}۔ کجھ غلط ہووے تے اوہدا ناں لے کے دسو، میں ٹھیک کر دیاں گا۔",
            "Here is what I have saved: {value}. If anything is wrong, name it and I will correct it.",
        ),
        (
            "آپ کی کوئی معلومات ابھی محفوظ نہیں۔ کیا ہم آپ کا پروفائل مکمل کریں؟ پہلا سوال: آپ کا نام کیا ہے؟",
            "تہاڈی کوئی معلومات حالے محفوظ نئیں۔ کی اسی تہاڈا پروفائل پورا کریے؟ پہلا سوال: تہاڈا ناں کی اے؟",
            "I don't have any of your details yet. Shall we complete your profile? First question: what is your name?",
        ),
        action="open_settings",
    ),
]

PROFILE_HELP = [
    K(
        "profile.why",
        "profile",
        [
            "why do you ask these questions",
            "why do you need my details",
            "itne sawal kyun",
            "اتنے سوال کیوں پوچھ رہی ہیں",
            "میری معلومات کیوں چاہیے",
            "اینے سوال کیوں",
        ],
        "آپ کی طے شدہ اجرت، گھنٹے اور چھٹی جان کر ہی میں بتا سکتا ہوں کہ آپ کو پوری رقم ملی یا نہیں۔ صرف وہی محفوظ ہوتا ہے جو آپ خود بتائیں اور منظور کریں۔",
        "تہاڈی طے شدہ مزدوری، گھنٹے تے چھٹی جان کے ای میں دس سکدا آں کہ تہانوں پوری رقم ملی یا نئیں۔ صرف اوہی محفوظ ہوندا اے جو تسی آپ دسو تے منظور کرو۔",
        "Knowing your agreed pay, hours and day off lets me check whether you were paid in full. Only what you tell "
        "me and approve is saved.",
    ),
    K(
        "profile.how_many",
        "profile",
        [
            "how many questions are there",
            "how long is the profile",
            "kitne sawal",
            "کتنے سوال ہیں",
            "پروفائل کتنا لمبا ہے",
            "کنے سوال نیں",
        ],
        "زبان کے بعد گیارہ چھوٹے سوال ہیں: نام، کام، صوبہ، شہر، اجرت کی قسم، شروع کی تاریخ، طے شدہ اجرت، گھنٹے، ادائیگی کا وقت، چھٹی اور آجر۔ آجر کا نام اختیاری ہے۔",
        "بولی توں بعد گیاراں نکے سوال نیں: ناں، کم، صوبہ، شہر، مزدوری دی قسم، شروع دی تاریخ، طے شدہ مزدوری، گھنٹے، پیسے ملن دا ویلا، چھٹی تے مالک۔ مالک دا ناں اپنی مرضی اے۔",
        "After the language there are eleven short questions: name, work, province, city, pay type, start date, "
        "agreed pay, hours, pay schedule, day off and employer. The employer is optional.",
    ),
    K(
        "profile.skip",
        "profile",
        [
            "can i skip a question",
            "i don't want to answer",
            "sawal chhor do",
            "سوال چھوڑ سکتا ہوں",
            "یہ نہیں بتانا",
            "سوال چھڈ سکدا واں",
            "yeh sawal chhor sakta hun",
            "کیا پروفائل کا یہ سوال چھوڑ دوں؟",
            "ایہہ سوال چھڈ دیاں؟",
        ],
        'جی، کہیں "یہ سوال چھوڑ دیں" یا "سوال چھوڑیں" کا بٹن دبائیں۔ چھوڑا ہوا سوال کبھی جواب کے طور پر محفوظ نہیں ہوتا۔',
        'جی، آکھو "ایہہ سوال چھڈ دیو" یا "سوال چھڈو" دا بٹن دباؤ۔ چھڈیا سوال کدی جواب بن کے محفوظ نئیں ہوندا۔',
        'Yes. Say "skip this question" or press Skip question. A skipped question is never saved as an answer.',
    ),
    K(
        "profile.correct",
        "profile",
        [
            "i gave a wrong answer",
            "my name is wrong",
            "how do i correct my details",
            "ghalat likha gaya",
            "میری معلومات غلط ہے",
            "میں نے غلط بتا دیا",
            "نام غلط ہے",
            "میری معلومات غلط اے",
        ],
        'کوئی بات نہیں۔ جو غلط ہے اس کا نام لے کر درست بات بتائیں، جیسے "میرا شہر لاہور ہے"۔ میں آپ کو دکھا کر "جی ہاں" کے بعد ہی بدلوں گا۔ '
        'پروفائل صفحے پر "معلومات میں ترمیم" بھی دبا سکتے ہیں۔',
        'کوئی گل نئیں۔ جو غلط اے اوہدا ناں لے کے ٹھیک گل دسو، جیویں "میرا شہر لاہور اے"۔ میں تہانوں وکھا کے "جی ہاں" توں بعد ای بدلاں گا۔ '
        'پروفائل صفحے اُتے "معلومات وچ تبدیلی" وی دبا سکدے او۔',
        'No problem. Name what is wrong and say the right answer, like "my city is Lahore". I show you the change '
        "and save it only after you say yes. You can also press Edit Information on the Profile screen.",
        action="open_settings",
    ),
    K(
        "profile.review",
        "profile",
        [
            "what is the review step",
            "why do you read everything back",
            "akhir mein kya hota hai",
            "آخر میں کیا ہوتا ہے",
            "آپ سب دوبارہ کیوں سناتی ہیں",
            "اخیر وچ کی ہوندا اے",
        ],
        'آخر میں میں آپ کی ساری معلومات سناتا ہوں۔ آپ "جی ہاں، سب درست ہے" کہیں تو محفوظ ہوتی ہے؛ کچھ غلط ہو تو بتائیں، میں اسی سوال پر واپس جاتا ہوں۔',
        'اخیر وچ میں تہاڈی ساری معلومات سناندا آں۔ تسی "جی ہاں، سب ٹھیک اے" آکھو تے محفوظ ہوندی اے؛ کجھ غلط ہووے تے دسو، میں اوسے سوال اُتے واپس جانا آں۔',
        'At the end I read all your details back. Say "yes, everything is correct" to save them; if something is '
        "wrong, tell me and I go back to that question.",
    ),
    K(
        "profile.later",
        "profile",
        [
            "can i finish my profile later",
            "i will do it later",
            "baad mein",
            "بعد میں مکمل کر سکتا ہوں",
            "ابھی وقت نہیں",
            "بعد وچ کر لواں",
        ],
        "جی، آپ کے جواب ساتھ ساتھ محفوظ ہوتے رہتے ہیں۔ واپس آئیں تو میں وہیں سے شروع کروں گا جہاں آپ رکے تھے۔",
        "جی، تہاڈے جواب نال نال محفوظ ہوندے رہندے نیں۔ واپس آؤ تے میں اوتھوں ای شروع کراں گا جتھے تسی رکے سی۔",
        "Yes. Your answers are kept as you go, and when you come back I continue where you stopped.",
    ),
    K(
        "profile.change_job",
        "profile",
        [
            "i changed my job",
            "new employer",
            "naya kaam mil gaya",
            "میں نے کام بدل لیا",
            "نئی نوکری",
            "نواں کم لبھ گیا",
        ],
        "پروفائل کی ملازمت کی معلومات میں «ملازمت شامل کریں» دبائیں۔ نیا کام لکھ کر جائزہ لیں اور تصدیق کریں۔",
        "پروفائل دی نوکری دی معلومات وچ «نوکری پاؤ» دباؤ۔ نواں کم لکھ کے ویکھو تے تصدیق کرو۔",
        "In Profile, open your employment information and tap Add job. Enter the new job, review and confirm.",
    ),
    K(
        "profile.two_jobs",
        "profile",
        [
            "i have two jobs",
            "more than one employer",
            "do jagah kaam",
            "میں دو جگہ کام کرتا ہوں",
            "دو مالک",
            "میں دو تھاواں تے کم کردا واں",
        ],
        "آپ ایک سے زیادہ کام محفوظ کر سکتے ہیں۔ دیہاڑی درج کرتے وقت بتا دیں کہ کس کام کی ہے۔",
        "تسی اک توں ودھ کم محفوظ کر سکدے او۔ دیہاڑی لکھواندے ویلے دس دیو کہ کیہڑے کم دی اے۔",
        "You can save more than one job. When you record pay, say which job it is for.",
    ),
    K(
        "profile.start",
        "profile",
        [
            "how do i complete my profile",
            "set up my profile",
            "profile banana",
            "پروفائل کیسے بناؤں",
            "پروفائل مکمل کریں",
            "پروفائل کیویں بناواں",
        ],
        'پروفائل صفحہ کھولیں یا "پروفائل مکمل کریں" دبائیں۔ میں ایک ایک سوال پوچھوں گا، آپ بس بول کر جواب دیں۔',
        'پروفائل صفحہ کھولو یا "پروفائل پورا کرو" دباؤ۔ میں اک اک سوال پچھاں گا، تسی بس بول کے جواب دیو۔',
        "Open your profile or press Complete your profile. I ask one question at a time and you just answer by "
        "speaking.",
        action="open_onboarding",
    ),
]

PROFILE: list[Entry] = [*MINE_ENTRIES, *PROFILE_HELP]
