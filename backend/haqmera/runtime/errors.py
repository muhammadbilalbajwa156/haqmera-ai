"""Public failures carry a fixed error code and message."""

from haqmera.schemas.common import ErrorCode


class RuntimeFailure(Exception):
    error_code = ErrorCode.INTERNAL_ERROR
    http_status: int | None = None
    message = "The request could not be completed."

    def __init__(self) -> None:
        super().__init__(self.message)


class BudgetExceeded(RuntimeFailure):
    error_code = ErrorCode.BUDGET_EXCEEDED
    message = "The request exceeded its execution budget."


class DeadlineExceeded(RuntimeFailure):
    error_code = ErrorCode.TIMEOUT
    message = "The request timed out."


class RateLimited(RuntimeFailure):
    error_code = ErrorCode.RATE_LIMITED
    message = "Too many requests. Please try again shortly."

    def __init__(self, retry_after_seconds: int | None = None) -> None:
        super().__init__()
        self.retry_after_seconds = retry_after_seconds


class IdempotencyConflict(RuntimeFailure):
    error_code = ErrorCode.IDEMPOTENCY_CONFLICT
    message = "This idempotency key was already used with a different request."


class Conflict(RuntimeFailure):
    error_code = ErrorCode.CONFLICT
    message = "The resource has changed or the operation is already in progress."


class NotFound(RuntimeFailure):
    error_code = ErrorCode.NOT_FOUND
    message = "The requested resource was not found."


class Forbidden(RuntimeFailure):
    error_code = ErrorCode.FORBIDDEN
    message = "The operation requires permission or consent."


class ConsentRequired(Forbidden):
    error_code = ErrorCode.CONSENT_REQUIRED
    message = "The worker has not granted consent for this kind of record."


class InvalidRequest(RuntimeFailure):
    error_code = ErrorCode.VALIDATION_ERROR
    message = "The request is invalid."


class ConfirmationExpired(RuntimeFailure):
    error_code = ErrorCode.CONFIRMATION_EXPIRED
    message = "The confirmation has expired."


class Unauthenticated(RuntimeFailure):
    error_code = ErrorCode.UNAUTHENTICATED
    message = "A valid bearer token is required."


class Unavailable(RuntimeFailure):
    error_code = ErrorCode.STORAGE_UNAVAILABLE
    message = "Storage is temporarily unavailable."


class AuthUnavailable(RuntimeFailure):
    http_status = 503
    message = "Authentication service is temporarily unavailable."


class NotImplementedFeature(RuntimeFailure):
    error_code = ErrorCode.FEATURE_NOT_IMPLEMENTED
    message = "This feature is not available."
