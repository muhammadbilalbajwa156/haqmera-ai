"""Natural spoken review approval and skip requests in voice onboarding."""

import pytest

from haqmera.assistant.onboarding_voice import asks_to_skip, review_approval
from haqmera.assistant.parsing import job_given_as_name, name_given_as_job


@pytest.mark.parametrize(
    "heard",
    [
        "جی ہاں",
        "جی ہاں، سب درست ہے",
        "جی ہاں سب ٹھیک ہے۔",
        "جی ہاں، سب ٹھیک اے",
        "ہاں جی بالکل ٹھیک ہے",
        "Yes, everything is correct.",
        "yes that's right",
        "haan ji sab theek hai",
        "جی ہاں محفوظ کر دو",
    ],
)
def test_plain_spoken_yes_approves_the_profile_review(heard):
    assert review_approval(heard) is True


@pytest.mark.parametrize(
    "heard",
    [
        "جی نہیں",
        "جی ہاں لیکن نام غلط ہے",
        "ہاں مگر شہر بدل دو",
        "نئیں، ٹھیک نئیں اے",
        "yes but the name is wrong",
        "no",
        "سب درست ہے",  # no explicit yes
        "جی ہاں نہ",
        "جی ہاں میرا نام محمد بلال ہے",  # extra content is not a plain approval
        "",
        "Yes, change the city",
    ],
)
def test_negation_corrections_or_extra_content_never_approve(heard):
    assert review_approval(heard) is False


@pytest.mark.parametrize(
    "heard",
    [
        "یہ سوال چھوڑ دیں",
        "ایہہ سوال چھڈ دیو",
        "یہ سہی دیو سوال چھوٹ دیو",
        "skip this question",
        "Skip",
        "sawal chhor do",
    ],
)
def test_spoken_skip_requests_are_recognised(heard):
    assert asks_to_skip(heard)


@pytest.mark.parametrize("heard", ["محمد بلال باجوہ", "روز دے پندرہ سو", "میں نے نوکری چھوڑ دی تھی", "Skipper Traders"])
def test_ordinary_answers_are_not_skip_requests(heard):
    assert not asks_to_skip(heard)


@pytest.mark.parametrize(
    ("answer", "heard", "rejected"),
    [
        ("راج مستری", "میں راج مستری آں", True),
        ("mason", "I am a mason", True),
        ("مزدور", "مزدور", True),
        ("محمد بلال باجوہ", "میرا ناں محمد بلال باجوہ اے", False),
        ("علی لوہار", "میرا نام علی لوہار ہے", False),
        ("Ali Raza", "Ali Raza", False),
        (None, "", False),
    ],
)
def test_a_job_title_is_not_accepted_as_a_spoken_name(answer, heard, rejected):
    assert job_given_as_name(answer, heard) is rejected


@pytest.mark.parametrize(
    ("answer", "heard", "rejected"),
    [
        ("My name is Mohammed Bilal Bajwa", "My name is Mohammed Bilal Bajwa", True),
        ("محمد بلال باجوہ", "میرا نام محمد بلال باجوہ ہے", True),
        ("راج مستری", "میں راج مستری آں", False),
        ("mason", "I work as a mason", False),
        ("security guard", "I am a security guard", False),
    ],
)
def test_a_spoken_name_is_not_accepted_as_the_occupation(answer, heard, rejected):
    assert name_given_as_job(answer, heard) is rejected
