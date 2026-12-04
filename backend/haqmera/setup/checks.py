"""Bounded, non-user-data connectivity probes. Provider responses never leave this module."""

import asyncio
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial
from typing import Annotated, Literal
from urllib.parse import quote, urlencode
from uuid import uuid4

import google.auth
import httpx
from anyio import CapacityLimiter
from anyio.to_thread import run_sync
from firebase_admin import auth
from google.api_core.exceptions import NotFound
from google.auth.transport.requests import Request as AuthRequest
from google.cloud import storage
from pydantic import BaseModel, StringConstraints, ValidationError

from haqmera.api.services import Services
from haqmera.config import AIProvider, Environment
from haqmera.legal.library.config import DE_HOST, LegalLibrarySettings
from haqmera.legal.library.sources import verified_files
from haqmera.models.genai_client import GenAIClient
from haqmera.notifications.push.settings import PushSettings
from haqmera.places.settings import PlacesSettings
from haqmera.schemas.registry import ModelTier
from haqmera.setup.flags import Feature
from haqmera.storage.firestore import FirestoreRepository
from haqmera.voice.stt import REGION

CheckID = Literal[
    "gcp_project",
    "firestore",
    "firebase_auth",
    "gemini",
    "speech_to_text",
    "text_to_speech",
    "cloud_storage",
    "maps",
    "legal_library",
    "fcm",
]
_TIMEOUT = 8.0
_HTTP_TIMEOUT = 2.0
_CLOUD_SCOPE = "https://www.googleapis.com/auth/cloud-platform"
_FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
_CONSOLE = "https://console.cloud.google.com"


class CheckResult(BaseModel):
    id: CheckID
    required: bool
    status: Literal["ok", "missing", "error", "disabled"]
    message: str
    fix_url: str


class ProbeAnswer(BaseModel):
    reply: Annotated[str, StringConstraints(min_length=1, max_length=30)]


@dataclass(frozen=True)
class Check:
    id: CheckID
    fix_url: str
    required: bool = False
    disabled: bool = False
    probe: Callable[[], Awaitable[None]] | None = None
    missing: str | None = None
    error: str | None = None
    success: str = "Connection verified."


def _link(path: str, project: str | None = None) -> str:
    return f"{_CONSOLE}/{path}" + ("?" + urlencode({"project": project}) if project else "")


def _api(api: str, project: str | None) -> str:
    return _link(f"apis/library/{api}", project)


def _credentials(scope: str, method: str, url: str) -> dict[str, str]:
    credential, _ = google.auth.default(scopes=[scope])
    transport = AuthRequest()

    def request(*args, **kwargs):
        kwargs["timeout"] = _HTTP_TIMEOUT
        return transport(*args, **kwargs)

    headers: dict[str, str] = {}
    credential.before_request(request, method, url, headers)
    return headers


class Connectivity:
    def __init__(self, services: Services) -> None:
        self.services = services
        self._threads = CapacityLimiter(8)
        self._batches = asyncio.Semaphore(2)

    async def run(
        self, flags: dict[Feature, bool], *, only: CheckID | None = None, required_only: bool = False
    ) -> list[CheckResult]:
        checks = self._plan(flags)
        async with self._batches:
            return await asyncio.gather(
                *(
                    self._check(check)
                    for check in checks
                    if (only is None or check.id == only) and (not required_only or check.required)
                )
            )

    async def _check(self, check: Check) -> CheckResult:
        status, message = "ok", check.success
        if check.disabled:
            status, message = "disabled", "This service is disabled in the current configuration."
        elif check.missing:
            status, message = "missing", check.missing
        elif check.error:
            status, message = "error", check.error
        elif check.probe:
            try:
                async with asyncio.timeout(_TIMEOUT):
                    await check.probe()
            except TimeoutError:
                status, message = "error", "Connection timed out. Check credentials, permissions, and network access."
            except Exception:
                status, message = "error", "Connection failed. Check the API, credentials, permissions, and billing."
        return CheckResult(id=check.id, required=check.required, status=status, message=message, fix_url=check.fix_url)

    def _plan(self, flags: dict[Feature, bool]) -> list[Check]:
        settings = self.services.settings
        project = settings.google_cloud_project
        cloud = settings.environment == Environment.PRODUCTION
        firestore = isinstance(self.services.repo, FirestoreRepository)
        firebase = settings.auth_mode == "firebase"
        firebase_project = settings.firebase_project_id or project
        gemini = settings.ai_provider != AIProvider.DISABLED
        vertex = settings.ai_provider == AIProvider.VERTEX
        bucket = settings.evidence_bucket
        return [
            Check(
                "gcp_project",
                _link("projectselector2/home/dashboard", project),
                required=cloud or vertex or bool(bucket) or ((firestore or firebase) and not firebase_project),
                missing=None if project else "Set GOOGLE_CLOUD_PROJECT in the server environment.",
                success="The server has a Google Cloud project configured.",
            ),
            Check(
                "firestore",
                _api("firestore.googleapis.com", project or firebase_project),
                required=firestore,
                disabled=not firestore,
                probe=self._firestore,
                success="Wrote, read, and removed a Firestore probe.",
            ),
            Check(
                "firebase_auth",
                f"https://console.firebase.google.com/project/{quote(firebase_project, safe='')}/authentication/users"
                if firebase_project
                else "https://console.firebase.google.com/",
                required=firebase,
                disabled=not firebase,
                probe=self._firebase,
                missing=None if firebase_project else "Set FIREBASE_PROJECT_ID or GOOGLE_CLOUD_PROJECT.",
                success="Firebase Admin can list users.",
            ),
            Check(
                "gemini",
                _api("aiplatform.googleapis.com" if vertex else "generativelanguage.googleapis.com", project),
                required=gemini,
                disabled=not gemini,
                probe=self._gemini,
                success="The configured Gemini model answered a minimal request.",
            ),
            Check(
                "speech_to_text",
                _api("speech.googleapis.com", project),
                disabled=not project,
                probe=partial(
                    self._http,
                    "GET",
                    f"https://{REGION}-speech.googleapis.com/v2/projects/{quote(project or '', safe='')}"
                    f"/locations/{REGION}/recognizers?pageSize=1",
                    project=project,
                ),
                success="Speech-to-Text recognizer metadata is reachable.",
            ),
            Check(
                "text_to_speech",
                _api("texttospeech.googleapis.com", project),
                disabled=not project,
                probe=partial(
                    self._http,
                    "GET",
                    "https://texttospeech.googleapis.com/v1/voices?languageCode=ur-IN",
                    project=project,
                ),
                success="Text-to-Speech voice metadata is reachable.",
            ),
            Check(
                "cloud_storage",
                _link(f"storage/browser/{quote(bucket, safe='')}" if bucket else "storage/browser", project),
                required=cloud or bool(bucket),
                missing=None if bucket else "Set EVIDENCE_BUCKET for cloud evidence.",
                probe=partial(self._bucket, bucket),
                success="The evidence bucket accepted a probe and its deletion.",
            ),
            self._maps_check(flags["maps_routes"]),
            self._library_check(flags["legal_library"]),
            self._push_check(flags["push"], firebase_project),
        ]

    def _maps_check(self, routes: bool) -> Check:
        api = "routes.googleapis.com" if routes else "places.googleapis.com"
        try:
            places = PlacesSettings()
        except ValidationError:
            return Check("maps", _api(api, None), error="Review the PLACES settings in the server environment.")
        return Check(
            "maps",
            _api(api, places.project),
            disabled=not (routes or places.text_search_enabled),
            missing=None if places.project else "Set PLACES_PROJECT for Google Maps.",
            probe=partial(self._maps, places, routes),
            success="The enabled Google Maps APIs responded to a minimal request.",
        )

    def _library_check(self, enabled: bool) -> Check:
        api = "discoveryengine.googleapis.com"
        if not enabled:
            return Check("legal_library", _api(api, None), disabled=True)
        try:
            library = LegalLibrarySettings(enabled=enabled)
        except ValidationError:
            return Check("legal_library", _api(api, None), error="Review the LEGAL_LIBRARY settings on the server.")
        return Check(
            "legal_library",
            _api(api, library.project),
            probe=partial(self._library, library),
            success="The search engine is reachable and bundled source checksums match.",
        )

    def _push_check(self, enabled: bool, firebase_project: str | None) -> Check:
        api = "fcm.googleapis.com"
        if not enabled:
            return Check("fcm", _api(api, firebase_project), disabled=True)
        try:
            project = PushSettings(enabled=False).project
        except ValidationError:
            return Check("fcm", _api(api, firebase_project), error="Review the PUSH settings on the server.")
        return Check(
            "fcm",
            _api(api, project or firebase_project),
            missing=None if project else "Set PUSH_PROJECT to the Firebase project for delivery.",
            probe=partial(self._fcm, project),
            success="Firebase accepted a validate-only test message.",
        )

    async def _blocking(self, function, *args):
        return await run_sync(partial(function, *args), limiter=self._threads, abandon_on_cancel=True)

    async def _firestore(self) -> None:
        repo = self.services.repo
        assert isinstance(repo, FirestoreRepository)
        probe_id = uuid4().hex
        ref = repo.client.collection("haqmera_installation").document(f"probe_{probe_id}")
        try:
            await ref.create({"probe": probe_id}, retry=None, timeout=_HTTP_TIMEOUT)
            snapshot = await ref.get(retry=None, timeout=_HTTP_TIMEOUT)
            if snapshot.to_dict() != {"probe": probe_id}:
                raise ValueError("Probe mismatch")
        finally:
            await ref.delete(retry=None, timeout=_HTTP_TIMEOUT)

    async def _firebase(self) -> None:
        if os.getenv("FIREBASE_AUTH_EMULATOR_HOST"):
            raise ValueError("Worker authentication disallows the Firebase Auth emulator")

        def list_one() -> None:
            auth.list_users(max_results=1, app=self.services.firebase._app())

        await self._blocking(list_one)

    async def _gemini(self) -> None:
        client = self.services.model_client
        assert client is not None
        options = {"max_retries": 0} if isinstance(client, GenAIClient) else {}
        await client.generate_structured(
            tier=ModelTier.LIGHTWEIGHT,
            system_instruction="Reply with the word ready in the reply field.",
            untrusted_input="Connection check.",
            response_model=ProbeAnswer,
            max_output_tokens=64,
            **options,
        )

    async def _bucket(self, bucket: str | None) -> None:
        def verify() -> None:
            with storage.Client(project=self.services.settings.google_cloud_project) as client:
                evidence = client.bucket(bucket)
                evidence.reload(timeout=_HTTP_TIMEOUT, retry=None)
                blob = evidence.blob(f"haqmera-setup-probes/{uuid4().hex}")
                try:
                    blob.upload_from_string(
                        b"ok", content_type="text/plain", if_generation_match=0, timeout=_HTTP_TIMEOUT, retry=None
                    )
                finally:
                    try:
                        blob.delete(if_generation_match=blob.generation, timeout=_HTTP_TIMEOUT, retry=None)
                    except NotFound:
                        if blob.generation is not None:
                            raise

        await self._blocking(verify)

    async def _http(
        self,
        method: str,
        url: str,
        *,
        project: str | None = None,
        scope: str = _CLOUD_SCOPE,
        body: dict | None = None,
        mask: str | None = None,
    ) -> None:
        headers = await self._blocking(_credentials, scope, method, url)
        if project:
            headers["x-goog-user-project"] = project
        if mask:
            headers["x-goog-fieldmask"] = mask
        async with (
            httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client,
            client.stream(method, url, headers=headers, json=body) as response,
        ):
            response.raise_for_status()

    async def _maps(self, places: PlacesSettings, routes: bool) -> None:
        if places.text_search_enabled:
            await self._http(
                "POST",
                "https://places.googleapis.com/v1/places:searchText",
                project=places.project,
                body={"textQuery": "Lahore Museum", "pageSize": 1},
                mask="places.id",
            )
        if routes:
            await self._http(
                "POST",
                "https://routes.googleapis.com/distanceMatrix/v2:computeRouteMatrix",
                project=places.project,
                body={
                    "origins": [{"waypoint": {"address": "Lahore Museum, Lahore, Pakistan"}}],
                    "destinations": [{"waypoint": {"address": "Lahore Zoo, Lahore, Pakistan"}}],
                    "travelMode": "DRIVE",
                    "routingPreference": "TRAFFIC_UNAWARE",
                },
                mask="originIndex,destinationIndex,condition",
            )

    async def _library(self, settings: LegalLibrarySettings) -> None:
        await self._blocking(verified_files)
        await self._http("GET", f"{DE_HOST}/v1/{settings.engine_path}")

    async def _fcm(self, project: str) -> None:
        await self._http(
            "POST",
            f"https://fcm.googleapis.com/v1/projects/{project}/messages:send",
            scope=_FCM_SCOPE,
            body={"validate_only": True, "message": {"topic": "haqmera-setup-probe", "data": {"check": "ok"}}},
        )
