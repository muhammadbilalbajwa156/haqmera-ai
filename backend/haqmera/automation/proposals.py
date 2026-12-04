"""Validated payloads shared by the assistant, orchestrator and approved-write boundary."""

from datetime import time
from typing import Literal

from pydantic import Field, field_validator, model_validator

from haqmera.schemas.assistant import Weekday
from haqmera.schemas.common import Intent, StrictModel
from haqmera.schemas.diary import DiaryRecordInput, RecordKind, RecordSource, ReminderCreate, ReminderKind


class DiaryProposal(StrictModel):
    records: list[DiaryRecordInput] = Field(min_length=1, max_length=2)
    source: RecordSource
    intent: Intent = Intent.ATTENDANCE_RECORD

    @model_validator(mode="after")
    def validate_records(self) -> "DiaryProposal":
        if self.intent not in {Intent.ATTENDANCE_RECORD, Intent.DAILY_WAGE_RECORD}:
            raise ValueError("invalid diary intent")
        if any(record.employment_id is None for record in self.records):
            raise ValueError("an employment ID is required")
        if any(
            record.kind in {RecordKind.PAYMENT, RecordKind.ADVANCE}
            and record.payment_date is None
            and record.work_date is None
            for record in self.records
        ):
            raise ValueError("a payment date is required")
        if len(self.records) == 2:
            work, payment = self.records
            if (
                work.kind != RecordKind.WORK_DAY
                or payment.kind != RecordKind.PAYMENT
                or work.employment_id != payment.employment_id
                or work.work_date != payment.work_date
            ):
                raise ValueError("a compound record must pair one work day with one payment")
        return self


class ReminderSchedule(ReminderCreate):
    kind: Literal[
        ReminderKind.DAILY_RECORD,
        ReminderKind.MISSING_RECORDS,
        ReminderKind.SALARY_UPCOMING,
        ReminderKind.SALARY_OVERDUE,
        ReminderKind.PAYMENT_FOLLOWUP,
        ReminderKind.WEEKLY_SUMMARY,
        ReminderKind.MONTHLY_SUMMARY,
    ]

    @field_validator("local_time")
    @classmethod
    def wall_clock(cls, value: time) -> time:
        if value.tzinfo is not None:
            raise ValueError("local time must be a Pakistan wall clock time")
        return value

    @field_validator("weekday")
    @classmethod
    def known_weekday(cls, value: str | None) -> str | None:
        return Weekday(value).value if value is not None else None

    @model_validator(mode="after")
    def cadence(self) -> "ReminderSchedule":
        if self.weekday is not None and self.day_of_month is not None:
            raise ValueError("set only one recurrence rule")
        return self
