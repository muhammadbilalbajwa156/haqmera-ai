"""Provision the one approved bucket, data store and search engine using ADC."""

import subprocess
from shutil import which
from time import monotonic, sleep

import google.auth
import httpx
from google.auth.transport.requests import Request

from haqmera.legal.library.config import DE_HOST, LegalLibrarySettings
from haqmera.legal.library.sources import verified_files

STORAGE = "https://storage.googleapis.com/storage/v1"
DE = f"{DE_HOST}/v1"
PROCESSING = {
    "chunkingConfig": {"layoutBasedChunkingConfig": {"chunkSize": 350}},
    "defaultParsingConfig": {"layoutParsingConfig": {}},
}


class CloudError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status


class Cloud:
    def __init__(self, client: httpx.Client, settings: LegalLibrarySettings):
        self.client = client
        self.settings = settings
        self.bucket_url = f"{STORAGE}/b/{settings.bucket}"
        self.credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        self.auth_request = Request()

    def request(self, method: str, url: str, **kwargs) -> dict:
        headers = {"x-goog-user-project": self.settings.project, **kwargs.pop("headers", {})}
        self.credentials.before_request(self.auth_request, method, url, headers)
        response = self.client.request(method, url, headers=headers, **kwargs)
        if not response.is_success:
            try:
                message = response.json().get("error", {}).get("message", "")
            except ValueError:
                message = ""
            raise CloudError(response.status_code, message)
        return response.json()

    def get(self, url: str) -> dict | None:
        try:
            return self.request("GET", url)
        except CloudError as exc:
            if exc.status == 404:
                return None
            raise

    def wait(self, operation: dict, timeout: float = 240) -> dict:
        deadline = monotonic() + timeout
        name = operation["name"]
        while not operation.get("done"):
            if monotonic() >= deadline:
                raise TimeoutError(f"Operation still pending: {name}")
            sleep(3)
            operation = self.request("GET", f"{DE}/{name}")
        if operation.get("error"):
            raise RuntimeError(f"Operation {name} failed: {operation['error']}")
        return operation.get("response", {})


def ensure_bucket(cloud: Cloud) -> None:
    settings = cloud.settings
    if not settings.bucket_location:
        raise ValueError("Set LEGAL_LIBRARY_BUCKET_LOCATION for the corpus bucket.")
    bucket = cloud.get(cloud.bucket_url)
    existed = bucket is not None
    if bucket is None:
        iam = {"uniformBucketLevelAccess": {"enabled": True}, "publicAccessPrevention": "enforced"}
        try:
            bucket = cloud.request(
                "POST",
                f"{STORAGE}/b",
                params={"project": settings.project},
                json={
                    "name": settings.bucket,
                    "location": settings.bucket_location,
                    "storageClass": "STANDARD",
                    "iamConfiguration": iam,
                },
            )
        except CloudError as exc:
            if exc.status != 409:
                raise
            bucket = cloud.request("GET", cloud.bucket_url)
            existed = True
    iam = bucket.get("iamConfiguration", {})
    if (
        bucket.get("projectNumber") != settings.project_number
        or bucket.get("location", "").lower() != settings.bucket_location
        or bucket.get("storageClass") != "STANDARD"
        or not iam.get("uniformBucketLevelAccess", {}).get("enabled")
        or iam.get("publicAccessPrevention") != "enforced"
    ):
        raise RuntimeError(f"Existing bucket {settings.bucket} does not match the approved configuration.")
    print(
        f"{'Reused' if existed else 'Created'} gs://{settings.bucket} ({settings.bucket_location}, Standard)",
        flush=True,
    )


def ensure_resource(cloud: Cloud, path: str, id_parameter: str, spec: dict) -> dict:
    parent, resource_id = path.rsplit("/", 1)
    current = cloud.get(f"{DE}/{path}")
    if current is None:
        try:
            operation = cloud.request("POST", f"{DE}/{parent}", params={id_parameter: resource_id}, json=spec)
            print(f"Requested creation of {path}", flush=True)
            cloud.wait(operation)
        except CloudError as exc:
            if exc.status != 409:
                raise
        current = cloud.request("GET", f"{DE}/{path}")
    else:
        print(f"Reused {path}", flush=True)
    return current


def provision(cloud: Cloud) -> None:
    ensure_bucket(cloud)
    settings = cloud.settings
    store_spec = {
        "displayName": settings.store,
        "industryVertical": "GENERIC",
        "solutionTypes": ["SOLUTION_TYPE_SEARCH"],
        "contentConfig": "CONTENT_REQUIRED",
        "documentProcessingConfig": PROCESSING,
    }
    store = ensure_resource(cloud, settings.store_path, "dataStoreId", store_spec)
    if store.get("contentConfig") != "CONTENT_REQUIRED" or "SOLUTION_TYPE_SEARCH" not in store.get("solutionTypes", []):
        raise RuntimeError("The existing search store is not an unstructured search data store.")
    processing = store.get("documentProcessingConfig", {})
    if (
        processing.get("chunkingConfig", {}).get("layoutBasedChunkingConfig", {}).get("chunkSize") != 350
        or "layoutParsingConfig" not in processing.get("defaultParsingConfig", {})
        or processing.get("parsingConfigOverrides")
    ):
        raise RuntimeError("The search store does not match the approved parser and chunking configuration.")
    engine_spec = {
        "displayName": settings.engine,
        "dataStoreIds": [settings.store],
        "solutionType": "SOLUTION_TYPE_SEARCH",
        "industryVertical": "GENERIC",
        "searchEngineConfig": {"searchTier": "SEARCH_TIER_ENTERPRISE"},
    }
    engine_path = f"{settings.collection}/engines/{settings.engine}"
    engine = ensure_resource(cloud, engine_path, "engineId", engine_spec)
    config = engine.get("searchEngineConfig", {})
    if (
        engine.get("dataStoreIds") != [settings.store]
        or config.get("searchTier") != "SEARCH_TIER_ENTERPRISE"
        or config.get("searchAddOns")
    ):
        raise RuntimeError("The engine does not match the approved data store and search tier.")
    print(f"Verified {settings.collection} search configuration.", flush=True)


def main() -> None:
    verified_files()
    settings = LegalLibrarySettings(enabled=True)
    gcloud = which("gcloud")
    if gcloud is None:
        raise SystemExit("Install the Google Cloud CLI before provisioning.")
    subprocess.run(  # noqa: S603 - fixed operation and project, no input interpolation
        [gcloud, "services", "enable", "discoveryengine.googleapis.com", f"--project={settings.project}", "--quiet"],
        check=True,
    )
    print("Discovery Engine API enabled.", flush=True)
    with httpx.Client(timeout=30) as client:
        provision(Cloud(client, settings))


if __name__ == "__main__":
    main()
