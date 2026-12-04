"""Structured logging with a fixed telemetry schema and fail-closed treatment of free text."""

import json
import logging
import re
from datetime import UTC, datetime

from haqmera.observability.executions import ExecutionRecord

_EMAIL = re.compile(r"[\w.+%-]+@[\w.-]+\.[A-Za-z]{2,}", re.IGNORECASE)
_CNIC = re.compile(r"(?<!\d)\d{5}[- ]?\d{7}[- ]?\d(?!\d)")
_PHONE = re.compile(r"(?<![\w\d])(?:\+?92[\s.-]?|0)?\d(?:[\s().-]?\d){6,13}(?!\d)")
_SENSITIVE = re.compile(
    r"(?i)(?:authorization|bearer|token|text|message|prompt|name|phone|cnic|email|address|location|latitude|longitude)"
)
_EVENTS = frozenset(
    {
        "admin_features_updated",
        "admin_health_checked",
        "admin_login_failed",
        "admin_login_succeeded",
        "admin_password_change_failed",
        "admin_password_changed",
        "setup_completed",
        "execution_finished",
        "execution_storage_unavailable",
        "request_failed",
        "session_history_unavailable",
        "NON-PRODUCTION local-dev storage active",
    }
)


def redact(value: str) -> str:
    return _PHONE.sub("[REDACTED]", _CNIC.sub("[REDACTED]", _EMAIL.sub("[REDACTED]", value)))


_ERROR_TYPE = re.compile(r"[A-Za-z_][A-Za-z0-9_.]{0,80}")


class PIIRedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        event = record.msg if isinstance(record.msg, str) else None
        record.msg = event if event in _EVENTS and not record.args else "application_event"
        record.args = ()
        record.exc_info = None
        record.exc_text = None
        record.stack_info = None
        for key in list(vars(record)):
            if (
                key != "msg"
                and _SENSITIVE.search(key)
                and key not in {"name", "levelname", "pathname", "filename", "funcName", "exc_text"}
            ):
                vars(record).pop(key)
        record.__dict__.pop("message", None)
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        fields = {
            "at": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "event": redact(record.getMessage()),
        }
        error_type = getattr(record, "error_type", None)
        if isinstance(error_type, str) and _ERROR_TYPE.fullmatch(error_type):
            fields["error_type"] = error_type  # exception class name only: no message, args or traceback
        execution = getattr(record, "execution", None)
        if fields["event"] == "execution_finished" and isinstance(execution, ExecutionRecord):
            fields.update(
                execution.model_dump(
                    mode="json",
                    include={"request_id", "trace_id", "status", "duration_ms", "model_calls", "tool_calls"},
                )
            )
        return json.dumps(fields)


def configure_logging() -> None:
    logger = logging.getLogger("haqmera")
    if any(isinstance(handler.formatter, JsonFormatter) for handler in logger.handlers):
        return
    handler = logging.StreamHandler()
    handler.addFilter(PIIRedactionFilter())
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
