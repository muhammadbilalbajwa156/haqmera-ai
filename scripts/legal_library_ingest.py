"""Upload only verified files and register their four stable Discovery Engine IDs."""

from hashlib import sha256
from urllib.parse import quote

import httpx
from legal_library_provision import DE, Cloud, CloudError, ensure_bucket

from haqmera.legal.library.config import LegalLibrarySettings
from haqmera.legal.library.sources import DOCUMENTS, verified_files


def documents_url(settings: LegalLibrarySettings) -> str:
    return f"{DE}/{settings.store_path}/branches/default_branch/documents"


def inventory(cloud: Cloud, url: str, key: str) -> list[dict]:
    items = []
    params = {}
    while True:
        page = cloud.request("GET", url, params=params)
        items.extend(page.get(key, []))
        if not (token := page.get("nextPageToken")):
            return items
        params["pageToken"] = token


def ensure_object(cloud: Cloud, filename: str, data: bytes, existing: dict | None) -> None:
    objects_url = f"{cloud.bucket_url}/o"
    created = False
    if existing is None:
        try:
            existing = cloud.request(
                "POST",
                f"https://storage.googleapis.com/upload/storage/v1/b/{cloud.settings.bucket}/o",
                params={"uploadType": "media", "name": filename, "ifGenerationMatch": 0},
                headers={"content-type": "application/pdf" if filename.endswith(".pdf") else "text/plain"},
                content=data,
            )
            created = True
        except CloudError as exc:
            if exc.status != 412:
                raise
            existing = cloud.request("GET", f"{objects_url}/{quote(filename, safe='')}")
    # Check the actual remote bytes, including objects left by previous or concurrent runs.
    url = f"{objects_url}/{quote(filename, safe='')}"
    headers = {"x-goog-user-project": cloud.settings.project}
    cloud.credentials.before_request(cloud.auth_request, "GET", url, headers)
    response = cloud.client.get(url, params={"alt": "media", "generation": existing["generation"]}, headers=headers)
    response.raise_for_status()
    if sha256(response.content).digest() != sha256(data).digest():
        raise RuntimeError(f"Remote SHA-256 mismatch for {filename}")
    print(f"{'Uploaded' if created else 'Verified existing'} {filename} ({len(data)} bytes)", flush=True)


def ingest(cloud: Cloud, files: dict[str, bytes]) -> None:
    ensure_bucket_exists = cloud.get(cloud.bucket_url)
    if ensure_bucket_exists is None:
        raise RuntimeError("Run legal_library_provision.py before ingesting.")
    ensure_bucket(cloud)
    objects = {row["name"]: row for row in inventory(cloud, f"{cloud.bucket_url}/o", "items")}
    if objects.keys() - files.keys():
        raise RuntimeError("The legal library bucket contains objects outside the approved inventory.")
    for name, data in files.items():
        ensure_object(cloud, name, data, objects.get(name))

    index = documents_url(cloud.settings)
    indexed = {row["id"]: row for row in inventory(cloud, index, "documents")}
    if indexed.keys() - DOCUMENTS.keys():
        raise RuntimeError("The legal library index contains documents outside the approved inventory.")
    pending = []
    for key, document in DOCUMENTS.items():
        filename = document.index_filename
        content = {"uri": f"gs://{cloud.settings.bucket}/{filename}", "mimeType": document.mime_type}
        metadata = {"source_sha256": sha256(files[filename]).hexdigest()}
        if key in indexed:
            current = indexed[key]
            if current.get("content") != content or current.get("structData") != metadata:
                raise RuntimeError(f"Existing index metadata differs for {key}")
            print(f"Verified existing index metadata for {key}", flush=True)
            continue
        pending.append({"id": key, "content": content, "structData": metadata})
    if pending:
        operation = cloud.request(
            "POST",
            f"{index}:import",
            json={"inlineSource": {"documents": pending}, "reconciliationMode": "INCREMENTAL"},
        )
        print(f"Requested import of {len(pending)} official documents ({operation['name']}).", flush=True)
        outcome = cloud.wait(operation, timeout=600)
        if outcome.get("errorSamples"):
            raise RuntimeError(f"Import reported document errors: {outcome['errorSamples']}")
        print("Import finished. Search visibility can lag indexing.", flush=True)
    else:
        print("All four official document IDs already exist. Skipped reimport.", flush=True)


def main() -> None:
    settings = LegalLibrarySettings(enabled=True)
    files = verified_files()
    with httpx.Client(timeout=45) as client:
        ingest(Cloud(client, settings), files)


if __name__ == "__main__":
    main()
