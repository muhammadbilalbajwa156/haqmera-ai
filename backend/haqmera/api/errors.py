"""Map application failures to safe, stable envelopes without echoing submitted data."""

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from haqmera.runtime.errors import RateLimited, RuntimeFailure
from haqmera.schemas.common import ApiError, ApiResponse, ErrorCode

_HTTP_STATUS = {
    ErrorCode.VALIDATION_ERROR: 422,
    ErrorCode.UNAUTHENTICATED: 401,
    ErrorCode.FORBIDDEN: 403,
    ErrorCode.CONSENT_REQUIRED: 403,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.CONFLICT: 409,
    ErrorCode.IDEMPOTENCY_CONFLICT: 409,
    ErrorCode.RATE_LIMITED: 429,
    ErrorCode.BUDGET_EXCEEDED: 429,
    ErrorCode.TIMEOUT: 504,
    ErrorCode.MODEL_UNAVAILABLE: 503,
    ErrorCode.MODEL_QUOTA_EXHAUSTED: 503,
    ErrorCode.MODEL_AUTH_FAILED: 503,
    ErrorCode.BILLING_UNAVAILABLE: 503,
    ErrorCode.INVALID_MODEL_OUTPUT: 502,
    ErrorCode.CONFIRMATION_EXPIRED: 410,
    ErrorCode.FEATURE_NOT_IMPLEMENTED: 501,
    ErrorCode.STORAGE_UNAVAILABLE: 503,
    ErrorCode.INTERNAL_ERROR: 500,
}
API_ERROR_RESPONSES = {
    401: {"model": ApiResponse[None]},
    403: {"model": ApiResponse[None]},
    413: {"model": ApiResponse[None]},
    422: {"model": ApiResponse[None]},
    429: {"model": ApiResponse[None]},
    500: {"model": ApiResponse[None]},
    503: {"model": ApiResponse[None]},
    504: {"model": ApiResponse[None]},
}

_RETRYABLE = {
    ErrorCode.RATE_LIMITED,
    ErrorCode.TIMEOUT,
    ErrorCode.MODEL_UNAVAILABLE,
    ErrorCode.MODEL_QUOTA_EXHAUSTED,
    ErrorCode.STORAGE_UNAVAILABLE,
}
_MODEL_FAILURES = {
    ErrorCode.MODEL_UNAVAILABLE,
    ErrorCode.MODEL_QUOTA_EXHAUSTED,
    ErrorCode.MODEL_AUTH_FAILED,
    ErrorCode.BILLING_UNAVAILABLE,
    ErrorCode.INVALID_MODEL_OUTPUT,
}
_MESSAGES = {
    ErrorCode.MODEL_UNAVAILABLE: "AI assistance is temporarily unavailable. You can still enter wages directly.",
    ErrorCode.MODEL_QUOTA_EXHAUSTED: "AI quota is exhausted. You can still enter wages directly.",
    ErrorCode.MODEL_AUTH_FAILED: "AI authentication is unavailable. You can still enter wages directly.",
    ErrorCode.BILLING_UNAVAILABLE: "AI billing is unavailable. You can still enter wages directly.",
    ErrorCode.INVALID_MODEL_OUTPUT: "AI could not complete this request. You can still enter wages directly.",
}


def failure_code(exc: Exception) -> ErrorCode | None:
    if isinstance(exc, RuntimeFailure):
        return exc.error_code
    if type(exc).__module__.startswith("haqmera.models."):
        code = getattr(exc, "error_code", None)
        if isinstance(code, ErrorCode) and code in _MODEL_FAILURES | {ErrorCode.TIMEOUT}:
            return code
    return None


def failure_body(
    request_id: str,
    code: ErrorCode,
    message: str | None = None,
    *,
    retryable: bool | None = None,
) -> ApiResponse[None]:
    return ApiResponse[None](
        ok=False,
        request_id=request_id,
        error=ApiError(
            code=code,
            message=message or _MESSAGES.get(code, "The request could not be completed."),
            retryable=code in _RETRYABLE if retryable is None else retryable,
        ),
    )


def send_failure(envelope: ApiResponse[None], *, status: int | None = None) -> JSONResponse:
    assert envelope.error is not None
    code = envelope.error.code
    headers = {"WWW-Authenticate": "Bearer"} if code == ErrorCode.UNAUTHENTICATED else None
    return JSONResponse(envelope.model_dump(mode="json"), status_code=status or _HTTP_STATUS[code], headers=headers)


def handle_failure(request: Request, exc: RuntimeFailure) -> JSONResponse:
    response = send_failure(failure_body(request.state.request_id, exc.error_code, exc.message), status=exc.http_status)
    if isinstance(exc, RateLimited) and exc.retry_after_seconds is not None:
        response.headers["Retry-After"] = str(exc.retry_after_seconds)
    return response


def handle_validation(request: Request, _exc: RequestValidationError) -> JSONResponse:
    return send_failure(failure_body(request.state.request_id, ErrorCode.VALIDATION_ERROR, "The request is invalid."))


def handle_http(request: Request, exc: HTTPException) -> JSONResponse:
    if exc.status_code == 404:
        code = ErrorCode.NOT_FOUND
    elif exc.status_code == 405:
        code = ErrorCode.VALIDATION_ERROR
    else:
        code = next(
            (code for code, status in _HTTP_STATUS.items() if status == exc.status_code), ErrorCode.INTERNAL_ERROR
        )
    response = send_failure(failure_body(request.state.request_id, code), status=exc.status_code)
    if exc.headers and "Allow" in exc.headers:
        response.headers["Allow"] = exc.headers["Allow"]
    return response
