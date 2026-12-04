"""Reviewed translations bound to complete supporting clauses."""

from dataclasses import dataclass
from typing import Literal

from haqmera.legal.library.corpus import Passage
from haqmera.legal.library.query import tokens
from haqmera.legal.library.sources import NOTICE
from haqmera.schemas.common import StrictModel
from haqmera.schemas.rights import VerificationStatus

LibraryLanguage = Literal["ur", "ur-roman", "pa", "en"]


class SummaryClaim(StrictModel):
    text: str
    passage_id: str


@dataclass(frozen=True, slots=True)
class ReviewedClaim:
    address: tuple[str, str | None, str | None]
    evidence: tuple[str, ...]
    text: tuple[str, str, str, str]


_CLAIMS = (
    ReviewedClaim(
        ("pb-payment-wages", "4", "2"),
        ("No wage-period shall exceed one month.",),
        (
            "اجرت کی مدت ایک ماہ سے زیادہ نہیں ہو سکتی۔",
            "Ujrat ki muddat aik mahine se zyada nahi ho sakti.",
            "مزدوری دی مدت اک مہینے توں ودھ نئیں ہو سکدی۔",
            "A wage period cannot exceed one month.",
        ),
    ),
    ReviewedClaim(
        ("pb-payment-wages", "5", "2"),
        (
            "Where the employment of any person is terminated by or on behalf of the employer, the wages earned "
            "by him shall be paid before the expiry of the second working day from the day on which his "
            "employment is terminated.",
        ),
        (
            "اگر آجر ملازمت ختم کرے تو کمائی ہوئی اجرت دوسرے کام کے دن کے ختم ہونے سے پہلے ادا کرنا ہوگی۔",
            "Agar aajir mulazmat khatam kare to kamai hui ujrat doosre kaam ke din ke khatam hone se pehle deni hogi.",
            "جے مالک نوکری ختم کرے تے کمائی ہوئی مزدوری دوجے کم والے دن دے مکّن توں پہلاں دینی پئے گی۔",
            "If the employer ends employment, earned wages are due before the end of the second working day.",
        ),
    ),
    ReviewedClaim(
        ("pb-payment-wages", "7", "2"),
        (
            "deductions from the wages of an employed person shall be made only in accordance "
            "with the provisions of this Act",
        ),
        (
            "اجرت سے کٹوتی صرف اس ایکٹ کی شرائط کے مطابق ہو سکتی ہے۔",
            "Ujrat se katoti sirf is Act ki sharait ke mutabiq ho sakti hai.",
            "مزدوری وچوں کٹوتی ایس ایکٹ دیاں شرطاں مطابق ای ہو سکدی اے۔",
            "Wage deductions must follow the provisions of this Act.",
        ),
    ),
    ReviewedClaim(
        (NOTICE, None, None),
        (
            "adult and adolescents workers employed in all industrial and commercial establishments in the Province "
            "with effect from 01.07.2025",
            "Rs. 40,000/- per month (for 26 working days)",
            "Rs. 1,538.46/- per day (for eight working hours)",
            "Rs. 192.31/- per hour",
        ),
        (
            "پنجاب کے صنعتی اور تجارتی اداروں کے بالغ اور نوعمر کارکنوں کے لیے اس نوٹیفکیشن میں یکم جولائی ۲۰۲۵ سے "
            "کم از کم اجرت ۲۶ کام کے دنوں پر ۴۰٬۰۰۰ روپے ماہانہ، آٹھ گھنٹوں پر ۱٬۵۳۸٫۴۶ روپے روزانہ یا "
            "۱۹۲٫۳۱ روپے فی گھنٹہ مقرر ہے۔",
            "Is notice mein 1 July 2025 se Punjab ke sanati aur tijarati idaron ke baligh aur nau-umar karkunon ki "
            "kam az kam ujrat 26 kaam ke dinon par 40,000 rupay mahana, 8 ghanton par 1,538.46 rupay rozana "
            "ya 192.31 rupay fi ghanta hai.",
            "پنجاب دے صنعتی تے تجارتی اداریاں دے بالغ تے نوعمر مزدوراں لئی ایس نوٹس وچ یکم جولائی ۲۰۲۵ توں "
            "گھٹ توں گھٹ مزدوری ۲۶ کم والے دناں لئی ۴۰٬۰۰۰ روپے مہینے دی، اَٹھ گھنٹیاں لئی ۱٬۵۳۸٫۴۶ روپے دیہاڑی "
            "یا ۱۹۲٫۳۱ روپے فی گھنٹہ اے۔",
            "From 1 July 2025, this notice sets minimum rates for adult and adolescent workers in Punjab industrial "
            "and commercial establishments at Rs 40,000 per 26-working-day month, Rs 1,538.46 per eight-hour day "
            "or Rs 192.31 per hour.",
        ),
    ),
)
_LOCALES = {"ur": 0, "ur-roman": 1, "pa": 2, "en": 3}


def grounded_summary(passages: list[Passage], language: LibraryLanguage) -> list[SummaryClaim]:
    claims = []
    for passage in passages:
        if passage.verification_status != VerificationStatus.VERIFIED or passage.applicability:
            continue
        address = (passage.source_id, passage.section, passage.subsection)
        quote = f" {' '.join(tokens(passage.quote))} "
        for claim in _CLAIMS:
            if claim.address == address and all(
                f" {' '.join(tokens(evidence))} " in quote for evidence in claim.evidence
            ):
                claims.append(SummaryClaim(text=claim.text[_LOCALES[language]], passage_id=passage.passage_id))
    return claims
