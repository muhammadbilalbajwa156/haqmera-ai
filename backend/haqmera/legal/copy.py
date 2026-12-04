"""Worker-facing rights assessment copy in the four supported locales."""

from haqmera.core.localization import LOCALE_KEYS, Locale

_COPY = {
    "rights_date_needed": (
        "اجرت یا قانون کی جانچ کے لیے ایک تاریخ سال-مہینہ-دن کی شکل میں بتائیں۔",
        "Ujrat ya qanoon ki jaanch ke liye ek tareekh saal-mahina-din ki shakal mein batayein.",
        "مزدوری یا قانون ویکھن لئی اک تریخ سال-مہینہ-دن دی شکل وچ دسو۔",
        "Give one date in YYYY-MM-DD format to check the wage or rule for that day.",
    ),
    "potential_minimum_wage_gap": (
        "اس مدت کے لیے آپ کی طے شدہ شرحِ اجرت {rate} روپے ہے۔ حوالہ دیے گئے "
        "نوٹیفکیشن میں اسی بنیاد پر {minimum} روپے درج ہیں۔ ممکنہ فرق دیکھیں۔",
        "Is muddat ke liye aap ki tay shuda sharah-e-ujrat {rate} rupay hai. Hawala diye gaye "
        "notification mein isi bunyaad par {minimum} rupay darj hain. Mumkin farq dekhein.",
        "ایس مدت لئی تہاڈی طے کیتی مزدوری دی شرح {rate} روپے اے۔ جس نوٹیفکیشن دا "
        "حوالہ دِتا اے، اوہدے وچ ایس حساب نال {minimum} روپے درج نیں۔ ممکنہ فرق ویکھو۔",
        "Your agreed pay rate for this period is PKR {rate}. The cited notice "
        "lists PKR {minimum} for the same pay unit. Check the possible difference.",
    ),
    "potential_daily_hours": (
        "آپ کے ریکارڈ میں {day} کو {hours} گھنٹے درج ہیں۔ حوالہ دی گئی شق "
        "میں {limit} گھنٹے درج ہیں۔ دیکھیں کہ کوئی استثنا لاگو ہوتا ہے یا نہیں۔",
        "Aap ke record mein {day} ko {hours} ghantay darj hain. Hawala di gayi shiq "
        "mein {limit} ghantay darj hain. Dekhein ke koi istisna laagu hota hai ya nahi.",
        "تہاڈے ریکارڈ وچ {day} نوں {hours} گھنٹے درج نیں۔ جس شق دا حوالہ دِتا اے، "
        "اوہدے وچ {limit} گھنٹے درج نیں۔ ویکھو کوئی چھوٹ لاگو ہوندی اے یا نئیں۔",
        "Your record shows {hours} hours on {day}. The cited provision lists {limit} hours. Check whether an "
        "exception applies.",
    ),
    "potential_weekly_hours": (
        "آپ کے ریکارڈ میں {start} سے {end} تک کے ہفتے میں کم از کم "
        "{hours} گھنٹے درج ہیں۔ حوالہ دی گئی شق میں {limit} گھنٹے درج ہیں۔",
        "Aap ke record mein {start} se {end} tak ke haftay mein kam az kam {hours} "
        "ghantay darj hain. Hawala di gayi shiq mein {limit} ghantay darj hain.",
        "تہاڈے ریکارڈ وچ {start} توں {end} تک دے ہفتے لئی گھٹ توں گھٹ {hours} "
        "گھنٹے درج نیں۔ جس شق دا حوالہ دِتا اے، اوہدے وچ {limit} گھنٹے درج نیں۔",
        "Your records show at least {hours} hours in the week from {start} to {end}. The cited provision "
        "lists {limit} hours.",
    ),
    "potential_overtime_rate": (
        "{day} کے لیے اوور ٹائم کی طے شدہ شرح عام شرحِ اجرت سے {rate} گنا ہے۔ "
        "حوالہ دی گئی شق میں عام شرح سے {minimum} گنا درج ہے۔ ممکنہ فرق دیکھیں۔",
        "{day} ke liye overtime ki tay shuda sharah aam sharah-e-ujrat se {rate} guna hai. "
        "Hawala di gayi shiq mein aam sharah se {minimum} guna darj hai. Mumkin farq dekhein.",
        "{day} لئی اوور ٹائم دی طے کیتی شرح عام مزدوری دی شرح توں {rate} گنا اے۔ جس شق "
        "دا حوالہ دِتا اے، اوہدے وچ عام شرح توں {minimum} گنا درج اے۔ ممکنہ فرق ویکھو۔",
        "For {day}, the agreed overtime rate is {rate} times the regular rate. The cited "
        "provision specifies {minimum} times the regular rate. Check the possible difference.",
    ),
    "overtime_record_gap": (
        "{day} کو درج گھنٹے طے شدہ گھنٹوں سے زیادہ ہیں۔ اوور ٹائم کا ریکارڈ دیکھیں۔",
        "{day} ko darj ghantay tay shuda ghanton se zyada hain. Overtime ka record dekhein.",
        "{day} نوں درج گھنٹے طے کیتے گھنٹیاں توں ودھ سن۔ اوور ٹائم دا ریکارڈ ویکھو۔",
        "Recorded hours exceeded agreed hours on {day}. Check the overtime record.",
    ),
    "possible_duplicate_payment": (
        "ممکن ہے ایک ہی ادائیگی ایک سے زیادہ بار درج ہوئی ہو۔ رسیدیں دیکھیں۔",
        "Mumkin hai ek hi adaigi ek se zyada baar darj hui ho. Raseedein dekhein.",
        "ہو سکدا اے کہ اکّو ادائیگی اک توں ودھ واری درج ہوئی ہووے۔ رسیداں ویکھو۔",
        "A payment may have been recorded more than once. Check the receipts.",
    ),
    "payment_period_unknown": (
        "درج کریں کہ یہ ادائیگی کام کی کس مدت کے لیے تھی۔",
        "Darj karein ke yeh adaigi kaam ki kis muddat ke liye thi.",
        "درج کرو کہ ایہہ ادائیگی کم دی کیہڑی مدت لئی سی۔",
        "Record the work period this payment was for.",
    ),
    "deduction_details_missing": (
        "ریکارڈ میں کٹوتی کی تفصیل نامکمل ہے۔ وجہ اور رقم دیکھیں۔",
        "Record mein katoti ki tafseel namukammal hai. Wajah aur raqam dekhein.",
        "ریکارڈ وچ کٹوتی دی تفصیل پوری نئیں۔ وجہ تے رقم ویکھو۔",
        "The deduction details are incomplete. Check the reason and amount.",
    ),
    "payment_record_missing": (
        "اس مدت کی کوئی ادائیگی درج نہیں ہے۔ اگر رقم ملی تھی تو رسید درج کریں۔",
        "Is muddat ki koi adaigi darj nahi hai. Agar raqam mili thi to raseed darj karein.",
        "ایس مدت دی کوئی ادائیگی درج نئیں۔ جے رقم ملی سی تے رسید درج کرو۔",
        "There is no payment recorded for this period. Add the receipt if you were paid.",
    ),
    "overdue_payment_record_missing": (
        "ادائیگی کی طے شدہ تاریخ {due} تھی۔ اس مدت کی کوئی ادائیگی درج نہیں ہے۔ اپنی رسیدیں دیکھیں۔",
        "Adaigi ki tay shuda tareekh {due} thi. Is muddat ki koi adaigi darj nahi hai. Apni raseedein dekhein.",
        "ادائیگی دی طے کیتی تاریخ {due} سی۔ ایس مدت دی کوئی ادائیگی درج نئیں۔ اپنی رسیداں ویکھو۔",
        "The agreed payday was {due}. There is no payment recorded for this period. Check your receipts.",
    ),
    "contractual_balance": (
        "درج ادائیگیاں طے شدہ شرائط کے مطابق بننے والی رقم سے {amount} روپے کم ہیں۔ اجرت کی مدت اور رسیدیں دیکھیں۔",
        "Darj adaigiyan tay shuda sharait ke mutabiq bannay wali raqam se "
        "{amount} rupay kam hain. Ujrat ki muddat aur raseedein dekhein.",
        "درج ادائیگیاں طے کیتیاں شرطاں دے حساب نال بنن والی رقم "
        "توں {amount} روپے گھٹ نیں۔ مزدوری دی مدت تے رسیداں ویکھو۔",
        "The recorded payments are PKR {amount} below the amount calculated from your agreed terms. Review "
        "the pay period and receipts.",
    ),
    "contractual_payment_after_payday": (
        "آپ کے ریکارڈ میں ادائیگی طے شدہ تاریخ کے بعد کی ہے۔ مثلاً "
        "ایک ادائیگی {paid} کو ہوئی، جبکہ اس کی طے شدہ تاریخ {due} تھی۔",
        "Aap ke record mein adaigi tay shuda tareekh ke baad ki hai. Maslan "
        "ek adaigi {paid} ko hui, jabke us ki tay shuda tareekh {due} thi.",
        "تہاڈے ریکارڈ وچ ادائیگی طے کیتی تاریخ توں بعد دی اے۔ مثلاً "
        "اک ادائیگی {paid} نوں ہوئی، جدکہ اوہدی طے کیتی تاریخ {due} سی۔",
        "Your records show payment after an agreed payday. For example, one payment was on {paid}, due on {due}.",
    ),
    "potential_late_payment": (
        "ممکن ہے ادائیگی دیر سے ہوئی ہو۔ ایک ادائیگی {paid} کو "
        "ہوئی۔ حوالہ دی گئی شق کے مطابق ممکنہ آخری تاریخ {due} تھی۔",
        "Mumkin hai adaigi der se hui ho. Ek adaigi {paid} ko hui. "
        "Hawala di gayi shiq ke mutabiq mumkin aakhri tareekh {due} thi.",
        "ہو سکدا اے ادائیگی دیر نال ہوئی ہووے۔ اک ادائیگی {paid} نوں ہوئی۔ "
        "جس شق دا حوالہ دِتا اے، اوہدے مطابق ممکنہ آخری تاریخ {due} سی۔",
        "Payment may have been late. One payment was made on {paid}. "
        "The cited provision suggests a possible deadline of {due}.",
    ),
    "verified_minimum_wage": (
        "اس جگہ اور تاریخ کے لیے تصدیق شدہ کم از کم اجرت دستیاب نہیں۔",
        "Is jagah aur tareekh ke liye tasdeeq shuda kam az kam ujrat dastiyab nahi.",
        "ایس تھاں تے تاریخ لئی تصدیق شدہ گھٹ توں گھٹ مزدوری دستیاب نئیں۔",
        "A verified minimum wage is unavailable for this place and date.",
    ),
    "minimum_wage_coverage": (
        "کم از کم اجرت کے نوٹیفکیشن سے واضح نہیں ہوتا کہ وہ اس کام پر لاگو ہوتا ہے یا نہیں۔",
        "Kam az kam ujrat ke notification se wazeh nahi hota ke woh is kaam par laagu hota hai ya nahi.",
        "گھٹ توں گھٹ مزدوری دے نوٹیفکیشن توں پتا نئیں لگدا کہ اوہ ایس کم اُتے لاگو ہوندا اے یا نئیں۔",
        "The minimum-wage notice does not establish coverage for this job.",
    ),
    "comparable_pay_basis": (
        "شرحوں کا موازنہ کرنے سے پہلے کام کے دن، گھنٹے اور اجرت کی بنیاد دیکھیں۔",
        "Sharhon ka muqabla karne se pehle kaam ke din, ghantay aur ujrat ki bunyaad dekhein.",
        "شرحاں دا موازنہ کرن توں پہلاں کم دے دن، گھنٹے تے مزدوری دی بنیاد ویکھو۔",
        "Check the working days, hours and pay unit before comparing rates.",
    ),
    "verified_working_hours": (
        "اس کام اور تاریخ کے لیے کام کے اوقات کی تصدیق شدہ حد دستیاب نہیں۔",
        "Is kaam aur tareekh ke liye kaam ke auqat ki tasdeeq shuda hadd dastiyab nahi.",
        "ایس کم تے تاریخ لئی کم دے گھنٹیاں دی تصدیق شدہ حد دستیاب نئیں۔",
        "A verified working-hours limit is unavailable for this job and date.",
    ),
    "recorded_hours": (
        "جن دنوں آپ نے کام کیا، ان دنوں کے کام کے اصل گھنٹے درج کریں۔",
        "Jin dinon aap ne kaam kiya, un dinon ke kaam ke asal ghantay darj karein.",
        "جیہناں دناں تسی کم کیتا، اوہناں دناں دے کم دے اصل گھنٹے درج کرو۔",
        "Record the actual hours for the days you worked.",
    ),
    "verified_overtime_rate": (
        "اس کام اور تاریخ کے لیے اوور ٹائم کی تصدیق شدہ شرح دستیاب نہیں۔",
        "Is kaam aur tareekh ke liye overtime ki tasdeeq shuda sharah dastiyab nahi.",
        "ایس کم تے تاریخ لئی اوور ٹائم دی تصدیق شدہ شرح دستیاب نئیں۔",
        "A verified overtime rate is unavailable for this job and date.",
    ),
    "agreed_overtime_rate": (
        "اگر اوور ٹائم کی شرح طے ہوئی تھی تو اسے درج کریں۔",
        "Agar overtime ki sharah tay hui thi to usay darj karein.",
        "جے اوور ٹائم دی شرح طے ہوئی سی تے اوہ درج کرو۔",
        "Record the agreed overtime rate if you have one.",
    ),
    "verified_overtime_trigger": (
        "یہ اوور ٹائم شرح جس حد پر لاگو ہوتی ہے، اس کی تصدیق دستیاب نہیں۔",
        "Yeh overtime sharah jis hadd par laagu hoti hai, us ki tasdeeq dastiyab nahi.",
        "اوور ٹائم دی ایہہ شرح جیہڑی حد تے لاگو ہوندی اے، اوہدی تصدیق دستیاب نئیں۔",
        "I don’t have a verified threshold for when this overtime rate applies.",
    ),
    "complete_ledger": (
        "اجرت کا ریکارڈ نامکمل ہے۔ کام، اجرت کی شرحوں اور ادائیگیوں کی تفصیل دیکھیں۔",
        "Ujrat ka record namukammal hai. Kaam, ujrat ki sharhon aur adaigiyon ki tafseel dekhein.",
        "مزدوری دا ریکارڈ پورا نئیں۔ کم، مزدوری دیاں شرحاں تے ادائیگیاں دی تفصیل ویکھو۔",
        "The wage ledger is incomplete. Check work, rates and payments.",
    ),
    "employment_terms": (
        "اس مدت کی طے شدہ اجرت اور کام کی شرائط درج کریں۔",
        "Is muddat ki tay shuda ujrat aur kaam ki sharait darj karein.",
        "ایس مدت دی طے ہوئی اجرت تے کم دیاں شرطاں درج کرو۔",
        "Record the agreed pay and work terms for this period.",
    ),
    "work_jurisdiction": (
        "کام کی جگہ کا صوبہ یا ضلع درج کریں۔",
        "Kaam ki jagah ka sooba ya zila darj karein.",
        "کم والی تھاں دا صوبہ یا ضلع درج کرو۔",
        "Record the province or district where you work.",
    ),
    "workplace_type": (
        "کام کی جگہ کی قسم واضح کریں، جیسے گھر، کارخانہ یا دکان۔",
        "Kaam ki jagah ki qisam wazeh karein, jaise ghar, karkhana ya dukaan.",
        "کم والی تھاں دی قسم دسو، جیویں گھر، کارخانہ یا دکان۔",
        "Clarify the workplace type, such as a household, factory or shop.",
    ),
    "employment_ledger": (
        "اس کام اور مدت کے لیے اجرت کا ریکارڈ درکار ہے۔",
        "Is kaam aur muddat ke liye ujrat ka record darkar hai.",
        "ایس کم تے مدت لئی مزدوری دا ریکارڈ چاہیدا اے۔",
        "The wage ledger for this job and period is needed.",
    ),
    "agreed_payday": (
        "اگر ادائیگی کا دن طے ہے تو اسے درج کریں۔",
        "Agar adaigi ka din tay hai to usay darj karein.",
        "جے ادائیگی دا دن طے اے تے اوہ درج کرو۔",
        "Record your agreed payday if you have one.",
    ),
    "verified_payment_timing": (
        "اس کام اور تاریخ کے لیے ادائیگی کی تصدیق شدہ قانونی آخری تاریخ دستیاب نہیں۔",
        "Is kaam aur tareekh ke liye adaigi ki tasdeeq shuda qanooni aakhri tareekh dastiyab nahi.",
        "ایس کم تے تاریخ لئی ادائیگی دی تصدیق شدہ قانونی آخری تاریخ دستیاب نئیں۔",
        "A verified legal payment deadline is unavailable for this job and date.",
    ),
    "review_missing_info": (
        "رہ جانے والی معلومات دیکھیں۔",
        "Reh janay wali maloomat dekhein.",
        "رہ گئی معلومات ویکھو۔",
        "Review the missing information.",
    ),
    "review_diary_records": (
        "اپنی ڈائری، ادائیگیوں اور رسیدوں کا جائزہ لیں۔",
        "Apni diary, adaigiyon aur raseedon ka jaiza lein.",
        "اپنی ڈائری، ادائیگیاں تے رسیداں ویکھو۔",
        "Check your diary, payments and receipts.",
    ),
    "review_cited_provisions": (
        "جن شقوں کا حوالہ دیا گیا ہے انہیں دیکھیں اور ضرورت ہو تو کسی اہل مشیر سے بات کریں۔",
        "Jin shiqon ka hawala diya gaya hai unhein dekhein aur zaroorat ho to kisi ahal musheer se baat karein.",
        "جیہڑیاں شقاں دا حوالہ دِتا اے اوہ ویکھو، تے جے لوڑ ہووے تاں کسے اہل صلاح کار نال گل کرو۔",
        "Review the cited provisions and speak to a qualified adviser if needed.",
    ),
    "ask_immediate_danger": (
        "کیا آپ کو فوری خطرہ ہے؟",
        "Kya aap ko fori khatra hai?",
        "کی تہانوں ایس ویلے فوری خطرہ اے؟",
        "Are you in immediate danger?",
    ),
    "ask_documents_withheld": (
        "کیا کسی نے آپ کے اصل شناختی کاغذات روک رکھے ہیں؟",
        "Kya kisi ne aap ke asal shanakhti kaghzaat rok rakhay hain?",
        "کی کسے نے تہاڈے اصلی شناختی کاغذ روک رکھے نیں؟",
        "Is anyone keeping your original identity documents from you?",
    ),
    "ask_movement_restricted": (
        "کیا کوئی آپ کو کام کی جگہ سے جانے سے روک رہا ہے؟",
        "Kya koi aap ko kaam ki jagah se janay se rok raha hai?",
        "کی کوئی تہانوں کم والی تھاں توں جان توں روک ریا اے؟",
        "Is anyone preventing you from leaving the workplace?",
    ),
    "ask_debt_coercion": (
        "کیا آپ کا آجر یا ٹھیکیدار قرض کا دباؤ ڈال کر آپ کو جانے سے "
        "روکتا ہے، آپ کی اجرت روک لیتا ہے یا آپ سے زبردستی کام کرواتا ہے؟",
        "Kya aap ka aajir ya thekedar qarz ka dabao daal kar aap ko janay se "
        "rokta hai, aap ki ujrat rok leta hai ya aap se zabardasti kaam karwata hai?",
        "کی تہاڈا کم دین والا یا ٹھیکیدار قرضے دا دباؤ پا کے تہانوں جان توں "
        "روکدا اے، تہاڈی مزدوری روک لیندا اے یا تہاڈے توں زبردستی کم کرواندا اے؟",
        "Is your employer or contractor using a debt to stop you from leaving, withhold your pay or force you to work?",
    ),
    "reach_safety": (
        "اگر خطرہ بڑھائے بغیر ممکن ہو تو کسی زیادہ محفوظ جگہ جائیں۔",
        "Agar khatra barhaye baghair mumkin ho to kisi zyada mehfooz jagah jayein.",
        "جے خطرہ ودھائے بغیر ممکن ہووے تاں کسے ہور محفوظ تھاں تے چلے جاؤ۔",
        "Move to a safer place if you can do so safely.",
    ),
    "seek_emergency_help": (
        "اگر محفوظ ہو تو ہنگامی مدد لیں یا کسی بھروسہ مند شخص سے کہیں کہ وہ مدد بلائے۔",
        "Agar mehfooz ho to hangami madad lein ya kisi bharosaymand shakhs se kahein ke woh madad bulaye.",
        "جے محفوظ ہووے تے ہنگامی مدد لو یا کسے بھروسے والے بندے نوں مدد سدن لئی آکھو۔",
        "If it is safe, contact emergency help or ask someone you trust to call for you.",
    ),
    "discuss_support_options": (
        "اگر ایسا کرنا محفوظ ہو تو متعلقہ ادارے یا قانونی مشیر سے پوچھیں کہ آپ کے پاس کیا راستے ہیں۔",
        "Agar aisa karna mehfooz ho to mutaliqa idaray ya qanooni musheer se poochein ke aap ke paas kya rastay hain.",
        "جے ایہہ کرنا محفوظ ہووے تاں متعلقہ ادارے یا قانونی صلاح کار توں پچھو کہ تہاڈے کول کیہڑے رستے نیں۔",
        "If it is safe, ask a relevant service or legal adviser what options are available to you.",
    ),
    "review_work_records": (
        "کام کیے گئے دن، طے شدہ اجرت اور رسیدیں دیکھیں۔",
        "Kaam kiye gaye din, tay shuda ujrat aur raseedein dekhein.",
        "جیہڑے دن تسی کم کیتا، اوہ دن، طے کیتی مزدوری تے رسیداں ویکھو۔",
        "Review the days worked, agreed pay and receipts.",
    ),
    "review_harassment_options": (
        "اگر ایسا کرنا محفوظ ہو تو کام کی جگہ کی انکوائری کمیٹی یا متعلقہ محتسب سے پوچھیں کہ آپ کے پاس کیا راستے ہیں۔",
        "Agar aisa karna mehfooz ho to kaam ki jagah ki inquiry committee "
        "ya mutaliqa mohtasib se poochein ke aap ke paas kya rastay hain.",
        "جے ایہہ کرنا محفوظ ہووے تاں کم والی تھاں دی انکوائری "
        "کمیٹی یا متعلقہ محتسب توں پچھو کہ تہاڈے کول کیہڑے رستے نیں۔",
        "If it is safe, ask the workplace inquiry committee or the relevant ombudsperson about your options.",
    ),
    "share_work_location": (
        "قریبی مدد تلاش کرنے کے لیے بتائیں کہ آپ کس صوبے میں کام کرتے ہیں۔",
        "Qareebi madad talash karne ke liye batayein ke aap kis soobay mein kaam karte hain.",
        "نیڑے مدد لبھن لئی دسو تسی کیہڑے صوبے وچ کم کردے او۔",
        "Share the province where you work to find local help.",
    ),
    "contact_trusted_person": (
        "اگر محفوظ ہو تو کسی بھروسہ مند شخص سے بات کریں۔",
        "Agar mehfooz ho to kisi bharosaymand shakhs se baat karein.",
        "جے محفوظ ہووے تے کسے بھروسے والے بندے نال گل کرو۔",
        "Talk to someone you trust if it is safe.",
    ),
    "document_only_if_safe": (
        "جو کچھ ہوا اسے صرف تب لکھیں جب ایسا کرنا محفوظ ہو۔",
        "Jo kuch hua usay sirf tab likhein jab aisa karna mehfooz ho.",
        "جیہڑا کجھ ہویا اوہ صرف اوہدوں درج کرو جدوں ایہہ کرنا محفوظ ہووے۔",
        "Document what happened only when it is safe.",
    ),
    "keep_private_copies": (
        "نقول ایسی محفوظ جگہ رکھیں جہاں دوسرے ان تک نہ پہنچ سکیں۔",
        "Nuqool aisi mehfooz jagah rakhein jahan doosray un tak na pohanch sakein.",
        "نقلاں اجیہی محفوظ تھاں رکھو جتھے ہور بندے اوہناں تک نہ پہنچ سکن۔",
        "Keep copies somewhere private where others cannot access them.",
    ),
    "save_wage_records": (
        "اگر آپ کے پاس رسیدیں، اجرت کی پرچیاں یا ادائیگی کے پیغامات ہیں تو انہیں سنبھال کر رکھیں۔",
        "Agar aap ke paas raseedein, ujrat ki parchiyan ya adaigi ke paigham hain to unhein sambhaal kar rakhein.",
        "جے تہاڈے کول رسیداں، مزدوری دیاں پرچیاں یا ادائیگی دے سنیہے نیں تاں اوہناں نوں سانبھ کے رکھو۔",
        "Save receipts, payslips and payment messages if you have them.",
    ),
    "record_incident_details": (
        "اگر محفوظ ہو تو واقعے کی تاریخ اور مختصر تفصیل لکھ لیں۔",
        "Agar mehfooz ho to waqia ki tareekh aur mukhtasar tafseel likh lein.",
        "جے محفوظ ہووے تے واقعے دی تاریخ تے تھوڑی جیہی تفصیل لکھ لو۔",
        "If it is safe, note the date and a short description of what happened.",
    ),
}


def render_copy(locale: Locale | str, key: str, **values: object) -> str:
    language_key = locale.key if isinstance(locale, Locale) else locale
    return _COPY[key][LOCALE_KEYS.index(language_key)].format(**values)
