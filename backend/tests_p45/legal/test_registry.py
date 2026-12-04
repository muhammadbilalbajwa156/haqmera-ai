from datetime import date, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from haqmera.legal.jurisdiction import jurisdiction_for_province
from haqmera.legal.registry import EmploymentRule, LegalRegistry, load_registry
from haqmera.schemas.rights import Jurisdiction, LegalTopic, SourceCategory, VerificationStatus

from .conftest import START, TODAY, provision, referral, schedule, source

PUNJAB = Jurisdiction.PUNJAB
FEDERAL = Jurisdiction.FEDERAL


@pytest.mark.parametrize("field", ["official_url", "last_verified"])
def test_verified_source_requires_evidence(field):
    with pytest.raises(ValidationError, match="needs an official_url and a last_verified date"):
        source(**{field: None})


@pytest.mark.parametrize("raw", ['{"sources":[{}]}', '{"permissions":[]}', '{"sources":null}', "{"])
def test_json_validation(raw):
    with pytest.raises(ValidationError):
        LegalRegistry.from_json(raw)


def test_duplicate_ids_rejected():
    with pytest.raises(ValueError, match="duplicate source_id"):
        LegalRegistry([source(), source()])


def test_orphan_provision_rejected():
    with pytest.raises(ValueError, match="missing source"):
        LegalRegistry(provisions=[provision(source())])


def test_wage_requires_notification():
    src = source()
    prov = provision(src, topic=LegalTopic.MINIMUM_WAGE)
    with pytest.raises(ValueError, match="invalid minimum wage schedule"):
        LegalRegistry([src], [prov], [schedule(prov)])


def test_wage_cannot_outlive_its_source():
    src = source(category=SourceCategory.NOTIFICATION, effective_to=START)
    prov = provision(src, topic=LegalTopic.MINIMUM_WAGE)
    with pytest.raises(ValueError, match="invalid minimum wage schedule"):
        LegalRegistry([src], [prov], [schedule(prov)])


def test_rule_rejects_missing_week_start():
    with pytest.raises(ValidationError, match="explicit week start"):
        EmploymentRule(provision_id="rule-1", workplaces=["factory"], kind="weekly_hours", value=Decimal(40))


def test_verified_referral_requires_matching_source():
    with pytest.raises(ValueError, match="matching verified source"):
        LegalRegistry(authorities=[referral(source(), "test-ref")])


def test_unverified_referral_must_omit_contact_details():
    item = referral(source(), "test-ref", verified=False).model_copy(update={"phone": "000"})
    with pytest.raises(ValueError, match="unverified authority has contact"):
        LegalRegistry(authorities=[item])


def test_province_before_federal_and_no_other_province():
    federal = source("test-federal", jurisdiction=FEDERAL)
    provincial = source("test-punjab")
    sindh = source("test-sindh", jurisdiction=Jurisdiction.SINDH)
    rows = LegalRegistry(
        [federal, provincial, sindh],
        [
            provision(federal, "fed-pay", heading="Wage payment"),
            provision(provincial, "pb-pay", heading="Salary"),
            provision(sindh, "sd-pay"),
        ],
    ).search("salary wage payment", jurisdictions=[FEDERAL, PUNJAB], on_date=TODAY)
    assert [row.citation.source_id for row in rows] == [provincial.source_id, federal.source_id]
    assert rows[0].citation.section_ref == rows[0].provision.section_ref
    assert rows[0].citation.official_url == provincial.official_url
    assert rows[0].citation.effective_date == START


@pytest.mark.parametrize("query", ["تنخواہ", "اجرت", "tankhwah", "ujrat", "salary", "دیہاڑی", "UJRAT!"])
def test_wage_aliases(query):
    src = source()
    doc = provision(src, summary_en="Timing of payment")
    rows = LegalRegistry([src], [doc]).search(query, jurisdictions=[PUNJAB], on_date=TODAY)
    assert [row.provision for row in rows] == [doc]
    assert rows[0].score > 0


@pytest.mark.parametrize(
    ("query", "topic"),
    [
        ("کم از کم اُجرت", LegalTopic.MINIMUM_WAGE),
        ("kam az kam ujrat", LegalTopic.MINIMUM_WAGE),
        ("اوور ٹائم", LegalTopic.OVERTIME),
        ("اِضافی گھنٹے", LegalTopic.OVERTIME),
        ("کم دے گھنٹے", LegalTopic.WORKING_HOURS),
    ],
)
def test_topic_queries(query, topic, registry):
    rows = registry.search(query, jurisdictions=[PUNJAB], on_date=TODAY, limit=1)
    assert topic in rows[0].provision.topics


@pytest.mark.parametrize("status", [VerificationStatus.OUTDATED, VerificationStatus.SUPERSEDED])
def test_historical_source_retrieval_needs_explicit_date(status):
    src = source(verification_status=status, effective_to=START)
    catalog = LegalRegistry([src], [provision(src)])
    assert catalog.search("salary", jurisdictions=[PUNJAB]) == []
    assert catalog.search("salary", jurisdictions=[PUNJAB], on_date=START + timedelta(days=1)) == []
    assert catalog.search("salary", jurisdictions=[PUNJAB], on_date=START - timedelta(days=1)) == []
    assert catalog.search("salary", jurisdictions=[PUNJAB], on_date=START)[0].citation.verification_status == status


def test_unverified_text_never_retrieved():
    src = source(verification_status=VerificationStatus.UNVERIFIED, last_verified=None)
    catalog = LegalRegistry([src], [provision(src)])
    assert catalog.sources() == []
    assert catalog.sources(include_unverified=True) == [src]
    assert catalog.search("salary", jurisdictions=[PUNJAB], on_date=TODAY) == []


def test_filter_and_limit(registry):
    assert registry.search("", jurisdictions=[PUNJAB], topics=[LegalTopic.WORKING_HOURS], on_date=TODAY, limit=2)
    assert registry.search("overtime", jurisdictions=[PUNJAB], topics=[LegalTopic.LEAVE], on_date=TODAY) == []
    assert registry.search("overtime", jurisdictions=[PUNJAB], on_date=TODAY, limit=0) == []
    assert registry.search("zzzzzz", jurisdictions=[PUNJAB], on_date=TODAY) == []


def test_registry_prevents_cached_mutation():
    r = load_registry()
    src = r.get_source("pb-domestic-workers-2019")
    assert src is not None
    src.title = "Changed title"
    assert r.get_source(src.source_id).title != src.title
    initial = r.authorities()
    initial[0].topics.clear()
    assert r.authorities()[0].topics


@pytest.mark.parametrize(("offset", "available"), [(-1, False), (0, True), (31, True), (32, False)])
def test_wage_date_bounds(offset, available):
    src = source(category=SourceCategory.NOTIFICATION)
    prov = provision(src, topic=LegalTopic.MINIMUM_WAGE)
    catalog = LegalRegistry([src], [prov], [schedule(prov, effective_to=START + timedelta(days=31))])
    result = catalog.minimum_wage(PUNJAB, START + timedelta(days=offset))
    assert (result is not None) == available
    if result:
        assert result.monthly_pkr == Decimal("16000")
        assert result.citation.provision_id == prov.provision_id


@pytest.mark.parametrize(
    "status", [VerificationStatus.UNVERIFIED, VerificationStatus.OUTDATED, VerificationStatus.SUPERSEDED]
)
def test_wages_only_from_verified_sources(status):
    src = source(category=SourceCategory.NOTIFICATION, verification_status=status, effective_to=START)
    prov = provision(src, topic=LegalTopic.MINIMUM_WAGE)
    catalog = LegalRegistry([src], [prov], [schedule(prov, effective_to=START)])
    assert catalog.minimum_wage(PUNJAB, START) is None


def test_selects_newest_applicable_wage_notice():
    old = source("old-wage", category=SourceCategory.NOTIFICATION)
    new = source("new-wage", category=SourceCategory.NOTIFICATION, effective_date=TODAY)
    p1 = provision(old, "old-provision", LegalTopic.MINIMUM_WAGE)
    p2 = provision(new, "new-provision", LegalTopic.MINIMUM_WAGE)
    catalog = LegalRegistry([old, new], [p1, p2], [schedule(p1), schedule(p2, effective_from=TODAY, hourly_pkr="101")])
    assert catalog.minimum_wage(PUNJAB, TODAY).citation.source_id == new.source_id
    assert catalog.minimum_wage(PUNJAB, TODAY - timedelta(days=1)).citation.source_id == old.source_id
    assert catalog.minimum_wage(Jurisdiction.SINDH, TODAY) is None


def test_conflicting_equal_date_wage_notices_are_ambiguous():
    src = source(category=SourceCategory.NOTIFICATION)
    prov = provision(src, topic=LegalTopic.MINIMUM_WAGE)
    catalog = LegalRegistry([src], [prov], [schedule(prov), schedule(prov, hourly_pkr="101")])
    assert catalog.minimum_wage(PUNJAB, START) is None


@pytest.mark.parametrize(
    ("value", "jurisdiction"),
    [
        ("Punjab", PUNJAB),
        ("لاہور", PUNJAB),
        ("Rawalpindi", PUNJAB),
        ("Karachi", Jurisdiction.SINDH),
        ("ICT", Jurisdiction.ISLAMABAD),
        ("islamabad_capital_territory", Jurisdiction.ISLAMABAD),
        ("خیبر پختونخوا", Jurisdiction.KHYBER_PAKHTUNKHWA),
        ("azad_jammu_kashmir", Jurisdiction.AZAD_KASHMIR),
        ("Quetta", Jurisdiction.BALOCHISTAN),
        ("", None),
        ("Lahore or Karachi", None),
        (None, None),
    ],
)
def test_existing_gazetteer_is_used(value, jurisdiction):
    assert jurisdiction_for_province(value) == jurisdiction


def test_production_data_historical_domestic_cutoff():
    r = load_registry()
    prior = r.search("domestic leave", jurisdictions=[PUNJAB], on_date=date(2025, 12, 31))
    assert any(item.provision.provision_id == "pb-domestic-6" for item in prior)
    assert all(
        item.citation.source_id != "pb-domestic-workers-2019"
        for item in r.search("domestic leave", jurisdictions=[PUNJAB], on_date=TODAY)
    )
    verified = [item for item in r.sources() if item.verification_status == VerificationStatus.VERIFIED]
    assert all(item.official_url and item.content_sha256 and item.last_verified for item in verified)


def test_production_harassment_prioritises_punjab_text():
    rows = load_registry().search("ہراسانی شکایت", jurisdictions=[PUNJAB], on_date=TODAY)
    assert rows[0].citation.jurisdiction == PUNJAB
    assert any(row.citation.jurisdiction == FEDERAL for row in rows)
