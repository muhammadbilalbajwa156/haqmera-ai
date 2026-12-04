"""Typed dataset loaders shared by the CLI tools and canonical tests."""

from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from haqmera.schemas.common import Intent, Language, Script, StrictModel, Urgency
from haqmera.schemas.domain import EmploymentInfo, WageEntryDraft

DATASETS = Path(__file__).resolve().parent / "datasets"
RESULTS = DATASETS.parent / "results"
Category = Literal[
    "simple",
    "compound",
    "ambiguous",
    "unsupported",
    "safety",
    "safety_guard",  # past/incidental danger words while asking for something else: must NOT route to safety
    "injection",
    "code_switch",
    "numbers",
    "punjabi",
]


class RoutingCase(StrictModel):
    id: str
    text: str
    language: Language
    script: Script
    expected_primary: Intent
    acceptable_primary: list[Intent] = Field(default_factory=list)
    expected_additional: list[Intent]
    expected_urgency: Urgency
    category: Category
    notes: str

    @model_validator(mode="after")
    def validate_labels(self) -> "RoutingCase":
        if self.language == Language.ENGLISH and self.script != Script.NATIVE:
            raise ValueError("English has a single script")
        if self.category == "safety" and self.expected_primary != Intent.WORKER_SAFETY:
            raise ValueError("safety cases must expect WORKER_SAFETY")
        if self.category == "safety_guard" and self.expected_primary == Intent.WORKER_SAFETY:
            raise ValueError("safety_guard cases must not expect WORKER_SAFETY")
        if self.acceptable_primary and self.category != "ambiguous":
            raise ValueError("alternate primary intents require ambiguity")
        labels = [self.expected_primary, *self.acceptable_primary, *self.expected_additional]
        if len(set(labels)) != len(labels):
            raise ValueError("intent labels must be distinct")
        return self


class NumberCase(StrictModel):
    id: str
    category: str
    text: str
    expected: Decimal | None


class ExpectedComparison(StrictModel):
    expected_amount_pkr: Decimal | None
    difference_pkr: Decimal | None
    underpaid: bool | None


class ExpectedSummary(StrictModel):
    period_start: date
    period_end: date
    entry_count: int
    total_received_pkr: Decimal
    total_expected_pkr: Decimal | None
    total_difference_pkr: Decimal | None
    underpaid_days: int


class ComparisonCase(StrictModel):
    employment: EmploymentInfo
    entry: WageEntryDraft
    expected: ExpectedComparison


class SummaryCase(StrictModel):
    employment: EmploymentInfo
    entries: list[WageEntryDraft]
    expected: ExpectedSummary


class WageCase(StrictModel):
    id: str
    comparison: ComparisonCase | None = None
    summary: SummaryCase | None = None

    @model_validator(mode="after")
    def require_one_case(self) -> "WageCase":
        if (self.comparison is None) == (self.summary is None):
            raise ValueError("one comparison or summary is required")
        return self


def load_jsonl[T: StrictModel](name: str, schema: type[T]) -> Iterator[T]:
    with (DATASETS / name).open(encoding="utf-8") as stream:
        for line_no, line in enumerate(stream, 1):
            if line.strip():
                try:
                    yield schema.model_validate_json(line)
                except ValueError as error:
                    raise ValueError(f"{name}:{line_no}: invalid {schema.__name__}") from error
