"""Read-only Gemini Live legal-library tool for use inside the authenticated bridge."""

from collections.abc import Awaitable, Callable
from decimal import Decimal

from pydantic import Field, StrictStr

from haqmera.core.interfaces import ExecutionContext
from haqmera.legal.library.config import SEARCH_COST_USD, library_settings
from haqmera.legal.library.service import LegalLibrary, LibrarySearchRequest, render_library_message
from haqmera.schemas.common import ErrorCode, Language, StrictModel
from haqmera.schemas.rights import VerificationStatus
from haqmera.voice_live.usage import Usage

TOOL_NAME = "search_legal_library"
TOOL_DESCRIPTION = (
    "Find exact quotations in the official Punjab labour documents when ask_rights lacks a matching provision. "
    "Give only the labour-law subject or document and section. Omit worker details. "
    "Relay only verified statements with citations. If the tool returns archival passages, say their "
    "commencement is unverified and refer to the displayed quotation for background only."
)


class LibraryToolArgs(StrictModel):
    question: StrictStr = Field(min_length=3, max_length=600)


async def search_legal_library(
    args: LibraryToolArgs,
    *,
    language: Language,
    ctx: ExecutionContext,
    usage: Usage,
    max_estimated_usd: Decimal,
    max_rights_calls: int,
    emit: Callable[[dict], Awaitable[None]],
    library: LegalLibrary | None = None,
) -> dict:
    if usage.rights_calls >= max_rights_calls:
        return {"status": "error", "code": ErrorCode.BUDGET_EXCEEDED.value}
    usage.rights_calls += 1
    available = max(Decimal(0), max_estimated_usd - usage.known_cost)
    library = library or LegalLibrary(library_settings())
    # Hold a reservation across cancellation when the provider might have received the request.
    reserved = SEARCH_COST_USD if library.settings.enabled and available >= SEARCH_COST_USD else Decimal(0)
    usage.estimated_tool_cost += reserved
    result = await library.search(
        LibrarySearchRequest(query=args.question, language=language.value),
        ctx=ctx,
        spend_limit=available,
    )
    usage.estimated_tool_cost += result.estimated_search_usd - reserved

    payload = result.model_dump(mode="json", exclude={"estimated_search_usd", "provider"})
    if result.passages:
        await emit({"type": "legal_library", **payload})
    summary = {item.passage_id: item.text for item in result.summary}
    return {
        "status": result.status,
        "guidance": result.message or render_library_message(result),
        "verified_statements": [
            {
                "text": summary[passage.passage_id],
                "sources": [
                    {
                        "title": passage.document_title,
                        "section": passage.section,
                        "subsection": passage.subsection,
                        "url": str(passage.source_url),
                    }
                ],
            }
            for passage in result.passages
            if passage.verification_status == VerificationStatus.VERIFIED
            and not passage.applicability
            and passage.passage_id in summary
        ][:2],
        "archival_passages": [
            {"title": passage.document_title, "section": passage.section, "status": passage.applicability}
            for passage in result.passages
            if passage.applicability
        ][:2],
    }
