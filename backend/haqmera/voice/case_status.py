"""Speak recorded case states without interpreting external progress."""

from haqmera.automation.copy3 import pick
from haqmera.core.localization import Locale
from haqmera.schemas.common import Intent
from haqmera.schemas.envelope import AgentMessageResponse
from haqmera.schemas.rights import CaseExternalStatus, CaseInternalStatus

_FORMAT = (
    "کیس {number} حق میرا میں {inside}۔ بیرونی پیش رفت {outside}۔",
    "Case {number} HaqMera mein {inside}. Bahari peshraft {outside}.",
    "کیس {number} حق میرا وچ {inside}۔ باہرلی پیش رفت {outside}۔",
    "Case {number} in HaqMera is {inside}. External progress is {outside}.",
)
_REPORTED = (
    "یہ پیش رفت آپ کی بتائی ہوئی ہے۔",
    "Yeh peshraft aap ki batayi hui hai.",
    "ایہہ پیش رفت تہاڈی دسی ہوئی اے۔",
    "You reported this external update.",
)
_INSIDE = {
    CaseInternalStatus.OPEN: ("کھلا ہے", "khula hai", "کھلا اے", "open"),
    CaseInternalStatus.AWAITING_USER: (
        "آپ کے جواب کا انتظار ہے",
        "aap ke jawab ka intezar hai",
        "تہاڈے جواب دی اُڈیک اے",
        "waiting for you",
    ),
    CaseInternalStatus.WAITING_AUTHORITY: (
        "ادارے کا انتظار ہے",
        "idaray ka intezar hai",
        "ادارے دی اُڈیک اے",
        "waiting for the authority",
    ),
    CaseInternalStatus.RESOLVED: ("حل ہو گیا ہے", "hal ho gaya hai", "حل ہو گیا اے", "resolved"),
    CaseInternalStatus.CLOSED: ("بند ہے", "band hai", "بند اے", "closed"),
}
_OUTSIDE = {
    CaseExternalStatus.NOT_SUBMITTED: (
        "درخواست جمع ہونے کا ریکارڈ موجود نہیں",
        "darkhwast jama honay ka record nahi",
        "درخواست جمع ہون دا ریکارڈ نئیں",
        "no submission recorded",
    ),
    CaseExternalStatus.SUBMISSION_CONFIRMED: (
        "درخواست جمع ہونا درج ہے",
        "darkhwast jama hona darj hai",
        "درخواست جمع ہونا درج اے",
        "submission confirmed",
    ),
    CaseExternalStatus.REFERENCE_RECEIVED: (
        "حوالہ نمبر موصول ہوا",
        "hawala number mila",
        "حوالہ نمبر مل گیا",
        "reference received",
    ),
    CaseExternalStatus.UNDER_REVIEW: ("زیرِ غور ہے", "zair-e-ghaur hai", "وچاری جا رہی اے", "under review"),
    CaseExternalStatus.RESOLVED: ("حل درج ہے", "hal darj hai", "حل درج اے", "resolution recorded"),
}


def case_readback(reply: AgentMessageResponse) -> str:
    locale = Locale(reply.language, reply.script)
    for result in reply.results:
        if result.intent != Intent.COMPLAINT_TRACKING:
            continue
        cases = result.data.get("cases")
        if not isinstance(cases, list):
            continue
        return cases_readback(cases, locale)
    return ""


def cases_readback(cases: list, locale: Locale) -> str:
    """Speak up to three recorded case rows (internal status, external status and its provenance)."""
    summaries = []
    for index, case in enumerate(cases[:3], 1):
        if not isinstance(case, dict):
            continue
        inside = _INSIDE.get(str(case.get("internal_status")))
        outside = _OUTSIDE.get(str(case.get("external_status")))
        if inside is not None and outside is not None:
            summary = pick(_FORMAT, locale).format(
                number=index,
                inside=pick(inside, locale),
                outside=pick(outside, locale),
            )
            if case.get("external_status_source") == "user":
                summary += " " + pick(_REPORTED, locale)
            summaries.append(summary)
    return " ".join(summaries)
