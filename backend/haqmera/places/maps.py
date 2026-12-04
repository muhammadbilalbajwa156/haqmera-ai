"""Minimal Maps Platform REST adapter with ADC. Provider payloads stay out of logs."""

import asyncio
import re
from dataclasses import dataclass
from math import isfinite
from threading import Lock
from typing import Any

import google.auth
import httpx
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as AuthRequest

from haqmera.places.registry import Office, words
from haqmera.places.settings import PlacesSettings

_PLACES_URL = "https://places.googleapis.com/v1/places:searchText"
_ROUTES_URL = "https://routes.googleapis.com/distanceMatrix/v2:computeRouteMatrix"
_TEXT_MASK = "places.id,places.displayName,places.formattedAddress"
_MATRIX_MASK = "originIndex,destinationIndex,status,condition,distanceMeters,duration"


class MapsUnavailable(Exception):
    """Provider failures contain no headers, response body, or request data."""


@dataclass(frozen=True, slots=True, repr=False)
class ApproximateLocation:
    lat: float
    lng: float

    def __post_init__(self) -> None:
        if not (isfinite(self.lat) and isfinite(self.lng) and -90 <= self.lat <= 90 and -180 <= self.lng <= 180):
            raise ValueError("Invalid location")
        object.__setattr__(self, "lat", round(self.lat, 2))
        object.__setattr__(self, "lng", round(self.lng, 2))


@dataclass(frozen=True, slots=True)
class RouteEstimate:
    distance_meters: int
    duration_seconds: float


class MapsClient:
    def __init__(self, settings: PlacesSettings, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.settings = settings
        self.transport = transport
        self._credentials = None
        self._auth_lock = Lock()

    def _auth_headers(self, url: str) -> dict[str, str]:
        def request(*args, **kwargs):
            kwargs["timeout"] = self.settings.timeout_seconds
            return AuthRequest()(*args, **kwargs)

        with self._auth_lock:
            if self._credentials is None:
                self._credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
            headers: dict[str, str] = {}
            self._credentials.before_request(request, "POST", url, headers)
            return headers

    async def _post(self, url: str, mask: str, payload: dict) -> Any:
        project = self.settings.project
        if not project:
            raise MapsUnavailable()
        try:
            async with asyncio.timeout(self.settings.timeout_seconds):
                # A cancelled await does not stop a blocking credential refresh. Serialize refresh inside the worker.
                headers = await asyncio.to_thread(self._auth_headers, url)
                async with httpx.AsyncClient(transport=self.transport, timeout=self.settings.timeout_seconds) as client:
                    response = await client.post(
                        url, headers={**headers, "x-goog-user-project": project, "x-goog-fieldmask": mask}, json=payload
                    )
                    response.raise_for_status()
                    return response.json()
        except (GoogleAuthError, httpx.HTTPError, TimeoutError, ValueError, OSError):
            raise MapsUnavailable() from None

    async def find_place_id(self, office: Office) -> str | None:
        """Require independent name and address agreement before using an optional Google pin."""
        data = await self._post(
            _PLACES_URL,
            _TEXT_MASK,
            {"textQuery": office.destination, "languageCode": "en", "regionCode": "PK", "pageSize": 3},
        )
        places = data.get("places", []) if isinstance(data, dict) else None
        if not isinstance(places, list):
            raise MapsUnavailable()
        expected_name = words(office.name_en)
        district = words(office.district)
        address = words(office.address or "").removesuffix(f" {district}")
        if len(address.split()) < 3:
            return None
        matches = set()
        for place in places:
            if not isinstance(place, dict):
                continue
            label = place.get("displayName")
            formatted_address = place.get("formattedAddress")
            place_id = place.get("id")
            if (
                isinstance(label, dict)
                and isinstance(label.get("text"), str)
                and words(label["text"]) == expected_name
                and isinstance(formatted_address, str)
                and f" {address} " in f" {words(formatted_address)} "
                and f" {district} " in f" {words(formatted_address)} "
                and isinstance(place_id, str)
                and re.fullmatch(r"[A-Za-z0-9_-]{1,256}", place_id)
            ):
                matches.add(place_id)
        return next(iter(matches)) if len(matches) == 1 else None

    async def route_matrix(self, origin: ApproximateLocation, offices: tuple[Office, ...]) -> dict[str, RouteEstimate]:
        data = await self._post(
            _ROUTES_URL,
            _MATRIX_MASK,
            {
                "origins": [{"waypoint": {"location": {"latLng": {"latitude": origin.lat, "longitude": origin.lng}}}}],
                "destinations": [{"waypoint": {"address": office.destination}} for office in offices],
                "travelMode": "DRIVE",
                "routingPreference": "TRAFFIC_UNAWARE",
                "regionCode": "PK",
            },
        )
        if not isinstance(data, list):
            raise MapsUnavailable()
        estimates: dict[str, RouteEstimate] = {}
        seen: set[int] = set()
        for element in data:
            if not isinstance(element, dict):
                continue
            index = element.get("destinationIndex")
            if type(index) is not int or not 0 <= index < len(offices):
                continue
            office_id = offices[index].id
            if index in seen:
                estimates.pop(office_id, None)
                continue
            seen.add(index)
            distance, duration = element.get("distanceMeters"), element.get("duration")
            status = element.get("status")
            if (
                type(element.get("originIndex")) is int
                and element["originIndex"] == 0
                and isinstance(status, dict)
                and status.get("code", 0) == 0
                and element.get("condition") == "ROUTE_EXISTS"
                and type(distance) is int
                and 0 <= distance <= 10_000_000
                and isinstance(duration, str)
                and re.fullmatch(r"\d{1,8}(?:\.\d{1,9})?s", duration)
            ):
                estimates[office_id] = RouteEstimate(distance, float(duration[:-1]))
        return estimates
