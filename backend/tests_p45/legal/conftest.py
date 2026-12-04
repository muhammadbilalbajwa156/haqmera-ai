"""Synthetic legal rules for deterministic unit tests. These are test inputs, not legal sources."""

from datetime import date
from decimal import Decimal

import pytest

from haqmera.legal.registry import EmploymentRule, LegalRegistry, WageSchedule
from haqmera.schemas.rights import (
    Authority,
    Jurisdiction,
    LegalProvision,
    LegalSource,
    LegalTopic,
    SourceCategory,
    VerificationStatus,
)

START = date(2026, 8, 1)
TODAY = date(2026, 11, 30)
OWNER = "test-worker"
JOB = "test-job-123"


def source(key="sample-source", **overrides):
    values = {
        "source_id": key,
        "title": "Synthetic source",
        "issuing_authority": "Test only",
        "jurisdiction": Jurisdiction.PUNJAB,
        "category": SourceCategory.STATUTE,
        "official_url": f"https://example.invalid/{key}",
        "publication_date": START,
        "effective_date": START,
        "last_verified": TODAY,
        "verification_status": VerificationStatus.VERIFIED,
    }
    return LegalSource.model_validate(values | overrides)


def provision(src, key="sample-provision", topic=LegalTopic.WAGE_PAYMENT, **overrides):
    return LegalProvision.model_validate(
        {
            "provision_id": key,
            "source_id": src.source_id,
            "section_ref": "10.",
            "heading": "Time of wage payment",
            "text": "Synthetic legal passage for tests only.",
            "summary_en": "Salary payment and receipt.",
            "topics": [topic],
        }
        | overrides
    )


def schedule(prov, **overrides):
    return WageSchedule.model_validate(
        {
            "provision_id": prov.provision_id,
            "jurisdiction": Jurisdiction.PUNJAB,
            "applies_to": "Synthetic time-rated factory and shop category",
            "effective_from": START,
            "monthly_pkr": "16000",
            "daily_pkr": "800",
            "hourly_pkr": "100",
            "workplaces": ["factory", "shop"],
            "monthly_days": 20,
            "daily_hours": "8",
            "requires_worker_category": False,
        }
        | overrides
    )


@pytest.fixture
def registry():
    wage = source("fake-minimum-wage", category=SourceCategory.NOTIFICATION)
    law = source("fake-workplace-law", effective_date=date(2026, 7, 1))
    scope = [wage, law]
    floor = provision(wage, "fake-wage-rate", LegalTopic.MINIMUM_WAGE, heading="Minimum wage")
    factory = provision(law, "fake-factory-hours", LegalTopic.WORKING_HOURS, heading="Factory working hours")
    shop = provision(law, "fake-shop-hours", LegalTopic.WORKING_HOURS, heading="Shop working hours")
    domestic = provision(law, "fake-domestic-hours", LegalTopic.WORKING_HOURS, heading="Domestic working hours")
    overtime = provision(law, "fake-factory-overtime", LegalTopic.OVERTIME, heading="Overtime")
    timing = provision(law, "fake-pay-deadline", LegalTopic.WAGE_PAYMENT, heading="Pay deadline")
    rules = [
        EmploymentRule(provision_id=factory.provision_id, kind="daily_hours", workplaces=["factory"], value=Decimal(9)),
        EmploymentRule(provision_id=shop.provision_id, kind="daily_hours", workplaces=["shop"], value=Decimal(10)),
        EmploymentRule(
            provision_id=domestic.provision_id, kind="daily_hours", workplaces=["domestic"], value=Decimal(6)
        ),
        EmploymentRule(
            provision_id=factory.provision_id,
            kind="weekly_hours",
            workplaces=["factory"],
            value=Decimal(45),
            week_start=0,
        ),
        EmploymentRule(
            provision_id=overtime.provision_id,
            kind="overtime_multiplier",
            workplaces=["factory"],
            value=Decimal(2),
            daily_trigger_hours=Decimal(9),
            time_rate_only=True,
        ),
        EmploymentRule(provision_id=timing.provision_id, kind="payment_days", workplaces=["factory"], value=Decimal(5)),
    ]
    return LegalRegistry(
        scope, [floor, factory, shop, domestic, overtime, timing], [schedule(floor)], employment_rules=rules
    )


def referral(src, key, *, topics=None, emergency=False, verified=True):
    return Authority(
        authority_id=key,
        name="Synthetic authority",
        jurisdiction=src.jurisdiction,
        kind="helpline",
        topics=topics or [LegalTopic.FORCED_LABOUR],
        emergency=emergency,
        source_url=src.official_url if verified else None,
        last_verified=TODAY if verified else None,
        verification_status=VerificationStatus.VERIFIED if verified else VerificationStatus.UNVERIFIED,
    )
