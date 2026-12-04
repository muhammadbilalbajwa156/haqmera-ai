"""Verified official complaint destinations for a worker's issue and jurisdiction.

HaqMera only shows these destinations. The worker opens the official link and submits the complaint
personally. Nothing here submits, fills in or contacts an authority, and listing or opening a portal
never changes a complaint's or case's submission state.
"""

from __future__ import annotations

from enum import StrEnum
from urllib.parse import urlsplit

from pydantic import Field

from haqmera.complaints.legal import Registry, verified_authority
from haqmera.schemas.common import StrictModel
from haqmera.schemas.rights import Authority, IssueCategory, Jurisdiction

OFFICIAL_SUFFIX = ".gov.pk"


class PortalIssue(StrEnum):
    """Worker-facing complaint subjects, including some the shared issue enum does not name."""

    WAGES = "wages"
    UNSAFE_CONDITIONS = "unsafe_conditions"
    HARASSMENT = "harassment"
    SOCIAL_SECURITY = "social_security"
    GOVERNMENT_SERVICE = "government_service"
    OTHER = "other"


# Ordered by first choice. Only verified records are ever returned; unknown IDs are skipped.
_DESTINATIONS: dict[PortalIssue, tuple[str, ...]] = {
    PortalIssue.WAGES: ("pk-citizen-portal",),
    PortalIssue.UNSAFE_CONDITIONS: ("pk-citizen-portal",),
    PortalIssue.HARASSMENT: ("punjab-ombudsperson", "punjab-women-helpline", "fospah"),
    # Social security institutions are government bodies: the citizen's portal reaches them, and the
    # ombudsman offices take complaints about how a government institution handled a case.
    PortalIssue.SOCIAL_SECURITY: ("pk-citizen-portal", "pb-ombudsman", "pk-wafaqi-mohtasib"),
    PortalIssue.GOVERNMENT_SERVICE: ("pb-ombudsman", "pk-wafaqi-mohtasib", "pk-citizen-portal"),
    PortalIssue.OTHER: ("pk-citizen-portal",),
}

_ISSUE_PORTALS = {
    IssueCategory.UNPAID_WAGES: PortalIssue.WAGES,
    IssueCategory.UNDERPAYMENT: PortalIssue.WAGES,
    IssueCategory.UNFAIR_DEDUCTIONS: PortalIssue.WAGES,
    IssueCategory.OVERTIME_UNPAID: PortalIssue.WAGES,
    IssueCategory.BELOW_MINIMUM_WAGE: PortalIssue.WAGES,
    IssueCategory.WRONGFUL_TERMINATION: PortalIssue.WAGES,
    IssueCategory.UNSAFE_CONDITIONS: PortalIssue.UNSAFE_CONDITIONS,
    IssueCategory.HARASSMENT: PortalIssue.HARASSMENT,
    IssueCategory.OTHER: PortalIssue.OTHER,
}


def portal_issue(issue: IssueCategory) -> PortalIssue:
    return _ISSUE_PORTALS[issue]


def official_url(url: object) -> bool:
    """An HTTPS link on a Pakistani government domain, without credentials or a custom port."""
    try:
        parts = urlsplit(str(url))
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return (
        parts.scheme == "https"
        and parts.username is None
        and parts.password is None
        and parts.port is None
        and host.endswith(OFFICIAL_SUFFIX)
        and host != OFFICIAL_SUFFIX.lstrip(".")
    )


def _safe(authority: Authority | None) -> Authority | None:
    if authority is None or not official_url(authority.source_url):
        return None
    if authority.portal_url is not None and not official_url(authority.portal_url):
        # A portal outside an official domain is never shown; keep the verified referral without it.
        return authority.model_copy(update={"portal_url": None})
    return authority


def destinations(registry: Registry | None, issue: PortalIssue, jurisdiction: Jurisdiction | None) -> list[Authority]:
    """Verified, non-emergency destinations for the issue in this jurisdiction or federally, in order."""
    allowed = {Jurisdiction.FEDERAL} | ({jurisdiction} if jurisdiction else set())
    found = []
    for authority_id in _DESTINATIONS[issue]:
        item = _safe(verified_authority(registry, authority_id))
        if item is not None and item.jurisdiction in allowed:
            found.append(item)
    return found


def complaint_portals(
    registry: Registry | None, issue: PortalIssue, jurisdiction: Jurisdiction | None
) -> list[Authority]:
    return [item for item in destinations(registry, issue, jurisdiction) if item.portal_url is not None]


def suggested_authority(
    registry: Registry | None, issue: IssueCategory, jurisdiction: Jurisdiction | None
) -> Authority | None:
    """The first verified destination the worker can actually reach (portal, address or phone)."""
    if jurisdiction is None:
        return None
    return next(
        (
            item
            for item in destinations(registry, portal_issue(issue), jurisdiction)
            if item.portal_url or item.address or item.phone
        ),
        None,
    )


# --------------------------------------------------------------------------------------------- localized copy
# (ur, ur-roman, pa, en). The English mirrors the verified registry text. Urdu, Roman Urdu and Shahmukhi
# Punjabi copy was written for this release and still needs review by native speakers.
NATIVE_REVIEW_REQUIRED = True

_Copy = tuple[str, str, str, str]

_NAMES: dict[str, _Copy] = {
    "pk-citizen-portal": (
        "پاکستان سٹیزن پورٹل",
        "Pakistan Citizen Portal",
        "پاکستان سٹیزن پورٹل",
        "Pakistan Citizen's Portal",
    ),
    "pk-wafaqi-mohtasib": (
        "دفتر وفاقی محتسب",
        "Daftar Wafaqi Mohtasib",
        "دفتر وفاقی محتسب",
        "Office of the Wafaqi Mohtasib (Federal Ombudsman)",
    ),
    "pb-ombudsman": ("محتسب پنجاب", "Mohtasib Punjab", "محتسب پنجاب", "Ombudsman (Mohtasib) Punjab"),
    "fospah": (
        "وفاقی محتسب برائے انسداد ہراسانی",
        "Wafaqi Mohtasib bara-e-insdad-e-harasani",
        "وفاقی محتسب برائے انسداد ہراسانی",
        "Federal Ombudsperson for Protection Against Harassment (FOSPAH)",
    ),
    "punjab-ombudsperson": (
        "کام کی جگہ پر ہراسانی کے لیے پنجاب محتسب",
        "Kaam ki jagah par harasani ke liye Punjab Mohtasib",
        "کم دی تھاں تے ہراسانی لئی پنجاب محتسب",
        "Punjab Ombudsperson for workplace harassment",
    ),
    "punjab-women-helpline": (
        "پنجاب خواتین ہیلپ لائن",
        "Punjab khawateen helpline",
        "پنجاب زنانیاں دی ہیلپ لائن",
        "Punjab Women Helpline",
    ),
}

_STEPS: dict[str, tuple[_Copy, ...]] = {
    "pk-citizen-portal": (
        (
            "پاکستان سٹیزن پورٹل کی ویب سائٹ کھولیں یا سرکاری ایپ انسٹال کریں۔",
            "Pakistan Citizen Portal ki website kholein ya sarkari app install karein.",
            "پاکستان سٹیزن پورٹل دی ویب سائٹ کھولو یا سرکاری ایپ انسٹال کرو۔",
            "Open the Pakistan Citizen's Portal website or install the official app.",
        ),
        (
            "اپنے شناختی کارڈ نمبر اور موبائل نمبر سے رجسٹر کریں۔",
            "Apne shanakhti card number aur mobile number se register karein.",
            "اپنے شناختی کارڈ نمبر تے موبائل نمبر نال رجسٹر کرو۔",
            "Register with your CNIC and mobile number.",
        ),
        (
            "ایس ایم ایس سے آنے والا تصدیقی کوڈ درج کریں۔",
            "SMS se aane wala tasdeeqi code darj karein.",
            "ایس ایم ایس توں آن والا تصدیقی کوڈ درج کرو۔",
            "Enter the verification code sent by SMS.",
        ),
        (
            "اپنی شکایت خود لکھ کر بھیجیں اور ملنے والا شکایت نمبر محفوظ رکھیں۔",
            "Apni shikayat khud likh kar bhejein aur milne wala shikayat number mehfooz rakhein.",
            "اپنی شکایت آپ لکھ کے بھیجو تے ملن والا شکایت نمبر سانبھ کے رکھو۔",
            "Write and send your complaint yourself, then keep the complaint ID it gives you.",
        ),
    ),
    "pk-wafaqi-mohtasib": (
        (
            "یہ دفتر صرف وفاقی حکومت کی کسی وزارت، محکمے یا ادارے کے خلاف شکایت کے لیے ہے۔",
            "Yeh daftar sirf wafaqi hukumat ki kisi wazarat, mehkamay ya idaray ke khilaf shikayat ke liye hai.",
            "ایہ دفتر صرف وفاقی حکومت دی کسے وزارت، محکمے یا ادارے دے خلاف شکایت لئی اے۔",
            "Use this office only for a complaint about a federal government ministry, department or institution.",
        ),
        (
            "عام طور پر پہلے اس ادارے کے اعلیٰ افسران کو درخواست دیں اور ان کا جواب محفوظ رکھیں۔",
            "Aam taur par pehle us idaray ke aala afsaran ko darkhwast dein aur un ka jawab mehfooz rakhein.",
            "عام طور تے پہلاں اوس ادارے دے وڈے افسراں نوں درخواست دیو تے اوہناں دا جواب سانبھ کے رکھو۔",
            "Normally first write to senior officers of that agency and keep their reply.",
        ),
        (
            "موبائل نمبر یا ای میل پر آنے والے کوڈ سے تصدیق کریں، پھر آن لائن فارم بھریں۔",
            "Mobile number ya email par aane wale code se tasdeeq karein, phir online form bharein.",
            "موبائل نمبر یا ای میل تے آن والے کوڈ نال تصدیق کرو، فیر آن لائن فارم بھرو۔",
            "Verify your identity with the one-time code sent to your mobile number or email, then fill in the "
            "online form.",
        ),
        (
            "شناختی کارڈ اور ادارے سے خط و کتابت کی کاپیاں لگائیں۔",
            "Shanakhti card aur idaray se khat o kitabat ki copiyan lagayein.",
            "شناختی کارڈ تے ادارے نال خط و کتابت دیاں کاپیاں لاؤ۔",
            "Attach copies of your CNIC and your correspondence with the agency.",
        ),
        (
            "ایس ایم ایس سے ملنے والا شکایت نمبر محفوظ رکھیں۔",
            "SMS se milne wala shikayat number mehfooz rakhein.",
            "ایس ایم ایس توں ملن والا شکایت نمبر سانبھ کے رکھو۔",
            "Keep the complaint number sent to you by SMS.",
        ),
    ),
    "pb-ombudsman": (
        (
            "یہ دفتر صرف پنجاب حکومت کے کسی محکمے یا ادارے کی بدانتظامی، تاخیر یا غفلت کی شکایت کے لیے ہے۔",
            "Yeh daftar sirf Punjab hukumat ke kisi mehkamay ya idaray ki badintizami, takheer ya ghaflat ki "
            "shikayat ke liye hai.",
            "ایہ دفتر صرف پنجاب حکومت دے کسے محکمے یا ادارے دی بدانتظامی، دیر یا غفلت دی شکایت لئی اے۔",
            "Use this office only for a complaint about maladministration, delay or neglect by a Punjab government "
            "department or institution.",
        ),
        (
            "رہائشی پاکستانیوں کے لیے شکایت درج کرنے کا صفحہ کھولیں اور فارم خود بھریں۔",
            "Rihaishi Pakistaniyon ke liye shikayat darj karne ka safha kholein aur form khud bharein.",
            "رہائشی پاکستانیاں لئی شکایت درج کرن والا صفحہ کھولو تے فارم آپ بھرو۔",
            "Open Register a Complaint (Residential Pakistanis) and fill in the form yourself.",
        ),
        (
            "اپنا شکایت نمبر محفوظ رکھیں اور سرکاری صفحے پر شکایت کی صورتحال دیکھیں۔",
            "Apna shikayat number mehfooz rakhein aur sarkari safhay par shikayat ki soorat-e-haal dekhein.",
            "اپنا شکایت نمبر سانبھ کے رکھو تے سرکاری صفحے تے شکایت دا حال ویکھو۔",
            "Keep your complaint number and check progress on the official Track Complaint Status page.",
        ),
    ),
    "fospah": (
        (
            "اپنا نام، رابطہ، واقعے کی تاریخیں، جگہ اور جس شخص کے خلاف شکایت ہے اس کی تفصیل لکھیں۔",
            "Apna naam, rabta, waqay ki tareekhein, jagah aur jis shakhs ke khilaf shikayat hai us ki tafseel likhein.",
            "اپنا ناں، رابطہ، واقعے دیاں تاریخاں، تھاں تے جس بندے دے خلاف شکایت اے اوہدی تفصیل لکھو۔",
            "Prepare a written account with your name and contact details, the incident dates and location, and "
            "details of the person named in the complaint.",
        ),
        (
            "دستیاب ثبوت جیسے پیغامات یا گواہوں کے بیانات شامل کریں۔",
            "Dastiyab saboot jaise paighamat ya gawahon ke bayanat shamil karein.",
            "جیہڑے ثبوت ہین، جویں سنیہے یا گواہاں دے بیان، شامل کرو۔",
            "Include any available supporting evidence, such as messages or witness statements.",
        ),
        (
            "تحریری شکایت دفتر میں خود جمع کرائیں یا وفاقی محتسب کے نام تحریری درخواست بھیجیں۔",
            "Tehreeri shikayat daftar mein khud jama karayein ya wafaqi mohtasib ke naam tehreeri darkhwast bhejein.",
            "لکھی ہوئی شکایت دفتر وچ آپ جمع کراؤ یا وفاقی محتسب دے ناں لکھی درخواست بھیجو۔",
            "Submit the written complaint in person at the FOSPAH office or send a written application addressed "
            "to the Federal Ombudsperson.",
        ),
        (
            "یا آن لائن شکایت پورٹل پر رجسٹر ہو کر شکایت خود جمع کرائیں۔ گمنام شکایت قبول نہیں ہوتی۔",
            "Ya online shikayat portal par register ho kar shikayat khud jama karayein. Gumnaam shikayat qabool "
            "nahin hoti.",
            "یا آن لائن شکایت پورٹل تے رجسٹر ہو کے شکایت آپ جمع کراؤ۔ بے ناں شکایت نہیں منی جاندی۔",
            "Or register on the FOSPAH online complaint portal and submit the complaint yourself. Complaints "
            "cannot be anonymous.",
        ),
    ),
}

_NOTE: _Copy = (
    "یہ سرکاری لنک ہے۔ HaqMera آپ کی طرف سے شکایت نہیں بھیجتا۔ لنک کھولنے سے شکایت جمع نہیں ہوتی۔",
    "Yeh sarkari link hai. HaqMera aap ki taraf se shikayat nahin bhejta. Link kholne se shikayat jama nahin hoti.",
    "ایہ سرکاری لنک اے۔ HaqMera تہاڈے ولوں شکایت نہیں بھیجدا۔ لنک کھولن نال شکایت جمع نہیں ہوندی۔",
    "This is an official link. HaqMera does not send complaints for you. Opening the link does not submit a complaint.",
)

LOCALES = ("ur", "ur-roman", "pa", "en")


def _pick(copy: _Copy, locale: str) -> str:
    return copy[LOCALES.index(locale)]


class PortalOption(StrictModel):
    authority: Authority
    name: str = Field(max_length=200)
    steps: list[str] = Field(default_factory=list, max_length=15)
    note: str = Field(max_length=300)
    locale: str
    # Copy outside English is new and awaits review by native speakers.
    needs_native_review: bool


def localize(authority: Authority, locale: str) -> PortalOption:
    if locale not in LOCALES:
        raise ValueError(f"unsupported locale: {locale}")
    names = _NAMES.get(authority.authority_id)
    steps = _STEPS.get(authority.authority_id)
    if locale == "en" or names is None:
        name = authority.name if locale == "en" or authority.name_ur is None else authority.name_ur
    else:
        name = _pick(names, locale)
    if locale == "en" or steps is None or len(steps) != len(authority.submission_steps):
        # Localized steps must stay aligned with the verified English steps; otherwise show the verified text.
        localized_steps = list(authority.submission_steps)
    else:
        localized_steps = [_pick(step, locale) for step in steps]
    return PortalOption(
        authority=authority,
        name=name,
        steps=localized_steps,
        note=_pick(_NOTE, locale),
        locale=locale,
        needs_native_review=NATIVE_REVIEW_REQUIRED and locale != "en",
    )
