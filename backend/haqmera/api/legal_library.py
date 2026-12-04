"""Authenticated access to verbatim passages from the official Punjab legal library."""

from fastapi import APIRouter, Request

from haqmera.api.agent import _context
from haqmera.api.errors import API_ERROR_RESPONSES
from haqmera.api.routes import Caller, ok, services
from haqmera.legal.library.config import library_settings
from haqmera.legal.library.service import LegalLibrary, LibrarySearchRequest, LibrarySearchResult
from haqmera.schemas.common import ApiResponse
from haqmera.voice.preferences import effective_locale

router = APIRouter(responses=API_ERROR_RESPONSES)


@router.post("/rights/library/search", response_model=ApiResponse[LibrarySearchResult])
async def search_legal_library(
    request: Request, principal: Caller, body: LibrarySearchRequest
) -> ApiResponse[LibrarySearchResult]:
    """Find official text and provide reviewed explanations when the excerpts support them."""
    ctx = _context(request, principal)
    if body.language is None:
        locale = await effective_locale(services(request).repo, principal.user_id)
        body = body.model_copy(update={"language": locale.key})
    backend = getattr(request.app.state, "legal_library", None)
    library = backend if backend is not None else LegalLibrary(library_settings())
    return ok(request, await library.search(body, ctx=ctx))
