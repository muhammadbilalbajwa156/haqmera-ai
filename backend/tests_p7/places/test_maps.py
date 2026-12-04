import asyncio
import json

import httpx
import pytest

from haqmera.places.maps import ApproximateLocation, MapsClient, MapsUnavailable
from haqmera.places.registry import load_directory
from haqmera.places.settings import PlacesSettings


@pytest.fixture
def office():
    return load_directory().verified("Lahore", "labour")[0]


@pytest.fixture
def client(monkeypatch):
    def make(handler, **options):
        settings = PlacesSettings(project="test-project", **options)
        client = MapsClient(settings, transport=httpx.MockTransport(handler))
        monkeypatch.setattr(
            client, "_auth_headers", lambda _: {"authorization": "Bearer test", "x-goog-user-project": "adc"}
        )
        return client

    return make


def place(
    *, name="Labour and HR Department Secretariat", address="Prof. Ashfaq Ali Khan Road, Lahore", place_id="test-pin"
):
    return {"id": place_id, "displayName": {"text": name}, "formattedAddress": address}


async def test_text_search_uses_pro_mask_and_sends_only_registry_destination(client, office):
    def send(request):
        assert request.url.host == "places.googleapis.com"
        assert request.url.path == "/v1/places:searchText"
        assert request.headers["authorization"] == "Bearer test"
        assert request.headers.get_list("x-goog-user-project") == ["test-project"]
        assert request.headers["x-goog-fieldmask"] == "places.id,places.displayName,places.formattedAddress"
        assert json.loads(request.content) == {
            "textQuery": office.destination,
            "regionCode": "PK",
            "languageCode": "en",
            "pageSize": 3,
        }
        return httpx.Response(200, json={"places": [place()]})

    assert await client(send).find_place_id(office) == "test-pin"


@pytest.mark.parametrize(
    "places",
    [
        [place(name="Unrelated listing")],
        [place(address="Prof. Ashfaq Ahmad Khan Road, Lahore")],
        [place(address="Lahore")],
        [place(address="Prof. Ashfaq Ali Khan Road, Karachi")],
        [place(place_id="bad/id?")],
        [place(), place(place_id="different-pin")],
        [],
        [None, {"id": "not-enough-data"}],
    ],
)
async def test_place_match_rejects_incomplete_or_conflicting_candidates(places, client, office):
    maps = client(lambda _: httpx.Response(200, json={"places": places}))
    assert await maps.find_place_id(office) is None


async def test_matrix_sends_rounded_origin_and_no_extra_fields(client, office):
    def send(request):
        assert request.url.host == "routes.googleapis.com"
        assert request.url.path == "/distanceMatrix/v2:computeRouteMatrix"
        assert (
            request.headers["x-goog-fieldmask"]
            == "originIndex,destinationIndex,status,condition,distanceMeters,duration"
        )
        assert json.loads(request.content) == {
            "origins": [{"waypoint": {"location": {"latLng": {"latitude": 31.57, "longitude": 74.31}}}}],
            "destinations": [{"waypoint": {"address": office.destination}}],
            "travelMode": "DRIVE",
            "routingPreference": "TRAFFIC_UNAWARE",
            "regionCode": "PK",
        }
        return httpx.Response(200, json=[route()])

    data = await client(send).route_matrix(ApproximateLocation(31.566766, 74.314343), (office,))
    assert data[office.id].distance_meters == 1235
    assert data[office.id].duration_seconds == 92.3


def route(**overrides):
    return {
        "originIndex": 0,
        "destinationIndex": 0,
        "status": {},
        "condition": "ROUTE_EXISTS",
        "distanceMeters": 1235,
        "duration": "92.3s",
        **overrides,
    }


@pytest.mark.parametrize(
    "elements",
    [
        [route(originIndex=1)],
        [route(destinationIndex=-1)],
        [route(destinationIndex=9)],
        [route(destinationIndex=True)],
        [route(status={"code": 8})],
        [route(condition="ROUTE_NOT_FOUND")],
        [route(distanceMeters=-10)],
        [route(distanceMeters=True)],
        [route(duration="NaNs")],
        [route(duration="90m")],
        [route(duration=None)],
        [route(), route(distanceMeters=10000)],
        [],
    ],
)
async def test_invalid_matrix_elements_have_no_route_claim(elements, client, office):
    maps = client(lambda _: httpx.Response(200, json=elements))
    assert await maps.route_matrix(ApproximateLocation(31.56, 74.31), (office,)) == {}


@pytest.mark.parametrize("status", [401, 403, 429, 500, 503])
async def test_failed_google_calls_are_sanitized_and_never_retried(status, client, office):
    calls = []

    def send(request):
        calls.append(request.url)
        return httpx.Response(status, text="private provider response")

    with pytest.raises(MapsUnavailable) as exc:
        await client(send).find_place_id(office)
    assert not str(exc.value)
    assert len(calls) == 1


async def test_total_maps_deadline_cancels_slow_request(client, office):
    async def send(_):
        await asyncio.sleep(5)
        pytest.fail("Long network call should have been cancelled")

    with pytest.raises(MapsUnavailable):
        await client(send, timeout_seconds=0.1).find_place_id(office)


@pytest.mark.parametrize("lat,lng", [(float("nan"), 74), (31, float("inf")), (91, 74), (31, -181)])
def test_approximate_origin_rejects_invalid_values(lat, lng):
    with pytest.raises(ValueError, match="Invalid location"):
        ApproximateLocation(lat, lng)
