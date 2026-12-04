# ruff: noqa: E501 - reviewed catalogue text in Urdu and Punjabi reads best unwrapped
"""Per-field help, built from one table: why each profile question is asked and how to change the answer.

Also how to record each kind of pay. Built from a table so every field gets the same reviewed wording.
"""

from __future__ import annotations

from haqmera.assistant.knowledge import Entry

# field: (asks-why sample words ur/pa/en, label ur, label pa, label en, why ur, why pa, why en, example ur, pa, en)
_FIELDS = {
    "name": (
        "نام",
        "ناں",
        "name",
        "naam",
        "تاکہ میں آپ کو نام سے پکار سکوں۔ رپورٹ میں نام شامل کرنا آپ کی مرضی ہے۔",
        "تاں جو میں تہانوں ناں نال بلا سکاں۔ رپورٹ وچ ناں پاؤنا تہاڈی مرضی اے۔",
        "so I can call you by name. You choose whether to put it on a report.",
        "میرا نام علی ہے",
        "میرا ناں علی اے",
        "my name is Ali",
    ),
    "occupation": (
        "کام",
        "کم",
        "work",
        "kaam",
        "تاکہ میں آپ کے کام کے مطابق مدد اور حقوق کی معلومات دوں۔",
        "تاں جو میں تہاڈے کم مطابق مدد تے حقاں دی معلومات دیاں۔",
        "so I can give help and rights information that fit your work.",
        "میں درزی ہوں",
        "میں درزی آں",
        "I am a tailor",
    ),
    "province": (
        "صوبہ",
        "صوبہ",
        "province",
        "suba",
        "کیونکہ مزدوری کے قوانین اور دفاتر ہر صوبے میں الگ ہو سکتے ہیں۔",
        "کیونکہ مزدوری دے قانون تے دفتر ہر صوبے وچ وکھرے ہو سکدے نیں۔",
        "because labour rules and offices can differ by province.",
        "میں سندھ میں کام کرتا ہوں",
        "میں سندھ وچ کم کردا واں",
        "I work in Sindh",
    ),
    "city": (
        "شہر",
        "شہر",
        "city",
        "shehar",
        "تاکہ میں قریبی مدد کے دفاتر ڈھونڈ سکوں۔",
        "تاں جو میں نیڑے دے مدد دے دفتر لبھ سکاں۔",
        "so I can find help offices near you.",
        "میرا شہر فیصل آباد ہے",
        "میرا شہر فیصل آباد اے",
        "my city is Faisalabad",
    ),
    "employment_type": (
        "اجرت کی قسم",
        "مزدوری دی قسم",
        "pay type",
        "ujrat ki qisam",
        "تاکہ میں جانوں کہ حساب روز کا ہے، ہفتے کا یا مہینے کا۔",
        "تاں جو میں جاناں کہ حساب روز دا اے، ہفتے دا یا مہینے دا۔",
        "so I know whether your account is by the day, week or month.",
        "مجھے ماہانہ تنخواہ ملتی ہے",
        "مینوں مہینے دی تنخواہ ملدی اے",
        "I get a monthly salary",
    ),
    "start_date": (
        "شروع کی تاریخ",
        "شروع دی تاریخ",
        "start date",
        "shuru ki tareekh",
        "تاکہ حساب اسی دن سے شروع ہو جب آپ نے کام شروع کیا۔",
        "تاں جو حساب اوسے دن توں شروع ہووے جدوں تسی کم شروع کیتا۔",
        "so your account starts from the day you began work.",
        "میں نے مارچ میں کام شروع کیا",
        "میں مارچ وچ کم شروع کیتا",
        "I started in March",
    ),
    "wage": (
        "طے شدہ اجرت",
        "طے شدہ مزدوری",
        "agreed pay",
        "tay shuda ujrat",
        "کیونکہ اسی سے میں جانچتا ہوں کہ آپ کو پوری رقم ملی یا نہیں۔",
        "کیونکہ ایسے نال میں جانچدا آں کہ تہانوں پوری رقم ملی یا نئیں۔",
        "because I use it to check whether you were paid in full.",
        "میری طے شدہ اجرت بدل گئی ہے",
        "میری طے ہوئی مزدوری بدل گئی اے",
        "my agreed pay has changed",
    ),
    "hours": (
        "گھنٹے",
        "گھنٹے",
        "hours",
        "ghante",
        "تاکہ زیادہ گھنٹوں کے کام کا حساب رکھا جا سکے۔",
        "تاں جو ودھ گھنٹیاں دے کم دا حساب رکھیا جا سکے۔",
        "so extra hours can be tracked.",
        "میں دس گھنٹے کام کرتا ہوں",
        "میں دس گھنٹے کم کردا واں",
        "I work ten hours a day",
    ),
    "payment_schedule": (
        "ادائیگی کا وقت",
        "پیسے ملن دا ویلا",
        "pay schedule",
        "paise kab milte",
        "تاکہ میں بتا سکوں کہ ادائیگی کب واجب تھی اور کب دیر ہوئی۔",
        "تاں جو میں دس سکاں کہ ادائیگی کدوں بندی سی تے کدوں دیر ہوئی۔",
        "so I can tell when a payment was due and when it was late.",
        "مجھے ہر مہینے پیسے ملتے ہیں",
        "مینوں ہر مہینے پیسے ملدے نیں",
        "I am paid monthly",
    ),
    "weekly_holidays": (
        "چھٹی",
        "چھٹی",
        "day off",
        "chutti",
        "تاکہ چھٹی کے دن کو غیر حاضری نہ سمجھا جائے۔",
        "تاں جو چھٹی دے دن نوں غیر حاضری نہ سمجھیا جاوے۔",
        "so your day off is not counted as an absence.",
        "میری چھٹی جمعہ کو ہوتی ہے",
        "میری چھٹی جمعے نوں ہوندی اے",
        "my day off is Friday",
    ),
    "employer": (
        "آجر",
        "مالک",
        "employer",
        "malik",
        "تاکہ ضرورت ہو تو شکایت کے مسودے میں نام ہو؛ یہ اختیاری ہے۔",
        "تاں جو لوڑ ہووے تے شکایت دے مسودے وچ ناں ہووے؛ ایہہ اپنی مرضی اے۔",
        "so it can go in a complaint draft if you ever need one; it is optional.",
        "میں احمد صاحب کے پاس کام کرتا ہوں",
        "میں احمد صاحب کول کم کردا واں",
        "I work for Mr Ahmed",
    ),
}


def _field_entries() -> list[Entry]:
    out = []
    for field, (ur, pa, en, roman, why_ur, why_pa, why_en, ex_ur, ex_pa, ex_en) in _FIELDS.items():
        out.append(
            Entry(
                id=f"why.{field}",
                topic="profile_question",
                asks=(
                    f"why do you need my {en}",
                    f"why do you ask my {en}",
                    f"mera {roman} kyun",
                    f"آپ میرا {ur} کیوں پوچھتی ہیں",
                    f"{ur} کیوں چاہیے",
                    f"{pa} کیوں چاہیدا",
                ),
                say={
                    "ur": f"میں آپ کا {ur} اس لیے پوچھتا ہوں {why_ur}",
                    "pa": f"میں تہاڈا {pa} ایس لئی پچھدا آں {why_pa}",
                    "en": f"I ask for your {en} {why_en}",
                },
            )
        )
        out.append(
            Entry(
                id=f"change.{field}",
                topic="profile_change",
                asks=(
                    f"how do i change my {en}",
                    f"update my {en}",
                    f"{roman} kaise badlun",
                    f"اپنا {ur} کیسے بدلوں",
                    f"میرا {ur} بدلنا ہے",
                    f"اپنا {pa} کیویں بدلاں",
                ),
                say={
                    "ur": f'بس درست بات بول دیں، جیسے "{ex_ur}"۔ میں تبدیلی دکھا کر آپ کے "جی ہاں" کے بعد ہی محفوظ کروں گا۔',
                    "pa": f'بس ٹھیک گل بول دیو، جیویں "{ex_pa}"۔ میں تبدیلی وکھا کے تہاڈے "جی ہاں" توں بعد ای محفوظ کراں گا۔',
                    "en": f'Just say the right answer, like "{ex_en}". I show you the change and save it only after you '
                    "say yes.",
                },
                action="open_settings",
            )
        )
    return out


def K(id: str, topic: str, asks: list[str], ur: str, pa: str, en: str, *, action: str | None = None) -> Entry:
    return Entry(id=id, topic=topic, asks=tuple(asks), say={"ur": ur, "pa": pa, "en": en}, action=action)


PAY_KINDS = [
    K(
        "record.weekly",
        "wages",
        [
            "how do i record weekly pay",
            "hafte ki ujrat",
            "ہفتہ وار اجرت کیسے درج کروں",
            "ہفتے کے پیسے",
            "ہفتے دے پیسے کیویں لکھواواں",
            "haftay ka poora bhugtan kaise likhun",
        ],
        "ڈائری میں ادائیگی درج کریں، ملی رقم اور تاریخ لکھیں اور ہفتے کی ابتدا اور اختتام چنیں۔ ریکارڈ دیکھ کر تصدیق کریں۔",
        "ڈائری وچ ادائیگی لکھو، ملی رقم تے تاریخ لکھو تے ہفتے دا شروع تے اخیر چنو۔ ریکارڈ ویکھ کے پکا کرو۔",
        "In Diary, add a payment with the received amount and date, plus the first and last days it covers. Review and confirm.",
        action="wage_history",
    ),
    K(
        "record.monthly",
        "wages",
        [
            "how do i record my monthly salary",
            "tankhwah darj",
            "ماہانہ تنخواہ کیسے درج کروں",
            "تنخواہ کی وصولی ڈائری میں کیسے لکھوں؟",
            "تنخواہ کیویں لکھواواں",
            "mahine ki tankhwa ka record kaise karun",
        ],
        "ڈائری میں ادائیگی درج کریں اور قسم «تنخواہ» چنیں۔ ملی رقم، تاریخ اور ادائیگی کی مدت لکھ کر تصدیق کریں۔",
        "ڈائری وچ ادائیگی لکھو تے قسم «تنخواہ» چنو۔ ملی رقم، تاریخ تے ادائیگی دی مدت لکھ کے پکا کرو۔",
        "Add a payment in Diary and choose Salary. Enter the amount received, date and coverage period, then review and confirm.",
        action="wage_history",
    ),
    K(
        "record.piece",
        "wages",
        [
            "how do i record piece work",
            "nag ke hisab se",
            "فی نگ کام کیسے درج کروں",
            "جتنے نگ بنائے",
            "نگاں دا حساب",
            "how do i log pay by the item",
        ],
        "ڈائری میں اصل ملی رقم ادائیگی کے طور پر درج کریں۔ نوٹ میں چاہیں تو یہ بھی لکھیں کہ کتنی چیزیں بنائیں۔",
        "ڈائری وچ اصل ملے پیسے ادائیگی وچ لکھو۔ نوٹ وچ چاہو تے لکھو کنیاں چیزاں بنائیاں۔",
        "Record the amount received as a payment in Diary. You can put the number of pieces in the note.",
        action="wage_history",
    ),
    K(
        "record.hours",
        "wages",
        [
            "how do i record extra hours",
            "zyada ghante",
            "زیادہ گھنٹے کیسے درج کروں",
            "ادائیگی کے ساتھ مزید کام کے گھنٹے کیسے لکھوں؟",
            "ودھ گھنٹے",
            "extra ghantay ujrat ke sath batana",
        ],
        "ڈائری میں «اوور ٹائم» کا ریکارڈ چنیں۔ کام کی تاریخ اور اضافی گھنٹے لکھ کر تصدیق کریں۔",
        "ڈائری وچ «اوور ٹائم» دا ریکارڈ چنو۔ کم دی تاریخ تے ودھو گھنٹے لکھ کے پکا کرو۔",
        "Choose Overtime in the Diary record form. Enter the date and extra hours, then review and confirm.",
        action="attendance",
    ),
    K(
        "record.note",
        "wages",
        [
            "can i add a note",
            "note likhna",
            "نوٹ لکھ سکتا ہوں",
            "ساتھ کوئی بات لکھنی ہے",
            "نوٹ لکھ سکدا واں",
            "adaigi ke sath note kaise jorun",
        ],
        "ڈائری کے ادائیگی والے فارم میں «نوٹ» کے خانے میں مختصر بات لکھیں۔ پھر ریکارڈ دیکھیں اور تصدیق کریں۔",
        "ڈائری دے ادائیگی آلے فارم وچ «نوٹ» دے خانے وچ چھوٹی گل لکھو۔ فیر ریکارڈ ویکھو تے پکا کرو۔",
        "Use the Note field on the Diary payment form. Then review and confirm the record.",
        action="wage_history",
    ),
    K(
        "record.other_job",
        "wages",
        [
            "record pay for my other job",
            "doosre kaam ki dihari",
            "دوسرے کام کی دیہاڑی",
            "دوسری جگہ کے پیسے",
            "دوجے کم دی دیہاڑی",
            "how do i log pay for my second workplace",
        ],
        "ڈائری کے نئے ریکارڈ میں وہ ملازمت چنیں جس کی ادائیگی ملی۔ یا ہوم پر کام چن کر «اجرت درج کریں» دبائیں۔",
        "ڈائری دے نویں ریکارڈ وچ اوہ نوکری چنو جیہدی ادائیگی ملی۔ یا ہوم اُتے کم چن کے «مزدوری لکھو» دباؤ۔",
        "In the new Diary record, pick the job the payment was for. You can also select the job on Home before tapping Record wage.",
        action="wage_history",
    ),
]

FIELDS: list[Entry] = [*_field_entries(), *PAY_KINDS]
