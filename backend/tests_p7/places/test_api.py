from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from haqmera.api import places
from haqmera.config import Settings
from haqmera.main import create_app
from haqmera.places.maps import ApproximateLocation, RouteEstimate
from haqmera.security.dev_tokens import mint_token

_PATH = "/api/v1/places/help-nearby"
_SECRET = "places-dev-test-secret-for-local-use"  # noqa: S105 - fixture signing key
_LOCATION = "X-HaqMera-Location"
_CONSENT = "X-HaqMera-Location-Consent"


@pytest.fixture
def api(repo, worker, monkeypatch, make_places):
    app = create_app(
        Settings(environment="test", ai_provider="disabled", dev_auth_secret=_SECRET, otel_exporter="none"), repo=repo
    )
    app.include_router(places.router, prefix="/api/v1")
    monkeypatch.setattr(places, "get_places_service", lambda: service)
    service = make_places(routes_enabled=True)
    with TestClient(app, headers={"Authorization": "Bearer " + mint_token(worker.user_id, _SECRET)}) as client:
        yield client


def test_authenticated_district_lookup(api):
    response = api.get(_PATH, params={"district": "Lahore", "language": "en", "script": "native", "kind": "labour"})
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["offices"][0]["name"] == "Labour and HR Department Secretariat"
    assert data["offices"][0]["phone"] == "042-99211580"
    assert data["offices"][0]["source_url"].startswith("https://lahoredivision.punjab.gov.pk/")
    assert data["offices"][0]["travel_time_seconds"] is None
    assert response.headers["Cache-Control"] == "private, no-store"


def test_encoded_district_header_keeps_location_out_of_url(api):
    response = api.get(_PATH, headers={"X-HaqMera-District": quote("رحیم یار خان")})
    assert not response.request.url.query
    assert response.json()["data"]["offices"][0]["district"] == "رحیم یار خان"


def test_auth_required(api, maps):
    assert api.get(_PATH, headers={"Authorization": ""}).status_code == 401
    maps.route_matrix.assert_not_awaited()


@pytest.mark.parametrize("consent", [None, "no", "1", "YES"])
def test_location_requires_exact_per_request_consent(consent, api, maps):
    headers = {_LOCATION: "31.564351,74.314592"}
    if consent:
        headers[_CONSENT] = consent
    response = api.get(_PATH, headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CONSENT_REQUIRED"
    assert headers[_LOCATION] not in response.text
    maps.route_matrix.assert_not_awaited()


@pytest.mark.parametrize(
    "headers,params",
    [
        ({_LOCATION: "91,74", _CONSENT: "yes"}, {}),
        ({_LOCATION: "31,190", _CONSENT: "yes"}, {}),
        ({_LOCATION: "NaN,74", _CONSENT: "yes"}, {}),
        ({_LOCATION: "31.56", _CONSENT: "yes"}, {}),
        ({_LOCATION: "31,74,12", _CONSENT: "yes"}, {}),
        ({_CONSENT: "yes"}, {}),
        ({"X-HaqMera-District": "Lahore"}, {"district": "Multan"}),
        ({"X-HaqMera-District": "%FF%FE"}, {}),
        ({"X-HaqMera-District": "...."}, {}),
        ({}, {"lat": "31.564351", "lng": "74.314592"}),
        ({}, {"district": ["Lahore", "Multan"]}),
        ({}, {"district": "Lahore", "user_id": "test-other"}),
        ({}, {"kind": "unknown"}),
    ],
)
def test_rejects_invalid_or_ambiguous_inputs(headers, params, api, maps):
    assert api.get(_PATH, params=params, headers=headers).status_code == 422
    maps.route_matrix.assert_not_awaited()


def test_coarse_coordinates_are_single_request_and_not_echoed(api, maps, caplog):
    raw = "31.564351,74.314592"
    maps.route_matrix.return_value = {"pb-labour-lahore-secretariat": RouteEstimate(2200, 330)}
    first = api.get(_PATH, headers={_LOCATION: raw, _CONSENT: "yes"})
    assert first.status_code == 200
    assert first.json()["data"]["basis"] == "driving_distance"
    assert maps.route_matrix.await_args.args[0] == ApproximateLocation(31.56, 74.31)
    assert raw not in first.text and raw not in caplog.text
    assert "31.56" not in caplog.text and "74.31" not in caplog.text
    assert api.get(_PATH).json()["data"]["status"] == "needs_district"
    assert api.get(_PATH, headers={_LOCATION: raw}).status_code == 403
    assert maps.route_matrix.await_count == 1
