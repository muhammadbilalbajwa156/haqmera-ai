"""One structured Gemini extraction from private evidence, with no state-changing capability."""

import asyncio
from typing import Literal, Protocol

from google.genai import types
from pydantic import Field, ValidationError

from haqmera.core.interfaces import ExecutionContext, StructuredOutput
from haqmera.models.errors import InvalidModelOutput, ModelError, ModelTimeout, ModelUnavailable
from haqmera.models.genai_client import GenAIClient
from haqmera.prompts.registry import get_prompt
from haqmera.runtime.errors import InvalidRequest
from haqmera.schemas.common import Language, StrictModel, pakistan_today
from haqmera.schemas.diary import ExtractedPayment
from haqmera.schemas.registry import ModelTier
from haqmera.schemas.rights import (
    EVIDENCE_CONTENT_TYPES,
    EVIDENCE_MAX_BYTES,
    EvidenceCategory,
    ExtractedField,
    ExtractedFieldName,
)

_SUPPORTED = frozenset({"image/jpeg", "image/png", "image/webp", "application/pdf"})


class MultimodalPaymentModel(Protocol):
    async def generate_structured(
        self,
        *,
        tier: ModelTier,
        system_instruction: str,
        untrusted_input: list[types.Part],
        response_model: type[ExtractedPayment],
        max_output_tokens: int,
    ) -> StructuredOutput[ExtractedPayment]: ...


async def extract_payment(
    llm: GenAIClient | MultimodalPaymentModel | None,
    data: bytes,
    content_type: str,
    language: Language,
    ctx: ExecutionContext | None = None,
) -> tuple[ExtractedPayment, int]:
    if content_type not in _SUPPORTED or not 0 < len(data) <= 10 * 1024 * 1024:
        raise InvalidRequest()
    if llm is None:
        raise ModelUnavailable()
    prompt = get_prompt("evidence_payment.v1")
    parts = [
        types.Part.from_text(text=prompt.pack(Language(language), content_type=content_type)),
        types.Part.from_bytes(data=data, mime_type=content_type),
    ]
    provider_accounts = isinstance(llm, GenAIClient)
    if ctx is not None and not provider_accounts:
        ctx.charge_model_call()
    try:
        async with asyncio.timeout(ctx.remaining_seconds() if ctx is not None else None):
            options = {"max_retries": 0, "ctx": ctx} if provider_accounts else {}
            output = await llm.generate_structured(
                tier=ModelTier.LIGHTWEIGHT,
                system_instruction=prompt.system_instruction,
                untrusted_input=parts,
                response_model=ExtractedPayment,
                max_output_tokens=512,
                **options,
            )
    except TimeoutError:
        raise ModelTimeout() from None
    except ModelError as exc:
        if ctx is not None and not provider_accounts and exc.usage is not None:
            ctx.charge_model_call(exc.usage)
        raise
    if ctx is not None and not provider_accounts:
        ctx.charge_model_call(output.usage)
    try:
        payment = ExtractedPayment.model_validate(output.value.model_dump())
    except (AttributeError, ValidationError):
        raise InvalidModelOutput(usage=output.usage) from None
    if (
        (payment.payment_date is not None and payment.payment_date > pakistan_today())
        or (payment.period_from is None) != (payment.period_to is None)
        or (payment.period_from and payment.period_to and payment.period_from > payment.period_to)
    ):
        raise InvalidModelOutput(usage=output.usage)
    return payment, 1


class DocumentField(StrictModel):
    name: ExtractedFieldName
    value: str | None = Field(default=None, max_length=500)
    confidence: Literal["high", "medium", "low"]
    readable: bool


class DocumentCandidate(StrictModel):
    # Vertex rejects this schema with maxItems 40 (INVALID_ARGUMENT, measured 2026-12-01); 20 covers 11 field names.
    fields: list[DocumentField] = Field(default_factory=list, max_length=20)
    warning_codes: list[Literal["partial", "unreadable", "ambiguous"]] = Field(default_factory=list, max_length=3)


# STATEMENT is the frozen schema's transcription field. Audio calls may not emit any other field.
_AUDIO_MODELS = frozenset({"gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-3.8-flash"})


class MultimodalDocumentModel(Protocol):
    async def generate_structured(
        self,
        *,
        tier: ModelTier,
        system_instruction: str,
        untrusted_input: list[types.Part],
        response_model: type[DocumentCandidate],
        max_output_tokens: int,
    ) -> StructuredOutput[DocumentCandidate]: ...


async def extract_document(
    llm: GenAIClient | MultimodalDocumentModel | None,
    data: bytes,
    content_type: str,
    category: EvidenceCategory,
    language: Language,
    ctx: ExecutionContext | None = None,
) -> tuple[list[ExtractedField], list[str], int]:
    if content_type not in EVIDENCE_CONTENT_TYPES or not 0 < len(data) <= EVIDENCE_MAX_BYTES:
        raise InvalidRequest()
    audio = content_type.startswith("audio/")
    tier = ModelTier.LIGHTWEIGHT
    if audio:
        model_for = getattr(llm, "model_for", None)
        if model_for is None or model_for(tier).rsplit("/", 1)[-1] not in _AUDIO_MODELS:
            return [], ["unsupported"], 0
    if llm is None:
        raise ModelUnavailable()

    prompt = get_prompt("evidence_document.v1")
    metadata = {"category": EvidenceCategory(category).value, "content_type": content_type, "audio": audio}
    if content_type == "text/plain":
        try:
            document_text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise InvalidRequest() from None
        # Bound text independently of the upload limit, before expanding it into JSON or dispatching it.
        if len(document_text) > 24_000:
            return [], ["text_too_long"], 0
        parts = [types.Part.from_text(text=prompt.pack(Language(language), **metadata, document_text=document_text))]
    else:
        parts = [
            types.Part.from_text(text=prompt.pack(Language(language), **metadata)),
            types.Part.from_bytes(data=data, mime_type=content_type),
        ]

    provider_accounts = isinstance(llm, GenAIClient)
    if ctx is not None and not provider_accounts:
        ctx.charge_model_call()
    options = {"max_retries": 0, "ctx": ctx} if provider_accounts else {}
    try:
        async with asyncio.timeout(ctx.remaining_seconds() if ctx is not None else None):
            output = await llm.generate_structured(
                tier=tier,
                system_instruction=prompt.system_instruction,
                untrusted_input=parts,
                response_model=DocumentCandidate,
                max_output_tokens=3072,
                **options,
            )
    except TimeoutError:
        raise ModelTimeout() from None
    except ModelError as exc:
        if ctx is not None and not provider_accounts and exc.usage is not None:
            ctx.charge_model_call(exc.usage)
        raise
    if ctx is not None and not provider_accounts:
        ctx.charge_model_call(output.usage)
    try:
        candidate = DocumentCandidate.model_validate(output.value.model_dump())
    except (AttributeError, ValidationError):
        raise InvalidModelOutput(usage=output.usage) from None

    fields = []
    warnings = list(dict.fromkeys(candidate.warning_codes))
    for field in candidate.fields:
        if audio and field.name != ExtractedFieldName.STATEMENT:
            continue
        value = field.value.strip() if field.readable and field.value else None
        if content_type == "text/plain" and value and value not in document_text:
            value = None
        fields.append(
            ExtractedField(
                name=field.name,
                value=value or None,
                confidence=field.confidence if value else "low",
                readable=bool(value),
            )
        )
    if not any(field.readable for field in fields) and "unreadable" not in warnings:
        warnings.append("unreadable")
    return fields, warnings, 1
