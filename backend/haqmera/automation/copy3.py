"""Worker-facing HaqDiary copy in Urdu, Roman Urdu, Shahmukhi Punjabi and English."""

from haqmera.core.localization import LOCALE_KEYS, Locale, money
from haqmera.schemas.diary import Alert, AlertKind, AlertView, Notification, ReminderKind


def pick(variants: tuple[str, str, str, str], locale: Locale | str) -> str:
    return variants[LOCALE_KEYS.index(locale.key if isinstance(locale, Locale) else locale)]


ALERT_COPY = {
    AlertKind.UNDERPAYMENT: (
        ("اجرت میں فرق", "Ujrat mein farq", "مزدوری وچ فرق", "Pay difference"),
        (
            "آپ کے ریکارڈ کے مطابق اس مدت کی درج ادائیگیاں طے شدہ اجرت سے کم ہیں۔",
            "Aap ke record ke mutabiq is muddat ki darj adaigiyan tay shuda ujrat se kam hain.",
            "تہاڈے ریکارڈ دے حساب نال ایس مدت دیاں درج ادائیگیاں طے شدہ مزدوری توں گھٹ نیں۔",
            "According to your records, payments for this period are below the agreed pay.",
        ),
    ),
    AlertKind.CONSECUTIVE_UNDERPAYMENT: (
        (
            "کئی دنوں کی اجرت میں فرق",
            "Kayi dinon ki ujrat mein farq",
            "کئی دناں دی مزدوری وچ فرق",
            "Pay difference over several days",
        ),
        (
            "آپ کے ریکارڈ کے مطابق مسلسل کم از کم تین کام کے دنوں کی اجرت طے شدہ شرح سے کم تھی۔",
            "Aap ke record ke mutabiq musalsal kam az kam teen kaam ke dinon ki ujrat tay shuda sharah se kam thi.",
            "تہاڈے ریکارڈ دے حساب نال لگاتار گھٹ توں گھٹ تن کم دے دناں دی مزدوری طے کیتی شرح توں گھٹ سی۔",
            "According to your records, pay was below the agreed rate for at least three consecutive workdays.",
        ),
    ),
    AlertKind.MISSING_SALARY: (
        ("تنخواہ کا ریکارڈ", "Tankhwah ka record", "تنخواہ دا ریکارڈ", "Salary record"),
        (
            "تنخواہ کی طے شدہ تاریخ گزر گئی ہے اور اس کی ادائیگی درج نہیں ہے۔",
            "Tankhwah ki tay shuda tareekh guzar gayi hai aur us ki adaigi darj nahi hai.",
            "تنخواہ دی طے شدہ تاریخ لنگھ گئی اے تے اوہدی ادائیگی درج نئیں ہوئی۔",
            "The agreed payday has passed and there is no salary payment recorded.",
        ),
    ),
    AlertKind.REPEATED_PARTIAL: (
        ("جزوی ادائیگیاں", "Juzvi adaigiyan", "جزوی ادائیگیاں", "Partial payments"),
        (
            "اس مدت میں ایک سے زیادہ جزوی ادائیگیاں درج ہیں۔",
            "Is muddat mein ek se zyada juzvi adaigiyan darj hain.",
            "ایس مدت وچ اک توں ودھ جزوی ادائیگیاں درج نیں۔",
            "More than one partial payment is recorded for this period.",
        ),
    ),
    AlertKind.UNEXPLAINED_DEDUCTION: (
        (
            "کٹوتی کی وجہ درج نہیں",
            "Katoti ki wajah darj nahi",
            "کٹوتی دی وجہ درج نئیں",
            "Deduction with no recorded reason",
        ),
        (
            "ریکارڈ میں کٹوتی درج ہے، مگر اس کی وجہ درج نہیں ہے۔",
            "Record mein katoti darj hai, magar is ki wajah darj nahi hai.",
            "ریکارڈ وچ کٹوتی درج اے، پر اوہدی وجہ درج نئیں۔",
            "The record shows a deduction, but gives no reason for it.",
        ),
    ),
    AlertKind.OVERTIME_DISCREPANCY: (
        (
            "اوور ٹائم کی اجرت میں فرق",
            "Overtime ki ujrat mein farq",
            "اوور ٹائم دی مزدوری وچ فرق",
            "Overtime pay difference",
        ),
        (
            "درج اجرت اور اوور ٹائم سمیت طے شدہ رقم میں فرق ہے۔",
            "Darj ujrat aur overtime samet tay shuda raqam mein farq hai.",
            "درج مزدوری تے اوور ٹائم سمیت طے کیتی رقم وچ فرق اے۔",
            "The recorded pay differs from the agreed amount with overtime included.",
        ),
    ),
    AlertKind.OUTSTANDING_CARRIED: (
        (
            "پچھلی مدت کی بقایا اجرت",
            "Pichli muddat ki baqaya ujrat",
            "پچھلی مدت دی بقایا مزدوری",
            "Earlier outstanding pay",
        ),
        (
            "آپ کے ریکارڈ کے مطابق پچھلی مدت کی کچھ اجرت بقایا ہے۔",
            "Aap ke record ke mutabiq pichli muddat ki kuch ujrat baqaya hai.",
            "تہاڈے ریکارڈ دے حساب نال پچھلی مدت دی کجھ مزدوری ہجے باقی اے۔",
            "Your records show some pay still outstanding from an earlier period.",
        ),
    ),
    AlertKind.MISSING_RECORDS: (
        (
            "کچھ ریکارڈ موجود نہیں ہیں",
            "Kuch record maujood nahi hain",
            "کجھ ریکارڈ موجود نئیں",
            "Some records are missing",
        ),
        (
            "کچھ طے شدہ کام کے دنوں کا ریکارڈ موجود نہیں ہے۔",
            "Kuch tay shuda kaam ke dinon ka record maujood nahi hai.",
            "کجھ طے شدہ کم دے دناں دا ریکارڈ موجود نئیں۔",
            "There are no records for some scheduled workdays.",
        ),
    ),
}
HELP = (
    "کیا آپ کو یہ معاملہ دیکھنے میں مدد چاہیے؟",
    "Kya aap ko yeh maamla dekhne mein madad chahiye?",
    "کی تہانوں ایس معاملے نوں ویکھن وچ مدد چاہیدی اے؟",
    "Would you like help reviewing this?",
)
CALCULATED_DIFFERENCE = (
    "حساب کے مطابق فرق {amount} روپے ہے۔",
    "Hisaab ke mutabiq farq {amount} rupay hai.",
    "حساب دے مطابق فرق {amount} روپے اے۔",
    "The calculated difference is Rs {amount}.",
)
RECORDED_ALERT_TOTAL = {
    AlertKind.REPEATED_PARTIAL: (
        "درج جزوی ادائیگیوں کا مجموعہ {amount} روپے ہے۔",
        "Darj juzvi adaigiyon ka majmooa {amount} rupay hai.",
        "درج جزوی ادائیگیاں دا کل حساب {amount} روپے اے۔",
        "Recorded partial payments total Rs {amount}.",
    ),
    AlertKind.UNEXPLAINED_DEDUCTION: (
        "درج کٹوتیوں کا مجموعہ {amount} روپے ہے۔",
        "Darj katotiyon ka majmooa {amount} rupay hai.",
        "درج کٹوتیاں دا کل حساب {amount} روپے اے۔",
        "Recorded deductions total Rs {amount}.",
    ),
}
GREETING = {
    "today_received": (
        "آج کی درج ادائیگیوں کا مجموعہ {amount} روپے ہے۔",
        "Aaj ki darj adaigiyon ka majmooa {amount} rupay hai.",
        "اج دیاں درج ادائیگیاں دا کل حساب {amount} روپے اے۔",
        "Today’s recorded payments total Rs {amount}.",
    ),
    "month_received": (
        "اس مہینے کی درج ادائیگیوں کا مجموعہ {amount} روپے ہے۔",
        "Is mahinay ki darj adaigiyon ka majmooa {amount} rupay hai.",
        "ایس مہینے دیاں درج ادائیگیاں دا کل حساب {amount} روپے اے۔",
        "This month’s recorded payments total Rs {amount}.",
    ),
    "outstanding": (
        "آپ کے ریکارڈ کے مطابق اس مہینے کی بقایا رقم {amount} روپے بنتی ہے۔",
        "Aap ke record ke mutabiq is mahinay ki baqaya raqam {amount} rupay banti hai.",
        "تہاڈے ریکارڈ دے حساب نال ایس مہینے دے {amount} روپے باقی نیں۔",
        "According to your records, Rs {amount} is outstanding this month.",
    ),
    "next_payday": (
        "اجرت کی ادائیگی کی اگلی طے شدہ تاریخ {date} ہے۔",
        "Ujrat ki adaigi ki agli tay shuda tareekh {date} hai.",
        "مزدوری دی ادائیگی دی اگلی طے شدہ تاریخ {date} اے۔",
        "Your next agreed payday is {date}.",
    ),
}
REVIEW_LABEL = ("ریکارڈ دیکھیں", "Record dekhein", "ریکارڈ ویکھو", "Review records")
DISPUTE_LABEL = ("مدد لیں", "Madad lein", "مدد لو", "Get help")
DIARY_PARTIAL_SAVE = (
    "آپ کے کام کا ریکارڈ محفوظ ہو گیا۔ ہم تصدیق نہیں کر سکے کہ ادائیگی کا ریکارڈ محفوظ ہوا یا نہیں۔ اپنی ڈائری دیکھیں۔",
    "Aap ke kaam ka record mehfooz ho gaya. "
    "Hum tasdeeq nahi kar sake ke adaigi ka record mehfooz hua ya nahi. Apni diary dekhein.",
    "تہاڈے کم دا ریکارڈ محفوظ ہو گیا۔ "
    "اسیں تصدیق نئیں کر سکے کہ ادائیگی دا ریکارڈ محفوظ ہویا یا نئیں۔ اپنی ڈائری ویکھو۔",
    "Your work was recorded. We couldn't verify that your payment was saved. Check your diary.",
)
COMPLAINT_COMING = (
    "اجرت کے تنازعے پر شکایت تیار کرنے میں جلد مدد دستیاب ہوگی۔",
    "Ujrat ke tanazay par shikayat tayyar karne mein jald madad dastiyab hogi.",
    "مزدوری دے جھگڑے بارے شکایت تیار کرن لئی مدد چھیتی ملے گی۔",
    "Help with preparing a complaint about a pay dispute is coming soon.",
)


def render_alert(alert: Alert, locale: Locale | str) -> AlertView:
    title, body = ALERT_COPY[alert.kind]
    parts = [pick(body, locale)]
    if alert.amount_pkr is not None:
        amount_copy = RECORDED_ALERT_TOTAL.get(alert.kind, CALCULATED_DIFFERENCE)
        parts.append(pick(amount_copy, locale).format(amount=money(alert.amount_pkr)))
    parts.append(pick(HELP, locale))
    return AlertView(
        **alert.model_dump(),
        title=pick(title, locale),
        message=" ".join(parts),
        actions=[
            {"action": "open_diary", "label": pick(REVIEW_LABEL, locale)},
            {"action": "dispute_help", "label": pick(DISPUTE_LABEL, locale)},
        ],
    )


REMINDER_COPY = {
    ReminderKind.DAILY_RECORD: (
        ("آج کا ریکارڈ", "Aaj ka record", "اج دا ریکارڈ", "Today's record"),
        (
            "جب آپ تیار ہوں تو آج کے کام یا ادائیگیوں کی تفصیل درج کریں۔",
            "Jab aap tayyar hon to aaj ke kaam ya adaigiyon ki tafseel darj karein.",
            "جدوں تسی تیار ہوؤ، اج دے کم یا ادائیگیاں دی تفصیل درج کرو۔",
            "Record today's work or payments when you're ready.",
        ),
    ),
    ReminderKind.MISSING_RECORDS: (
        ("نامکمل ریکارڈ", "Namukammal record", "ادھورا ریکارڈ", "Missing records"),
        (
            "اپنی ڈائری میں وہ دن دیکھیں جن کا ریکارڈ موجود نہیں ہے۔",
            "Apni diary mein woh din dekhein jin ka record maujood nahi hai.",
            "اپنی ڈائری وچ اوہ دن ویکھو جیہناں دا ریکارڈ موجود نئیں۔",
            "Check your diary for days with no records.",
        ),
    ),
    ReminderKind.SALARY_UPCOMING: (
        (
            "اجرت کی ادائیگی کی تاریخ قریب ہے",
            "Ujrat ki adaigi ki tareekh qareeb hai",
            "مزدوری دی ادائیگی دا دن نیڑے اے",
            "Payday is coming up",
        ),
        (
            "اجرت کی ادائیگی کی طے شدہ تاریخ اپنی ڈائری میں دیکھیں۔",
            "Ujrat ki adaigi ki tay shuda tareekh apni diary mein dekhein.",
            "مزدوری دی ادائیگی دی طے شدہ تاریخ اپنی ڈائری وچ ویکھو۔",
            "Check your diary for your agreed payday.",
        ),
    ),
    ReminderKind.SALARY_OVERDUE: ALERT_COPY[AlertKind.MISSING_SALARY],
    ReminderKind.PAYMENT_FOLLOWUP: (
        ("ادائیگی کی یاد دہانی", "Adaigi ki yaad dehani", "ادائیگی دی یاد دہانی", "Payment follow-up"),
        (
            "بقایا ادائیگیوں کے لیے اپنا ریکارڈ دیکھیں۔",
            "Baqaya adaigiyon ke liye apna record dekhein.",
            "بقایا ادائیگیاں لئی اپنا ریکارڈ ویکھو۔",
            "Check your records for outstanding payments.",
        ),
    ),
    ReminderKind.WEEKLY_SUMMARY: (
        ("ہفتے کا حساب", "Haftay ka hisaab", "ہفتے دا حساب", "Weekly summary"),
        (
            "ڈائری میں ہفتے کے کام اور ادائیگیاں دیکھ لیں۔",
            "Diary mein haftay ke kaam aur adaigiyan dekh lein.",
            "ڈائری وچ ہفتے دا کم تے ادائیگیاں ویکھ لو۔",
            "Review the week's work and payments in your diary.",
        ),
    ),
    ReminderKind.MONTHLY_SUMMARY: (
        ("مہینے کا حساب", "Mahinay ka hisaab", "مہینے دا حساب", "Monthly summary"),
        (
            "ڈائری میں مہینے کے کام اور ادائیگیاں دیکھ لیں۔",
            "Diary mein mahinay ke kaam aur adaigiyan dekh lein.",
            "ڈائری وچ مہینے دا کم تے ادائیگیاں ویکھ لو۔",
            "Review the month's work and payments in your diary.",
        ),
    ),
}


def render_notification(n: Notification, locale: Locale | str) -> dict[str, str]:
    table = ALERT_COPY if n.source == "alert" else REMINDER_COPY
    key = n.message_key.removeprefix(f"{n.source}.").removeprefix(f"{n.source}_")
    template = table.get(key)
    if template is None:
        template = (
            ("آپ کی ڈائری", "Aap ki diary", "تہاڈی ڈائری", "Your diary"),
            (
                "اپنی ڈائری دیکھ لیں۔",
                "Apni diary dekh lein.",
                "اپنی ڈائری ویکھ لو۔",
                "Check your diary for details.",
            ),
        )
    title, body = template
    message = pick(body, locale)
    if n.source == "alert":
        message = f"{message} {pick(HELP, locale)}"
    return {"title": pick(title, locale), "body": message}
