"""Authenticated worker-help lookup. Location travels in consent-gated headers."""

import re
from typing import Annotated
from urllib.parse import unquote

from fastapi import APIRouter, Header, Query, Request, Response

from haqmera.api.errors import API_ERROR_RESPONSES
from haqmera.api.routes import Caller, ok, services
from haqmera.core.localization import Locale
from haqmera.places.maps import ApproximateLocation
from haqmera.places.registry import OfficeKind, words
from haqmera.places.service import HelpNearbyResult, get_places_service
from haqmera.runtime.errors import ConsentRequired, InvalidRequest
from haqmera.schemas.common import ApiResponse, Language, Script
from haqmera.voice.preferences import effective_locale

router = APIRouter(tags=["places"], responses=API_ERROR_RESPONSES)
_LOOKUP_QUERY = {"district", "kind", "language", "script"}
_DECIMAL_COORDINATE = r"[+-]?[0-9]{1,3}(?:\.[0-9]{1,12})?"
_LOCATION = re.compile(rf"({_DECIMAL_COORDINATE}),({_DECIMAL_COORDINATE})")


@router.get("/places/help-nearby", response_model=ApiResponse[HelpNearbyResult])
async def help_nearby(
    request: Request,
    response: Response,
    principal: Caller,
    district: Annotated[str | None, Query(min_length=2, max_length=60)] = None,
    kind: OfficeKind | None = None,
    language: Language | None = None,
    script: Script | None = None,
    district_header: Annotated[str | None, Header(alias="X-HaqMera-District", max_length=720)] = None,
    location_header: Annotated[str | None, Header(alias="X-HaqMera-Location", max_length=40)] = None,
    share_location: Annotated[str | None, Header(alias="X-HaqMera-Location-Consent", max_length=3)] = None,
) -> ApiResponse[HelpNearbyResult]:
    response.headers["Cache-Control"] = "private, no-store"
    if any(
        key not in _LOOKUP_QUERY or len(request.query_params.getlist(key)) > 1 for key in request.query_params
    ) or any(
        len(request.headers.getlist(key)) > 1
        for key in ("X-HaqMera-District", "X-HaqMera-Location", "X-HaqMera-Location-Consent")
    ):
        raise InvalidRequest()
    if district_header is not None:
        if district is not None:
            raise InvalidRequest()
        try:
            district = unquote(district_header, errors="strict")
        except UnicodeError:
            raise InvalidRequest() from None
    if district is not None and not (2 <= len(district) <= 60 and words(district)):
        raise InvalidRequest()
    location = None
    if location_header is not None:
        if share_location != "yes":
            raise ConsentRequired()
        match = _LOCATION.fullmatch(location_header)
        if match is None:
            raise InvalidRequest()
        try:
            location = ApproximateLocation(float(match[1]), float(match[2]))
        except ValueError:
            raise InvalidRequest() from None
    elif share_location is not None:
        raise InvalidRequest()

    repo = services(request).repo
    prefs = await effective_locale(repo, principal.user_id) if language is None or script is None else None
    locale = Locale(language or prefs.language, script or prefs.script) if prefs else Locale(language, script)
    lookup = await get_places_service().lookup(
        repo,
        principal,
        locale,
        district=district,
        location=location,
        kind=kind,
        enrich_directions=district is not None,
    )
    return ok(request, lookup)
