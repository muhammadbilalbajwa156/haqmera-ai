"""Sanitized model failures shared with the request runtime."""

from haqmera.core.interfaces import ModelUsage
from haqmera.schemas.common import ErrorCode

RETRYABLE_MODEL_TURN_ERRORS = frozenset(
    {
        ErrorCode.MODEL_UNAVAILABLE,
        ErrorCode.MODEL_QUOTA_EXHAUSTED,
        ErrorCode.MODEL_AUTH_FAILED,
        ErrorCode.BILLING_UNAVAILABLE,
        ErrorCode.INVALID_MODEL_OUTPUT,
        ErrorCode.TIMEOUT,
    }
)


class ModelError(Exception):
    error_code = ErrorCode.MODEL_UNAVAILABLE

    def __init__(self, *, usage: ModelUsage | None = None) -> None:
        self.usage = usage
        super().__init__(self.error_code.value)


class ModelUnavailable(ModelError):
    pass


class ModelQuotaExhausted(ModelError):
    error_code = ErrorCode.MODEL_QUOTA_EXHAUSTED


class ModelAuthError(ModelError):
    error_code = ErrorCode.MODEL_AUTH_FAILED


class ModelBillingUnavailable(ModelError):
    error_code = ErrorCode.BILLING_UNAVAILABLE


class InvalidModelOutput(ModelError):
    error_code = ErrorCode.INVALID_MODEL_OUTPUT


class ModelTimeout(ModelError):
    error_code = ErrorCode.TIMEOUT
