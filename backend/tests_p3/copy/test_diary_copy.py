from decimal import Decimal

import pytest

from haqmera.automation.copy3 import GREETING, pick, render_alert, render_notification
from haqmera.schemas.diary import Alert, AlertKind, AlertSeverity, Notification

_LOCALES = [
    ("ur", "آپ کے ریکارڈ کے مطابق", "حساب کے مطابق فرق"),
    ("ur-roman", "Aap ke record ke mutabiq", "Hisaab ke mutabiq farq"),
    ("pa", "تہاڈے ریکارڈ دے حساب نال", "حساب دے مطابق فرق"),
    ("en", "According to your records", "calculated difference"),
]


def alert(kind: AlertKind, *, informational: bool = False) -> Alert:
    return Alert(
        alert_id="alert-001",
        user_id="worker",
        kind=kind,
        severity=AlertSeverity.WARNING,
        dedupe_key="alert-001",
        amount_pkr=Decimal("1200.50"),
        message_key=f"alert.{kind.value}",
        classification="information"
        if informational or kind in {AlertKind.UNEXPLAINED_DEDUCTION, AlertKind.REPEATED_PARTIAL}
        else "contractual_shortfall",
    )


@pytest.mark.parametrize(("locale", "records", "difference"), _LOCALES)
def test_consecutive_pay_uses_recorded_evidence_in_alert_and_notification(locale, records, difference):
    item = alert(AlertKind.CONSECUTIVE_UNDERPAYMENT)
    message = render_alert(item, locale).message
    assert message.startswith(records)
    assert difference in message and "1,200.50" in message

    notification = Notification(
        notification_id="notify-001",
        user_id="worker",
        source="alert",
        source_id=item.alert_id,
        delivery_key="notify-001",
        message_key=item.message_key,
    )
    assert render_notification(notification, locale)["body"].startswith(records)


@pytest.mark.parametrize(("locale", "records", "difference"), _LOCALES)
def test_computed_outstanding_in_greeting_is_attributed_to_records(locale, records, difference):
    assert pick(GREETING["outstanding"], locale).format(amount="1,200.50").startswith(records)


@pytest.mark.parametrize(
    ("kind", "phrase"),
    [
        (AlertKind.UNDERPAYMENT, "The calculated difference is Rs 1,200.50"),
        (AlertKind.OVERTIME_DISCREPANCY, "The calculated difference is Rs 1,200.50"),
        (AlertKind.OUTSTANDING_CARRIED, "The calculated difference is Rs 1,200.50"),
        (AlertKind.UNEXPLAINED_DEDUCTION, "Recorded deductions total Rs 1,200.50"),
        (AlertKind.REPEATED_PARTIAL, "Recorded partial payments total Rs 1,200.50"),
    ],
)
def test_alert_amount_distinguishes_calculated_and_recorded_money(kind, phrase):
    assert phrase in render_alert(alert(kind, informational=kind == AlertKind.OUTSTANDING_CARRIED), "en").message


def test_underpayment_copy_can_describe_a_pay_cycle_in_each_locale():
    phrases = ("اس مدت", "is muddat", "ایس مدت", "this period")
    for (locale, records, _), phrase in zip(_LOCALES, phrases, strict=True):
        message = render_alert(alert(AlertKind.UNDERPAYMENT), locale).message
        assert message.startswith(records)
        assert phrase in message
