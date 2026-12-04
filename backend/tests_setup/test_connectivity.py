"""Provider checks exercise real request construction with fake transports."""

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

import httpx

from haqmera.api.services import Services
from haqmera.api.settings import RuntimeSettings
from haqmera.setup import checks
from haqmera.setup.checks import Connectivity
from haqmera.setup.flags import effective_flags


def settings(**overrides):
    return RuntimeSettings(
        **(
            {
                "environment": "test",
                "storage_backend": "local-dev",
                "auth_mode": "dev",
                "ai_provider": "disabled",
                "google_cloud_project": None,
                "firebase_project_id": None,
                "evidence_bucket": None,
            }
            | overrides
        )
    )


async def test_real_provider_probes_use_short_safe_requests(monkeypatch):
    for name, value in {
        "PLACES_PROJECT": "demo-probes",
        "PLACES_TEXT_SEARCH_ENABLED": "true",
        "LEGAL_LIBRARY_PROJECT": "demo-library",
        "LEGAL_LIBRARY_PROJECT_NUMBER": "123456",
        "LEGAL_LIBRARY_BUCKET": "demo-library-sources",
        "LEGAL_LIBRARY_STORE": "approved-store",
        "LEGAL_LIBRARY_ENGINE": "approved-search",
        "PUSH_PROJECT": "demo-notifications",
    }.items():
        monkeypatch.setenv(name, value)
    svc = Services(
        settings(
            ai_provider="vertex",
            auth_mode="firebase",
            firebase_project_id="demo-auth",
            google_cloud_project="demo-probes",
            evidence_bucket="demo-evidence",
        ),
        None,
        None,
    )
    svc.llm = MagicMock(generate_structured=AsyncMock())
    firebase = MagicMock()
    fake_app = object()
    monkeypatch.setattr(svc.firebase, "_app", lambda: fake_app)
    monkeypatch.setattr(checks.auth, "list_users", firebase)

    bucket_client = MagicMock()
    monkeypatch.setattr(checks.storage, "Client", bucket_client)
    bucket = bucket_client.return_value.__enter__.return_value.bucket.return_value
    bucket.blob.return_value.generation = 17

    requests: dict[str, httpx.Request] = {}
    client_type = httpx.AsyncClient

    def handler(request: httpx.Request) -> httpx.Response:
        requests[request.url.host] = request
        return httpx.Response(200, json={})

    def client_factory(**kwargs):
        return client_type(**kwargs, transport=httpx.MockTransport(handler))

    scopes: dict[str, str] = {}

    def fake_adc(scope, _method, url):
        scopes[httpx.URL(url).host] = scope
        return {"Authorization": "Bearer fixture-adc"}

    monkeypatch.setattr(checks.httpx, "AsyncClient", client_factory)
    monkeypatch.setattr(checks, "_credentials", fake_adc)
    rows = {
        row.id: row
        for row in await Connectivity(svc).run(
            effective_flags({"maps_routes": True, "push": True, "legal_library": True}, production=False)
        )
    }
    assert {id: row.status for id, row in rows.items()} == {
        "gcp_project": "ok",
        "firestore": "disabled",
        "firebase_auth": "ok",
        "gemini": "ok",
        "speech_to_text": "ok",
        "text_to_speech": "ok",
        "cloud_storage": "ok",
        "maps": "ok",
        "legal_library": "ok",
        "fcm": "ok",
    }
    assert {id for id, row in rows.items() if row.required} == {
        "gcp_project",
        "firebase_auth",
        "gemini",
        "cloud_storage",
    }
    firebase.assert_called_once_with(max_results=1, app=fake_app)
    svc.llm.generate_structured.assert_awaited_once()
    assert svc.llm.generate_structured.call_args.kwargs["max_output_tokens"] == 64
    bucket.reload.assert_called_once()
    assert bucket.blob.call_args.args[0].startswith("haqmera-setup-probes/")
    blob = bucket.blob.return_value
    blob.upload_from_string.assert_called_once()
    assert blob.upload_from_string.call_args.kwargs["if_generation_match"] == 0
    assert blob.delete.call_args.kwargs["if_generation_match"] == 17
    assert requests[f"{checks.REGION}-speech.googleapis.com"].url.params["pageSize"] == "1"
    assert requests["texttospeech.googleapis.com"].url.path == "/v1/voices"
    assert requests["places.googleapis.com"].headers["x-goog-fieldmask"] == "places.id"
    matrix = json.loads(requests["routes.googleapis.com"].content)
    assert len(matrix["origins"]) == len(matrix["destinations"]) == 1
    assert requests["discoveryengine.googleapis.com"].url.path.endswith("/engines/approved-search")
    fcm = json.loads(requests["fcm.googleapis.com"].content)
    assert fcm["validate_only"] is True
    assert fcm["message"]["topic"] == "haqmera-setup-probe"
    assert scopes["fcm.googleapis.com"] == "https://www.googleapis.com/auth/firebase.messaging"
    assert "fixture-adc" not in str(rows)


async def test_enabling_legal_search_without_resources_skips_the_probe(monkeypatch):
    for field in ("ENABLED", "PROJECT", "PROJECT_NUMBER", "BUCKET", "STORE", "ENGINE"):
        monkeypatch.delenv(f"LEGAL_LIBRARY_{field}", raising=False)
    connectivity = Connectivity(Services(settings(), None, None))
    probe = AsyncMock()
    monkeypatch.setattr(connectivity, "_library", probe)

    [result] = await connectivity.run(effective_flags({"legal_library": True}, production=False), only="legal_library")

    assert result.status == "error"
    probe.assert_not_awaited()


async def test_a_stalled_probe_has_a_bounded_sanitized_result(monkeypatch):
    monkeypatch.setattr(checks, "_TIMEOUT", 0.01)

    async def hang():
        await asyncio.Event().wait()

    probe = Connectivity(Services(settings(), None, None))
    row = await probe._check(checks.Check("gemini", "https://console.cloud.google.com/", probe=hang))
    assert row.status == "error"
    assert "timed out" in row.message


async def test_optional_invalid_configuration_is_reported_per_service(monkeypatch):
    monkeypatch.setenv("PLACES_PROJECT", "fixture invalid configuration")
    monkeypatch.setenv("PUSH_PROJECT", "invalid project")
    probe = Connectivity(Services(settings(), None, None))
    flags = effective_flags({"push": True, "maps_routes": True}, production=False)
    rows = {row.id: row for row in await probe.run(flags)}
    assert rows["fcm"].status == rows["maps"].status == "error"
    assert rows["legal_library"].status == rows["gemini"].status == "disabled"
    assert "fixture invalid configuration" not in str(rows)
