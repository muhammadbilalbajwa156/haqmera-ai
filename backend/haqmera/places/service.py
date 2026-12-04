"""Rank only government-sourced destinations. Keep the worker's origin request-local."""

from asyncio import Lock, Semaphore, timeout
from collections import OrderedDict
from functools import lru_cache
from time import monotonic
from typing import Literal
from urllib.parse import urlencode
from weakref import WeakKeyDictionary, WeakValueDictionary

from haqmera.core.interfaces import Principal, Repository
from haqmera.core.localization import Locale
from haqmera.places.copy import say
from haqmera.places.maps import ApproximateLocation, MapsClient, MapsUnavailable, RouteEstimate
from haqmera.places.registry import Citation, Directory, Office, OfficeKind, load_directory, words
from haqmera.places.settings import ROUTE_ELEMENT_USD, TEXT_SEARCH_USD, PlacesSettings
from haqmera.runtime.errors import Forbidden
from haqmera.runtime.rate_limit import FirestoreWindowLimiter, TokenBucketLimiter
from haqmera.schemas.common import Language, Script, StrictModel
from haqmera.schemas.domain import WorkerProfile
from haqmera.security.consent import Consent, allows
from haqmera.setup.flags import runtime_override
from haqmera.storage.firestore import FirestoreRepository

_EMERGENCY = {
    "police": ("15", "https://www.punjabpolice.gov.pk/contact_details"),
    "rescue": ("1122", "https://www.rescue.gov.pk/"),
}
_EMERGENCY_VERIFIED = "2026-12-01"
_MAX_RESULTS = 5
_MAX_CACHED_IDS = 128


class EmergencyNumber(Citation):
    label: str
    number: str
    jurisdiction: Literal["Punjab, Pakistan"] = "Punjab, Pakistan"


class OfficeResult(Citation):
    id: str
    kind: OfficeKind
    name: str
    address: str
    district: str
    phone: str | None
    phone_source_url: str | None
    directions_url: str
    directions_label: str
    distance_meters: int | None = None
    distance_label: str | None = None
    travel_time_seconds: float | None = None


class HelpNearbyResult(StrictModel):
    status: Literal["found", "no_verified_offices", "needs_district", "routes_unavailable"]
    basis: Literal["district", "driving_distance"] | None = None
    language: Language
    script: Script
    message: str
    offices: list[OfficeResult]
    emergency: list[EmergencyNumber]
    maps_attribution: Literal["Google Maps"] | None = None


class PlacesService:
    def __init__(self, settings: PlacesSettings, directory: Directory, maps: MapsClient) -> None:
        self.settings = settings
        self.directory = directory
        self.maps = maps
        self._limiter = TokenBucketLimiter(settings.rate_per_minute)
        self._shared_limiters: WeakKeyDictionary = WeakKeyDictionary()
        self._place_ids: OrderedDict[str, tuple[str, float]] = OrderedDict()
        self._place_locks: WeakValueDictionary[str, Lock] = WeakValueDictionary()
        self._provider_slots = Semaphore(8)

    async def _limit(self, repo: Repository, principal: Principal) -> None:
        uid = principal.user_id
        self._limiter.check(uid)
        backend = getattr(repo, "diary_backend", repo)
        if isinstance(backend, FirestoreRepository):
            limiter = self._shared_limiters.get(backend)
            if limiter is None:
                limiter = FirestoreWindowLimiter(backend.client, self.settings.rate_per_minute)
                self._shared_limiters[backend] = limiter
            await limiter.check(f"places:{uid}", fail_closed=True)

    async def _place_id(self, office: Office) -> str | None:
        lock = self._place_locks.get(office.id)
        if lock is None:
            self._place_locks[office.id] = lock = Lock()
        try:
            async with timeout(self.settings.timeout_seconds), lock:
                cached = self._place_ids.pop(office.id, None)
                if cached and cached[1] > monotonic():
                    self._place_ids[office.id] = cached
                    return cached[0]
                async with self._provider_slots:
                    place_id = await self.maps.find_place_id(office)
                if place_id:
                    self._place_ids[office.id] = (place_id, monotonic() + self.settings.place_id_ttl_seconds)
                    if len(self._place_ids) > _MAX_CACHED_IDS:
                        self._place_ids.popitem(last=False)
                return place_id
        except (MapsUnavailable, TimeoutError):
            return None

    async def _routes(
        self, origin: ApproximateLocation, offices: tuple[Office, ...]
    ) -> dict[str, RouteEstimate] | None:
        cap = min(self.settings.max_route_destinations, int(self.settings.request_cost_limit_usd / ROUTE_ELEMENT_USD))
        if not self.settings.routes_enabled or len(offices) > cap:
            # Avoid ranking a silently truncated candidate set.
            return None
        if not offices:
            return {}
        try:
            async with timeout(self.settings.timeout_seconds), self._provider_slots:
                estimates = await self.maps.route_matrix(origin, offices)
                return estimates or None
        except (MapsUnavailable, TimeoutError):
            return None

    async def lookup(
        self,
        repo: Repository,
        principal: Principal,
        locale: Locale,
        *,
        district: str | None = None,
        location: ApproximateLocation | None = None,
        kind: OfficeKind | None = None,
        enrich_directions: bool = False,
    ) -> HelpNearbyResult:
        await self._limit(repo, principal)
        if check_active := getattr(repo, "check_active", None):
            await check_active(principal.user_id)
        if location is not None:
            candidates = self.directory.verified(district, kind)
            routes = await self._routes(location, candidates)
            if routes is not None:
                near = sorted(
                    (
                        office
                        for office in candidates
                        if office.id in routes
                        and routes[office.id].distance_meters <= self.settings.max_nearby_km * 1000
                    ),
                    key=lambda office: (routes[office.id].distance_meters, office.id),
                )
                rows = [_office_result(office, locale, route=routes[office.id]) for office in near[:_MAX_RESULTS]]
                return _response(locale, rows, basis="driving_distance", empty="no_verified_offices")

        if not district:
            district = _saved_district(await repo.get_profile(principal.user_id), principal)
        offices = list(self.directory.verified(district, kind)) if district else []
        offices.sort(key=lambda office: (office.kind != "labour", office.id))
        place_id = None
        if (
            offices
            and location is None
            and enrich_directions
            and self.settings.text_search_enabled
            and TEXT_SEARCH_USD <= self.settings.request_cost_limit_usd
        ):
            place_id = await self._place_id(offices[0])
        rows = [
            _office_result(office, locale, place_id=place_id if index == 0 else None)
            for index, office in enumerate(offices[:_MAX_RESULTS])
        ]
        empty = "no_verified_offices" if district else "routes_unavailable" if location else "needs_district"
        return _response(locale, rows, basis="district" if district else None, empty=empty, place_pin=bool(place_id))


def _saved_district(profile: WorkerProfile | None, principal: Principal) -> str | None:
    if profile is not None and profile.user_id != principal.user_id:
        raise Forbidden()
    if not allows(profile, Consent.EMPLOYMENT_DETAILS):
        return None
    assert profile is not None
    region = words(profile.employment.province or "")
    if region not in {"", "punjab", "پنجاب", "punjab pakistan", "pk pb"}:
        return None
    district = profile.employment.city
    return district if district and district.strip() else None


def _office_result(
    office: Office, locale: Locale, *, place_id: str | None = None, route: RouteEstimate | None = None
) -> OfficeResult:
    params = {"api": "1", "destination": office.destination}
    if place_id:
        params["destination_place_id"] = place_id
    address = office.address_ur if locale.key in {"ur", "pa"} else office.address
    assert address
    return OfficeResult(
        id=office.id,
        kind=office.kind,
        name=office.display_name(locale),
        address=address,
        district=office.district_ur if locale.key in {"ur", "pa"} else office.district,
        phone=office.phone,
        phone_source_url=str(office.phone_source_url) if office.phone_source_url else None,
        source_url=office.source_url,
        retrieved_on=office.retrieved_on,
        verification_status=office.verification_status,
        directions_url="https://www.google.com/maps/dir/?" + urlencode(params),
        directions_label=say(locale, "directions"),
        distance_meters=route.distance_meters if route else None,
        distance_label=say(locale, "distance", distance=f"{route.distance_meters / 1000:.1f}") if route else None,
        travel_time_seconds=route.duration_seconds if route else None,
    )


def _response(
    locale: Locale,
    rows: list[OfficeResult],
    *,
    basis: Literal["district", "driving_distance"] | None,
    empty: Literal["no_verified_offices", "needs_district", "routes_unavailable"],
    place_pin: bool = False,
) -> HelpNearbyResult:
    if rows:
        message = say(locale, "found", name=rows[0].name)
        emergency = []
    else:
        message = say(locale, empty if empty != "no_verified_offices" else "no_match")
        message += " " + say(locale, "emergency", **{key: value[0] for key, value in _EMERGENCY.items()})
        emergency = [
            EmergencyNumber(label=say(locale, key), number=number, source_url=url, retrieved_on=_EMERGENCY_VERIFIED)
            for key, (number, url) in _EMERGENCY.items()
        ]
    return HelpNearbyResult(
        status="found" if rows else empty,
        basis=basis,
        language=locale.language,
        script=locale.script,
        message=message,
        offices=rows,
        emergency=emergency,
        maps_attribution="Google Maps" if place_pin or any(row.distance_meters is not None for row in rows) else None,
    )


def get_places_service() -> PlacesService:
    return _places_service(runtime_override("maps_routes"))


@lru_cache(maxsize=3)
def _places_service(routes: bool | None) -> PlacesService:
    settings = PlacesSettings() if routes is None else PlacesSettings(routes_enabled=routes)
    return PlacesService(settings, load_directory(), MapsClient(settings))
