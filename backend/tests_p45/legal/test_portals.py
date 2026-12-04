"""Verified official complaint portals: registry data, issue mapping, exposure rules and localized copy."""

from datetime import date
from urllib.parse import urlsplit

import pytest

from haqmera.legal.portals import (
    LOCALES,
    PortalIssue,
    complaint_portals,
    destinations,
    localize,
    official_url,
    portal_issue,
    suggested_authority,
)
from haqmera.legal.protection import assess_protection
from haqmera.legal.registry import load_registry
from haqmera.rights_copy import matches_reply_script
from haqmera.schemas.rights import (
    Authority,
    IssueCategory,
    Jurisdiction,
    LegalTopic,
    ProtectionInput,
    ProtectionIssue,
    SourceCategory,
    VerificationStatus,
)

PUNJAB = Jurisdiction.PUNJAB
FEDERAL = Jurisdiction.FEDERAL
RETRIEVED = date(2026, 12, 2)
NEW_PORTALS = {"pk-citizen-portal", "pk-wafaqi-mohtasib", "pb-ombudsman", "fospah"}
# Hosts checked on the issuing government's own site on 2026-12-02. Adding a host needs a new verification.
OFFICIAL_HOSTS = {
    "web.citizenportal.gov.pk",
    "citizenportal.gov.pk",
    "mohtasib.gov.pk",
    "ombudsmanpunjab.gov.pk",
    "complaints.fospah.gov.pk",
    "fospah.gov.pk",
}


def ids(rows):
    return [row.authority_id for row in rows]


def test_bundled_registry_has_verified_official_portals():
    registry = load_registry()
    portals = [item for item in registry.authorities() if item.portal_url is not None]
    assert {item.authority_id for item in portals} == NEW_PORTALS
    sources = {str(item.official_url): item for item in registry.sources()}
    for item in portals:
        assert item.verification_status == VerificationStatus.VERIFIED
        assert item.last_verified == RETRIEVED
        assert not item.emergency
        assert official_url(item.portal_url) and official_url(item.source_url)
        assert urlsplit(str(item.portal_url)).hostname in OFFICIAL_HOSTS
        assert urlsplit(str(item.source_url)).hostname in OFFICIAL_HOSTS
        assert item.submission_steps
        source = sources[str(item.source_url)]
        assert source.verification_status == VerificationStatus.VERIFIED
        assert source.category == SourceCategory.AUTHORITY_PAGE
        assert source.last_verified == RETRIEVED and source.jurisdiction == item.jurisdiction
        assert source.content_sha256 and source.verification_note


def test_every_verified_contact_is_on_an_official_https_domain():
    for item in load_registry().authorities():
        assert item.source_url is not None and official_url(item.source_url), item.authority_id
        assert item.portal_url is None or official_url(item.portal_url), item.authority_id


@pytest.mark.parametrize(
    "url",
    [
        "http://web.citizenportal.gov.pk/",
        "https://citizenportal.gov.pk.example.com/",
        "https://gov.pk/",
        "https://user@mohtasib.gov.pk/",
        "https://mohtasib.gov.pk:8443/",
        "https://portal.invalid/",
        "javascript:alert(1)",
    ],
)
def test_non_official_urls_are_rejected(url):
    assert not official_url(url)


@pytest.mark.parametrize(
    ("issue", "jurisdiction", "expected"),
    [
        (PortalIssue.WAGES, PUNJAB, ["pk-citizen-portal"]),
        (PortalIssue.UNSAFE_CONDITIONS, PUNJAB, ["pk-citizen-portal"]),
        (PortalIssue.HARASSMENT, PUNJAB, ["punjab-ombudsperson", "punjab-women-helpline", "fospah"]),
        (PortalIssue.HARASSMENT, FEDERAL, ["fospah"]),
        (PortalIssue.SOCIAL_SECURITY, PUNJAB, ["pk-citizen-portal", "pb-ombudsman", "pk-wafaqi-mohtasib"]),
        (PortalIssue.SOCIAL_SECURITY, Jurisdiction.SINDH, ["pk-citizen-portal", "pk-wafaqi-mohtasib"]),
        (PortalIssue.GOVERNMENT_SERVICE, PUNJAB, ["pb-ombudsman", "pk-wafaqi-mohtasib", "pk-citizen-portal"]),
        (PortalIssue.OTHER, None, ["pk-citizen-portal"]),
    ],
)
def test_issue_maps_to_verified_destinations(issue, jurisdiction, expected):
    assert ids(destinations(load_registry(), issue, jurisdiction)) == expected


def test_portals_exclude_referrals_without_a_link():
    registry = load_registry()
    assert ids(complaint_portals(registry, PortalIssue.HARASSMENT, PUNJAB)) == ["fospah"]
    assert ids(complaint_portals(registry, PortalIssue.WAGES, PUNJAB)) == ["pk-citizen-portal"]


@pytest.mark.parametrize(
    ("issue", "expected"),
    [
        (IssueCategory.UNPAID_WAGES, "pk-citizen-portal"),
        (IssueCategory.BELOW_MINIMUM_WAGE, "pk-citizen-portal"),
        (IssueCategory.UNFAIR_DEDUCTIONS, "pk-citizen-portal"),
        (IssueCategory.UNSAFE_CONDITIONS, "pk-citizen-portal"),
        (IssueCategory.HARASSMENT, "punjab-women-helpline"),
        (IssueCategory.OTHER, "pk-citizen-portal"),
    ],
)
def test_complaint_suggestion_follows_the_issue(issue, expected):
    item = suggested_authority(load_registry(), issue, PUNJAB)
    assert item is not None and item.authority_id == expected
    assert portal_issue(issue) in PortalIssue


def test_no_suggestion_without_a_known_jurisdiction():
    assert suggested_authority(load_registry(), IssueCategory.UNPAID_WAGES, None) is None


class _Registry:
    def __init__(self, *rows):
        self.rows = {row.authority_id: row for row in rows}

    def get_authority(self, authority_id):
        return self.rows.get(authority_id)


def _authority(**changes):
    values = {
        "authority_id": "pk-citizen-portal",
        "name": "Fixture",
        "jurisdiction": FEDERAL,
        "topics": [LegalTopic.WAGE_PAYMENT],
        "kind": "other",
        "portal_url": "https://web.citizenportal.gov.pk/",
        "source_url": "https://citizenportal.gov.pk/",
        "verification_status": VerificationStatus.VERIFIED,
        "last_verified": RETRIEVED,
    }
    return Authority(**{**values, **changes})


@pytest.mark.parametrize(
    "changes",
    [
        {"verification_status": VerificationStatus.UNVERIFIED, "last_verified": None},
        {"last_verified": None},
        {"source_url": None},
        {"source_url": "https://example.com/"},
        {"emergency": True},
    ],
)
def test_only_verified_official_records_are_exposed(changes):
    registry = _Registry(_authority(**changes))
    assert destinations(registry, PortalIssue.WAGES, PUNJAB) == []
    assert suggested_authority(registry, IssueCategory.UNPAID_WAGES, PUNJAB) is None


def test_unofficial_portal_link_is_removed():
    registry = _Registry(_authority(portal_url="https://portal.example.com/"))
    [item] = destinations(registry, PortalIssue.WAGES, PUNJAB)
    assert item.portal_url is None
    assert complaint_portals(registry, PortalIssue.WAGES, PUNJAB) == []


def test_no_registry_means_no_portals():
    assert destinations(None, PortalIssue.WAGES, PUNJAB) == []


@pytest.mark.parametrize("locale", LOCALES)
def test_localized_copy_matches_verified_steps_and_script(locale):
    registry = load_registry()
    for authority_id in NEW_PORTALS | {"punjab-ombudsperson", "punjab-women-helpline"}:
        authority = registry.get_authority(authority_id)
        option = localize(authority, locale)
        assert len(option.steps) == len(authority.submission_steps)
        assert option.needs_native_review is (locale != "en")
        assert option.authority == authority
        for text in [option.name, *option.steps]:
            assert matches_reply_script(locale, text) if locale != "en" else text.isascii(), (authority_id, text)
        if locale == "en":
            assert option.steps == authority.submission_steps
        assert "HaqMera" in option.note


def test_protection_referrals_include_wage_portal_and_keep_emergency_first():
    registry = load_registry()
    calm = assess_protection(
        ProtectionInput(issues=[ProtectionIssue.UNPAID_WAGES], immediate_danger=False, jurisdiction=PUNJAB),
        registry=registry,
    )
    assert "pk-citizen-portal" in ids(calm.referrals)
    assert all(not item.emergency for item in calm.referrals)
    urgent = assess_protection(
        ProtectionInput(issues=[ProtectionIssue.UNPAID_WAGES], immediate_danger=True, jurisdiction=PUNJAB),
        registry=registry,
    )
    assert ids(urgent.referrals)[:2] == ["punjab-police", "punjab-rescue"]
