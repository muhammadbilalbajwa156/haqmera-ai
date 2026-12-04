"""Expose the verified office directory to an authenticated Live connection."""

from collections.abc import Awaitable, Callable

from google.genai import types

from haqmera.agents.help_nearby import HELP_NEARBY_TOOL, HelpNearbyArgs
from haqmera.core.interfaces import Principal, Repository
from haqmera.core.localization import Locale
from haqmera.places.service import PlacesService, get_places_service

DESCRIPTION = (
    "Find a verified nearby worker-help office when the worker asks. Use an explicitly named district only, "
    "or omit it to use the saved district. For a labour office set kind to labour. "
    "This tool accepts no GPS data. Speak the returned short message only. The app shows directions when available."
)
SPEC = (HelpNearbyArgs, DESCRIPTION)


def declaration() -> types.FunctionDeclaration:
    return types.FunctionDeclaration(
        name=HELP_NEARBY_TOOL, description=DESCRIPTION, parameters_json_schema=HelpNearbyArgs.model_json_schema()
    )


async def find_help_nearby(
    repo: Repository,
    principal: Principal,
    locale: Locale,
    args: HelpNearbyArgs,
    emit: Callable[[dict], Awaitable[None]],
    *,
    places: PlacesService | None = None,
) -> dict[str, str]:
    result = await (places or get_places_service()).lookup(
        repo, principal, locale, district=args.district, kind=args.kind
    )
    await emit({"type": HELP_NEARBY_TOOL, **result.model_dump(mode="json")})
    # The client receives public destination details. Live gets only the words it needs to say.
    return {"status": result.status, "message": result.message}
