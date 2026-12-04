# ruff: noqa: E501 - reviewed catalogue text in Urdu and Punjabi reads best unwrapped
"""The product knowledge entries. Each answer is fixed, reviewed text in Urdu, Shahmukhi Punjabi and English.

Answers describe only what the app really does. They never state a law, a wage rate, a phone number or an
office that is not in the app's verified sources; rights questions go to the Rights & Resolution agent.
Native-speaker review is still required before launch, like the rest of the catalogue (copy.py).
"""

from __future__ import annotations

from haqmera.assistant.knowledge import Entry
from haqmera.assistant.knowledge.entries_dashboard import DASHBOARD
from haqmera.assistant.knowledge.entries_faq import FAQ
from haqmera.assistant.knowledge.entries_fields import FIELDS
from haqmera.assistant.knowledge.entries_more import MORE
from haqmera.assistant.knowledge.entries_profile import PROFILE
from haqmera.assistant.knowledge.entries_screens import SCREENS_ALL
from haqmera.assistant.knowledge.entries_settings import SETTINGS


def K(
    id: str, topic: str, asks: list[str], ur: str, pa: str, en: str, *, action: str | None = None, fast: bool = True
) -> Entry:
    return Entry(id=id, topic=topic, asks=tuple(asks), say={"ur": ur, "pa": pa, "en": en}, action=action, fast=fast)


ABOUT = [
    K(
        "about.what",
        "about",
        [
            "what is haqmera",
            "what is this app",
            "what does this app do",
            "yeh app kya hai",
            "haqmera kya hai",
            "یہ ایپ کیا ہے",
            "حق میرا کیا ہے",
            "یہ ایپ کس کام آتی ہے",
            "what is this app for",
            "یہ ایپ کیا کرتی ہے",
            "ایہہ ایپ کی اے",
            "حق میرا کی کردی اے",
            "haq mera app kis kaam ki hai",
            "حق میرا میری کیا مدد کرتا ہے؟",
        ],
        "حق میرا دیہاڑی دار اور مزدور بھائیوں بہنوں کی مددگار ہے۔ یہ آپ کی اجرت کا حساب رکھتی ہے، بتاتی ہے کہ پوری طے شدہ رقم ملی یا نہیں، "
        "آپ کے حقوق سمجھاتی ہے اور ضرورت ہو تو شکایت تیار کرنے میں مدد کرتی ہے۔",
        "حق میرا دیہاڑی دار تے مزدور بھراواں بھیناں دی مددگار اے۔ ایہہ تہاڈی مزدوری دا حساب رکھدی اے، دسدی اے کہ پوری طے شدہ رقم ملی یا نئیں، "
        "تہاڈے حق سمجھاندی اے تے لوڑ ہووے تے شکایت تیار کرن وچ مدد کردی اے۔",
        "HaqMera is an assistant for daily-wage and other workers. It keeps track of your pay, checks whether you "
        "received the full agreed amount, explains your rights and helps you prepare a complaint if you need one.",
    ),
    K(
        "about.who_for",
        "about",
        [
            "who is this app for",
            "who can use haqmera",
            "yeh app kis ke liye hai",
            "یہ ایپ کس کے لیے ہے",
            "کون استعمال کر سکتا ہے",
            "ایہہ ایپ کس لئی اے",
        ],
        "یہ ایپ پاکستان کے دیہاڑی دار، ہفتہ وار یا ماہانہ اجرت والے مزدوروں، گھریلو ملازمین، مستریوں، فیکٹری اور بھٹہ مزدوروں سب کے لیے ہے۔",
        "ایہہ ایپ پاکستان دے دیہاڑی دار، ہفتہ وار یا مہینے دی تنخواہ والے مزدوراں، گھریلو کامیاں، مستریاں، فیکٹری تے بھٹے دے مزدوراں سب لئی اے۔",
        "It is for workers in Pakistan: daily, weekly or monthly paid workers, domestic workers, masons, factory and "
        "brick-kiln workers, and anyone who wants a record of their pay.",
    ),
    K(
        "about.who_are_you",
        "about",
        [
            "who are you",
            "what is your name",
            "aap kaun ho",
            "tum kaun ho",
            "آپ کون ہیں",
            "تم کون ہو",
            "تسی کون او",
            "آپ کا نام کیا ہے حق میرا",
        ],
        "میں حق میرا ہوں، آپ کا صوتی مددگار۔ آپ اردو، پنجابی یا انگریزی میں بات کر سکتے ہیں۔",
        "میں حق میرا آں، تہاڈا آواز آلا مددگار۔ تسی اردو، پنجابی یا انگریزی وچ گل کر سکدے او۔",
        "I’m HaqMera, your voice assistant. You can talk to me in Urdu, Punjabi or English.",
    ),
    K(
        "about.free",
        "about",
        [
            "is this app free",
            "do i have to pay for this app",
            "kya yeh app free hai",
            "کیا یہ ایپ مفت ہے",
            "پیسے لگتے ہیں",
            "ایہہ ایپ مفت اے",
        ],
        "جی، حق میرا مزدوروں کے لیے مفت ہے۔",
        "جی، حق میرا مزدوراں لئی مفت اے۔",
        "Yes, HaqMera is free for workers.",
    ),
    K(
        "about.languages",
        "about",
        [
            "which languages do you speak",
            "can i speak punjabi",
            "kaun si zaban",
            "آپ کون سی زبانیں بولتے ہیں",
            "کیا میں پنجابی میں بات کر سکتا ہوں",
            "تسی کیہڑیاں بولیاں بولدے او",
            "پنجابی وچ گل کر سکدا واں",
        ],
        "میں اردو، پنجابی (شاہ مکھی) اور انگریزی سمجھتا اور بولتا ہوں۔ آپ جس زبان میں بولیں گے، میں اسی میں جواب دوں گا۔",
        "میں اردو، پنجابی (شاہ مکھی) تے انگریزی سمجھدا تے بولدا آں۔ تسی جس بولی وچ بولو گے، میں اوسے وچ جواب دیاں گا۔",
        "I understand and speak Urdu, Punjabi (Shahmukhi) and English. I reply in the language you speak.",
    ),
    K(
        "about.how_works",
        "about",
        [
            "how does this app work",
            "how do i use this app",
            "app kaise chalti hai",
            "ایپ کیسے کام کرتی ہے",
            "میں اسے کیسے استعمال کروں",
            "ایپ کیویں چلدی اے",
        ],
        "اپنی ملی اجرت اور تاریخ بتائیں۔ میں اندراج دکھاتا ہوں، پھر آپ کی منظوری سے اسے محفوظ کرتا ہوں۔",
        "اپنی ملی مزدوری تے تاریخ دسو۔ میں اندراج وکھاندا آں، فیر تہاڈی منظوری نال سانبھدا آں۔",
        "Tell me what you received and when. I show you the entry and save it after you approve.",
    ),
    K(
        "about.trust",
        "about",
        [
            "can i trust you",
            "are your answers correct",
            "kya aap ki baat sahi hai",
            "کیا آپ کی معلومات درست ہے",
            "کیا میں آپ پر بھروسہ کر سکتا ہوں",
            "تہاڈی گل پکی اے",
        ],
        "آپ کا حساب آپ ہی کے درج کیے ہوئے ریکارڈ سے بنتا ہے۔ حقوق کے جواب میں جب تصدیق شدہ ذریعہ موجود ہو تو میں وہ بھی دکھاتا ہوں۔ "
        "جو بات مجھے یقین سے معلوم نہ ہو، وہ میں صاف بتا دیتا ہوں۔",
        "تہاڈا حساب تہاڈے ای لکھوائے ریکارڈ توں بندا اے۔ حقاں دے جواب وچ جدوں تصدیق شدہ ذریعہ ہووے تے میں اوہ وی وکھاندا آں۔ "
        "جیہڑی گل مینوں پکی پتہ نہ ہووے، اوہ میں صاف دس دینا آں۔",
        "Your account is built only from records you saved. For rights answers I show the verified source when one "
        "is available. If I am not sure about something, I say so.",
    ),
    K(
        "about.offline",
        "about",
        [
            "does it work without internet",
            "offline",
            "internet ke baghair",
            "کیا انٹرنیٹ کے بغیر چلتی ہے",
            "انٹرنیٹ نہ ہو تو",
            "انٹرنیٹ توں بغیر",
            "does HaqMera save work offline",
            "net band ho to diary chalegi",
            "انٹرنیٹ کے بغیر حق میرا چلے گا؟",
            "نیٹ نہ ہووے تے ایپ چلے گی؟",
        ],
        "گفتگو اور ریکارڈ محفوظ کرنے کے لیے انٹرنیٹ چاہیے۔ رابطہ واپس آئے تو دوبارہ کوشش کریں اور دیکھ لیں کہ ریکارڈ محفوظ ہوا یا نہیں۔",
        "گل بات تے ریکارڈ سانبھن لئی انٹرنیٹ چاہیدا اے۔ رابطہ فیر آوے تے کوشش کرو تے ویکھ لوو ریکارڈ سانبھیا گیا سی یا نئیں۔",
        "Voice and saving records need an internet connection. When it returns, check whether the entry was saved before trying again.",
    ),
    K(
        "about.agents",
        "about",
        ["how many agents", "how does the ai work", "which ai", "kaun sa ai", "کون سی اے آئی", "آپ کے پیچھے کیا ہے"],
        "حق میرا میں تین حصے ہیں: حق میرا کور جو آپ کی بات سمجھ کر صحیح جگہ بھیجتا ہے، ذاتی مددگار جو پروفائل اور اجرت سنبھالتا ہے، "
        "اور حقوق و شکایت کا ایجنٹ۔ یہ گوگل جیمنائی اور گوگل کلاؤڈ کی آواز پر چلتے ہیں۔",
        "حق میرا وچ تن حصے نیں: حق میرا کور جیہڑا تہاڈی گل سمجھ کے ٹھیک تھاں گھلدا اے، ذاتی مددگار جیہڑا پروفائل تے مزدوری سنبھالدا اے، "
        "تے حقاں تے شکایت دا ایجنٹ۔ ایہہ گوگل جیمنائی تے گوگل کلاؤڈ دی آواز اُتے چلدے نیں۔",
        "HaqMera has three AI agents: HaqMera Core, which understands you and sends your request to the right place; "
        "the Personal Assistant, for your profile and pay; and the Rights & Resolution agent. They run on Google "
        "Gemini and Google Cloud speech.",
    ),
]

VOICE = [
    K(
        "voice.how_speak",
        "voice",
        [
            "how do i talk to you",
            "how to speak",
            "kaise bolun",
            "میں آپ سے کیسے بات کروں",
            "بولنا کیسے ہے",
            "مائیک کہاں ہے",
            "تہاڈے نال گل کیویں کراں",
            "where do i start a voice question",
            "aap se bol kar sawal kaise karun",
            "حق میرا سے بول کر سوال کہاں کروں؟",
        ],
        "نیچے «بولیں» کھولیں اور بیچ کا مائیک دبائیں۔ باری باری گفتگو میں بات پوری ہو تو «روکیں» دبائیں۔",
        "تھلے «بولو» کھولو تے وچلا مائیک دباؤ۔ واری واری گل بات وچ گل پوری ہووے تے «روکو» دباؤ۔",
        "Open Speak at the bottom and tap the middle mic. In Turn-based voice, tap Stop when you finish speaking.",
        action="speak",
    ),
    K(
        "voice.type",
        "voice",
        [
            "can i type",
            "can i write instead",
            "likh sakta hoon",
            "کیا میں لکھ سکتا ہوں",
            "ٹائپ کر سکتا ہوں",
            "لکھ سکدا واں",
            "can i text instead of talking",
            "mic ke baghair sawal likhna hai",
            "مائیک کے بجائے لکھ کر پوچھوں؟",
            "مائیک توں بناں لکھ کے پچھ سکدا واں؟",
        ],
        "«بولیں» کے صفحے میں «تحریر» دبائیں۔ پیغام لکھ کر بھیج دیں۔",
        "«بولو» آلے صفحے وچ «لکھو» دباؤ۔ سنیہا لکھ کے گھل دیو۔",
        "Tap Text on the Speak screen, then type and send your message.",
        action="speak",
    ),
    K(
        "voice.not_hearing",
        "voice",
        [
            "you are not hearing me",
            "mic not working",
            "awaz nahi ja rahi",
            "آپ میری آواز نہیں سن رہیں",
            "مائیک کام نہیں کر رہا",
            "میری آواز نئیں جا رہی",
            "my microphone is not working",
            "mic not working",
            "mic nahi chal raha",
            "براؤزر میں مائیک کی اجازت بند ہے",
            "مائیک میری آواز نئیں لیندا",
        ],
        'براہ کرم فون کی سیٹنگ میں اس ویب سائٹ کو مائیک کی اجازت دیں، پھر "بولیں" دبا کر فون کے قریب صاف آواز میں بولیں۔ '
        "شور زیادہ ہو تو آپ لکھ بھی سکتے ہیں۔",
        'مہربانی کر کے فون دی سیٹنگ وچ ایس ویب سائٹ نوں مائیک دی اجازت دیو، فیر "بولو" دبا کے فون دے نیڑے صاف آواز وچ بولو۔ '
        "رولا بہتا ہووے تے تسی لکھ وی سکدے او۔",
        "Please allow microphone access for this site in your phone settings, then press Speak and talk clearly "
        "near the phone. If it is noisy, you can type instead.",
    ),
    K(
        "voice.no_sound",
        "voice",
        [
            "i cannot hear you",
            "no sound",
            "awaz nahi aa rahi",
            "آپ کی آواز نہیں آ رہی",
            "مجھے جواب کی آواز نہیں آ رہی",
            "تہاڈی آواز نئیں آ رہی",
            "assistant sound is too quiet",
            "can't hear you",
            "jawab ki awaz nahi aa rahi",
            "آواز بہت ہلکی ہے",
            "جواب دی آواز سنائی نئیں دیندی",
        ],
        "فون کی آواز بڑھائیں اور «بولیں» میں دیکھیں کہ آواز بند نہ ہو۔ خاموش موڈ بند کر کے «دوبارہ سنیں» دبا سکتے ہیں۔",
        "فون دی آواز ودھاؤ تے «بولو» وچ ویکھو آواز بند نہ ہووے۔ چپ موڈ بند کر کے «فیر سنو» دبا سکدے او۔",
        "Turn up your volume and check Mute on the Speak screen. With Quiet mode off, you can tap Repeat.",
    ),
    K(
        "voice.interrupt",
        "voice",
        [
            "can i interrupt you",
            "how to stop you talking",
            "chup karao",
            "آپ کو کیسے روکوں",
            "بیچ میں بول سکتا ہوں",
            "تہانوں کیویں روکاں",
        ],
        "میرا چلتا جواب روکنے کے لیے «جواب روکیں» دبائیں۔ پھر اگلی بات بتائیں۔",
        "میرا چلدا جواب روکن لئی «جواب روکو» دباؤ۔ فیر اگلی گل دسو۔",
        "Tap Interrupt to stop my current reply. Then ask your next question.",
    ),
    K(
        "voice.repeat",
        "voice",
        ["repeat that", "say again", "dobara bolo", "دوبارہ بولیں", "پھر سے بتائیں", "فیر دسو"],
        '"دوبارہ سنیں" کا بٹن دبائیں، میں آخری جواب پھر سے سنا دوں گا۔',
        '"دوبارہ سنو" دا بٹن دباؤ، میں پچھلا جواب فیر سنا دیاں گا۔',
        "Press Repeat and I will say my last answer again.",
    ),
    K(
        "voice.slow",
        "voice",
        [
            "why are you slow",
            "you take too long",
            "itni der kyun",
            "اتنی دیر کیوں لگ رہی ہے",
            "جواب دیر سے آتا ہے",
            "اینی دیر کیوں",
            "reply takes a long time to arrive",
            "jawab anay mein der hoti hai",
            "جواب آنے میں بہت دیر ہو رہی ہے",
            "جواب بڑی دیر نال آندا اے",
        ],
        "کمزور انٹرنیٹ سے جواب دیر سے آ سکتا ہے۔ اگر رکا ہوا ہے تو رابطہ دیکھیں اور دوبارہ کوشش کریں۔",
        "کمزور انٹرنیٹ نال جواب دیر نال آ سکدا اے۔ جے رکیا اے تے رابطہ ویکھو تے فیر کوشش کرو۔",
        "A weak connection can slow replies. If the turn has stalled, check the connection and try again.",
    ),
    K(
        "voice.hands_free",
        "voice",
        [
            "do i have to press the button every time",
            "hands free",
            "bar bar button",
            "ہر بار بٹن دبانا پڑے گا",
            "خود سنیں",
            "ہر واری بٹن دبانا پوے گا",
        ],
        "براہ راست گفتگو میں مائیک کھلا ہو تو بات جاری رکھ سکتے ہیں۔ باری باری گفتگو میں ہر ریکارڈنگ کے لیے مائیک استعمال کریں۔",
        "لائیو گل بات وچ مائیک چالو ہووے تے ہور گل کر سکدے او۔ واری واری گل بات وچ ہر ریکارڈنگ لئی مائیک ورتو۔",
        "You can keep talking in Live voice while the mic is on. Use the mic button for each recording in Turn-based voice.",
    ),
    K(
        "voice.accent",
        "voice",
        [
            "do you understand my accent",
            "village language",
            "pendu zaban",
            "کیا آپ میری بولی سمجھتی ہیں",
            "دیہاتی زبان",
            "میری بولی سمجھدے او",
        ],
        "میں عام اردو اور پنجابی لہجے سمجھتا ہوں۔ کوئی بات سمجھ نہ آئے تو میں دوبارہ پوچھتا ہوں، اندازے سے کچھ محفوظ نہیں کرتی۔",
        "میں عام اردو تے پنجابی لہجے سمجھدا آں۔ کوئی گل سمجھ نہ آوے تے میں فیر پچھدا آں، اندازے نال کجھ محفوظ نئیں کردی۔",
        "I understand common Urdu and Punjabi accents. If I miss something I ask again; I never save a guess.",
    ),
    K(
        "voice.male_voice",
        "voice",
        [
            "can you speak in a male voice",
            "change your voice",
            "mard ki awaz",
            "آواز بدلیں",
            "مردانہ آواز",
            "آواز بدلو",
        ],
        "پروفائل کی آواز کی ترتیبات میں موجودہ آواز کا نام دکھتا ہے۔ وہاں آواز کی رفتار یا خودکار آواز بدل سکتے ہیں۔",
        "پروفائل دیاں آواز دیاں ترتیباں وچ ہن آلی آواز دا ناں دسدا اے۔ اتھے بولن دی چال یا آپے چلدی آواز بدل سکدے او۔",
        "Assistant Voice Settings shows the current voice name. You can change speaking rate and autoplay there.",
    ),
    K(
        "voice.write_reply",
        "voice",
        [
            "do you also write the answer",
            "can i read your answer",
            "jawab likha hua",
            "کیا جواب لکھا بھی آتا ہے",
            "جواب پڑھ سکتا ہوں",
            "جواب لکھیا وی آندا اے",
        ],
        "«بولیں» میں میرا جواب سکرین پر بھی لکھا ہوتا ہے۔ آپ کی اپنی بات کی لکھت دستیاب ہو تو وہ بھی دکھتی ہے۔",
        "«بولو» وچ میرا جواب سکرین اُتے لکھیا وی ہوندا اے۔ تہاڈی اپنی گل دی لکھت ملے تے اوہ وی دسدی اے۔",
        "In Speak, you can read my reply on screen. Your own words appear when a caption is available.",
    ),
    K(
        "voice.misheard",
        "voice",
        [
            "you heard me wrong",
            "that is not what i said",
            "galat suna",
            "آپ نے غلط سنا",
            "میں نے یہ نہیں کہا",
            "تسی غلط سنیا",
        ],
        "دوبارہ صاف بولیں یا «تحریر» میں لکھ دیں۔ اگر غلط اندراج کی تجویز آئی ہو تو اسے رد کر دیں۔",
        "فیر صاف بولو یا «لکھو» وچ لکھ دیو۔ جے غلط اندراج دی تجویز آئی اے تے رد کر دیو۔",
        "Speak clearly again or type it in Text. Decline any proposed change that got the details wrong.",
    ),
]

LOGIN = [
    K(
        "login.how",
        "login",
        [
            "how do i log in",
            "how to sign in",
            "login kaise karun",
            "لاگ ان کیسے کروں",
            "سائن ان کیسے",
            "لاگ ان کیویں کراں",
            "where do i enter my email to sign in",
            "email se sign in kaise",
            "اپنا ای میل کہاں لکھ کر لاگ اِن کروں؟",
        ],
        "پہلے «لاگ اِن یا اکاؤنٹ بنائیں» دبائیں۔ ای میل اور پاس ورڈ لکھ کر «لاگ اِن کریں» دبائیں۔",
        "پہلاں «لاگ اِن کرو یا کھاتا بناؤ» دباؤ۔ ای میل تے پاس ورڈ لکھ کے «لاگ اِن کرو» دباؤ۔",
        "Open Sign in / Register, enter your email and password, then tap Sign in.",
    ),
    K(
        "login.signup",
        "login",
        [
            "how do i create an account",
            "how to register",
            "naya account",
            "نیا اکاؤنٹ کیسے بناؤں",
            "رجسٹر کیسے کروں",
            "نواں اکاؤنٹ کیویں بناواں",
            "do i have to make an account to use the app",
        ],
        'پہلے صفحے پر "اکاؤنٹ بنائیں" دبائیں، اپنا ای میل اور نیا پاس ورڈ لکھیں۔ پھر میں چند سوال پوچھ کر آپ کا پروفائل بناؤں گا۔',
        'پہلے صفحے اُتے "اکاؤنٹ بناؤ" دباؤ، اپنا ای میل تے نواں پاس ورڈ لکھو۔ فیر میں کجھ سوال پچھ کے تہاڈا پروفائل بناواں گا۔',
        "On the first screen press Create account and enter your email and a new password. Then I ask a few "
        "questions to set up your profile.",
    ),
    K(
        "login.forgot",
        "login",
        [
            "i forgot my password",
            "reset password",
            "password bhool gaya",
            "پاس ورڈ بھول گیا",
            "پاس ورڈ یاد نہیں",
            "پاس ورڈ بھل گیا",
            "i can't remember the password for my account",
            "mera password yaad nahi",
            "پرانا پاس ورڈ یاد نہیں رہا",
            "پاس ورڈ چیتے نئیں پیا",
        ],
        "لاگ اِن پر «پاس ورڈ بھول گئے؟» دبائیں۔ ای میل لکھ کر پاس ورڈ بدلنے کی ای میل بھیجیں اور اپنا اِن باکس دیکھیں۔",
        "لاگ اِن تے «پاس ورڈ بھل گئے؟» دباؤ۔ ای میل لکھ کے پاس ورڈ بدلن لئی میل گھلو تے اپنا اِن باکس ویکھو۔",
        "Tap Forgot password? on the sign-in screen, enter your email and tap Send password reset. Check your inbox.",
    ),
    K(
        "login.no_email",
        "login",
        [
            "i don't have an email",
            "email nahi hai",
            "میرے پاس ای میل نہیں",
            "ای میل کے بغیر",
            "میرے کول ای میل نئیں",
            "can i sign in without an email address",
        ],
        "اکاؤنٹ بنانے کے لیے ای میل کا پتہ چاہیے۔ یہ پتہ «اکاؤنٹ بنائیں» والے فارم میں لکھیں۔",
        "کھاتہ بناؤن لئی ای میل دا پتہ چاہیدا اے۔ ایہہ پتہ کھاتہ بناؤن آلے فارم وچ لکھو۔",
        "To create an account, you need an email address. Enter it on the Create account form.",
    ),
    K(
        "login.logout",
        "login",
        ["how do i log out", "sign out", "logout kaise", "لاگ آؤٹ کیسے کروں", "باہر کیسے نکلوں", "لاگ آؤٹ کیویں کراں"],
        'نیچے "پروفائل" کھولیں اور "لاگ آؤٹ" دبائیں۔ پروفائل بنانے والے صفحے پر اوپر کا واپسی تیر بھی آپ کو سائن ان صفحے پر لے جاتا ہے۔',
        'تھلے "پروفائل" کھولو تے "لاگ آؤٹ" دباؤ۔ پروفائل بنان والے صفحے اُتے اُتلا واپسی تیر وی تہانوں سائن اِن صفحے اُتے لے جاندا اے۔',
        "Open Profile at the bottom and press Log out. On the profile set-up screen, the back arrow at the top also "
        "takes you to the sign-in screen.",
        action="open_settings",
    ),
    K(
        "login.change_password",
        "login",
        [
            "how do i change my password",
            "naya password",
            "پاس ورڈ کیسے بدلوں",
            "پاس ورڈ تبدیل",
            "پاس ورڈ کیویں بدلاں",
            "apna password kaise badlun",
        ],
        'لاگ آؤٹ کریں، پھر لاگ اِن صفحے پر "پاس ورڈ بھول گئے؟" سے ای میل پر لنک منگوا کر نیا پاس ورڈ بنا لیں۔',
        'لاگ آؤٹ کرو، فیر لاگ اِن صفحے اُتے "پاس ورڈ بھل گئے؟" توں ای میل اُتے لنک منگوا کے نواں پاس ورڈ بنا لوو۔',
        "Log out, then use Forgot password? on the log-in screen to get a link by email and set a new password.",
    ),
    K(
        "login.two_phones",
        "login",
        [
            "can i use it on another phone",
            "new phone",
            "doosra phone",
            "دوسرے فون پر چلا سکتا ہوں",
            "نیا فون لے لیا",
            "دوجے فون اُتے",
        ],
        "جی، کسی بھی فون پر اسی ای میل اور پاس ورڈ سے لاگ اِن کریں۔ آپ کا سارا ریکارڈ آپ کے اکاؤنٹ میں محفوظ رہتا ہے۔",
        "جی، کسے وی فون اُتے ایسے ای میل تے پاس ورڈ نال لاگ اِن کرو۔ تہاڈا سارا ریکارڈ تہاڈے اکاؤنٹ وچ محفوظ رہندا اے۔",
        "Yes. Log in on any phone with the same email and password. Your records stay safe in your account.",
    ),
    K(
        "login.error",
        "login",
        [
            "login is not working",
            "wrong password error",
            "login nahi ho raha",
            "لاگ ان نہیں ہو رہا",
            "غلط پاس ورڈ",
            "لاگ اِن نئیں ہو رہیا",
        ],
        'ای میل کے ہجے اور پاس ورڈ دوبارہ دیکھیں؛ بڑے اور چھوٹے حروف کا فرق ہوتا ہے۔ پھر بھی نہ ہو تو "پاس ورڈ بھول گئے؟" سے نیا پاس ورڈ بنائیں۔',
        'ای میل دے ہجے تے پاس ورڈ فیر ویکھو؛ وڈے تے نکے حرفاں دا فرق ہوندا اے۔ فیر وی نہ ہووے تے "پاس ورڈ بھل گئے؟" توں نواں پاس ورڈ بناؤ۔',
        "Check the spelling of your email and your password; capital letters matter. If it still fails, use "
        "Forgot password? to set a new one.",
    ),
    K(
        "login.judges",
        "login",
        [
            "is there a demo account",
            "how can judges try the app",
            "demo ka login judges ke liye",
            "ڈیمو اکاؤنٹ",
            "جج کیسے دیکھیں",
            "ججاں لئی ڈیمو کتھے اے؟",
        ],
        "ججوں کے لیے الگ ڈیمو صفحہ ہے۔ سائن اِن کی تفصیل کے لیے جمع کرایا ہوا فارم دیکھیں۔",
        "ججاں لئی وکھرا ڈیمو صفحہ اے۔ سائن اِن دی تفصیل لئی جمع کرایا فارم ویکھو۔",
        "Judges have a separate demo page. Check the submission form for the sign-in details.",
    ),
    K(
        "login.welcome_voice",
        "login",
        [
            "why did the app speak on the login screen",
            "welcome message",
            "khush amdeed",
            "خوش آمدید کی آواز",
            "شروع میں آواز کیوں آئی",
            "لاگ اِن تے جی آیاں نوں دی آواز کیوں آئی؟",
            "welcome recording before i sign in",
        ],
        "لاگ اِن کے صفحے پر میں خوش آمدید کہتا ہوں۔ پیغام چلانے یا روکنے کے لیے «سنیں» یا «روکیں» دبائیں۔",
        "لاگ اِن آلے صفحے اُتے میں جی آیاں نوں آکھدا آں۔ سنیہا چلاؤن یا روکن لئی «سنو» یا «روکو» دباؤ۔",
        "I welcome you on the sign-in screen. Use Listen or Stop to control the message.",
    ),
]

ENTRIES: list[Entry] = [*ABOUT, *VOICE, *LOGIN, *PROFILE, *DASHBOARD, *SETTINGS, *MORE, *FIELDS, *SCREENS_ALL, *FAQ]
