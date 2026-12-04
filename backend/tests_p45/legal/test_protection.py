import pytest

from haqmera.contracts.copy import copy as contract_copy
from haqmera.core.localization import LOCALE_KEYS
from haqmera.legal.copy import render_copy
from haqmera.legal.protection import assess_protection
from haqmera.legal.registry import LegalRegistry, load_registry
from haqmera.schemas.rights import Jurisdiction, LegalTopic, ProtectionInput, ProtectionIssue, SourceCategory

from .conftest import referral, source


def test_ordinary_debt_prompts_for_coercion_without_emergency_options():
    result = assess_protection(
        ProtectionInput(
            issues=["unpaid_wages"],
            immediate_danger=False,
            documents_withheld=False,
            movement_restricted=False,
            debt_to_employer=True,
            jurisdiction="punjab",
        ),
        registry=load_registry(),
    )
    assert not result.urgent
    assert result.questions == ["ask_debt_coercion"]
    assert result.model_calls == 0
    assert not {"reach_safety", "seek_emergency_help"}.intersection(result.options)
    assert not any(row.emergency for row in result.referrals)


@pytest.mark.parametrize(
    "locale,opening",
    [
        ("ur", "یہ ملازمت کے معاہدے کا مسودہ ہے۔"),
        ("ur-roman", "Yeh mulazmat ke moahiday ka maswada hai."),
        ("pa", "ایہہ نوکری دے معاہدے دا مسودہ اے۔"),
        ("en", "This is a draft employment contract."),
    ],
)
def test_contract_notice_identifies_the_document_as_a_contract_draft(locale, opening):
    assert contract_copy(locale, "draft_notice").startswith(opening)


@pytest.mark.parametrize("flag", ["immediate_danger", "movement_restricted", "documents_withheld"])
def test_an_affirmative_safety_indicator_triggers_urgent_path(flag):
    result = assess_protection(
        ProtectionInput(issues=[ProtectionIssue.OTHER], jurisdiction=Jurisdiction.PUNJAB, **{flag: True}),
        registry=load_registry(),
    )
    assert result.urgent and result.options[:2] == ["reach_safety", "seek_emergency_help"]
    assert [item.authority_id for item in result.referrals[:2]] == ["punjab-police", "punjab-rescue"]
    assert result.model_calls == 0


def test_forced_labour_questions_only_for_unanswered_indicators():
    inp = ProtectionInput(
        issues=[ProtectionIssue.FORCED_LABOUR],
        immediate_danger=False,
        documents_withheld=None,
        movement_restricted=True,
    )
    result = assess_protection(inp, registry=LegalRegistry())
    assert result.urgent
    assert result.questions == ["ask_documents_withheld"]
    assert result.referrals == []
    assert "document_only_if_safe" in result.documentation_tips


def test_clear_immediate_danger_skips_forced_labour_questions():
    result = assess_protection(
        ProtectionInput(issues=[ProtectionIssue.FORCED_LABOUR], immediate_danger=True),
        registry=load_registry(),
    )
    assert result.questions == []
    assert all(item.jurisdiction == Jurisdiction.FEDERAL for item in result.referrals)


def test_routine_pay_dispute_questions_and_safety_copy():
    result = assess_protection(ProtectionInput(issues=[ProtectionIssue.UNPAID_WAGES]), registry=load_registry())
    assert not result.urgent
    assert result.questions == ["ask_immediate_danger"]
    assert "save_wage_records" in result.documentation_tips
    for locale in LOCALE_KEYS:
        assert all(render_copy(locale, key) for key in result.documentation_tips + result.options + result.questions)


def test_harassment_referral_uses_issue_jurisdiction_and_excludes_unverified():
    pb = source("punjab-contact", category=SourceCategory.AUTHORITY_PAGE)
    federal = source("federal-contact", category=SourceCategory.AUTHORITY_PAGE, jurisdiction=Jurisdiction.FEDERAL)
    sindh = source("sindh-contact", category=SourceCategory.AUTHORITY_PAGE, jurisdiction=Jurisdiction.SINDH)
    topic = [LegalTopic.HARASSMENT]
    catalog = LegalRegistry(
        [pb, federal, sindh],
        authorities=[
            referral(pb, "local-referral", topics=topic),
            referral(pb, "unverified-referral", topics=topic, verified=False),
            referral(federal, "federal-referral", topics=topic),
            referral(sindh, "sindh-referral", topics=topic),
            referral(pb, "unrelated-referral"),
            referral(pb, "emergency-referral", emergency=True),
        ],
    )
    result = assess_protection(
        ProtectionInput(issues=[ProtectionIssue.HARASSMENT], jurisdiction=Jurisdiction.PUNJAB, immediate_danger=False),
        registry=catalog,
    )
    assert [item.authority_id for item in result.referrals] == ["local-referral", "federal-referral"]
    assert not result.urgent and result.questions == []


def test_threats_prompt_essential_questions_and_trusted_support():
    result = assess_protection(
        ProtectionInput(issues=[ProtectionIssue.THREATS], jurisdiction=Jurisdiction.SINDH, immediate_danger=False),
        registry=load_registry(),
    )
    assert result.questions == ["ask_documents_withheld", "ask_movement_restricted", "ask_debt_coercion"]
    assert result.options == ["contact_trusted_person"]
