"""Re-fetch official legal registry URLs and report byte-level drift and reachability."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

_REGISTRY = Path(__file__).resolve().parents[1] / "backend/haqmera/legal/data/registry.json"
_MAX_BYTES = 32 * 1024 * 1024
_OWNER_PDFS = {
    "pb-payment-wages": "payment-of-wages-act-1936-punjab.pdf",
    "pb-minimum-wages-act": "punjab-minimum-wages-act-2019.pdf",
    "pb-labour-code-2026": "punjab-labour-code-2026.pdf",
    "pb-minimum-wage-2025": "punjab-minimum-wage-notification-2025.pdf",
}


def fetch_digest(url: str, timeout: float) -> tuple[str | None, str | None]:
    if not url.startswith("https://"):
        return None, "HTTPS required"
    try:
        request = Request(url, headers={"Accept-Encoding": "identity"})  # noqa: S310
        with urlopen(request, timeout=timeout) as response:  # noqa: S310 — curated public HTTPS sources
            if not response.geturl().startswith("https://"):
                return None, "redirected away from HTTPS"
            body = response.read(_MAX_BYTES + 1)
            if not body or len(body) > _MAX_BYTES:
                return None, "empty or oversized response"
            return sha256(body).hexdigest(), None
    except HTTPError as exc:
        return None, f"HTTP {exc.code}"
    except (OSError, ValueError) as exc:
        return None, str(exc)


def verify_owner_pdfs(rows: list[dict], directory: Path) -> int:
    baselines = {row["source_id"]: row.get("content_sha256") for row in rows}
    failures = 0
    for source_id, filename in sorted(_OWNER_PDFS.items()):
        path = directory / filename
        baseline = baselines.get(source_id)
        try:
            digest = sha256(path.read_bytes()).hexdigest()
        except OSError as exc:
            print(f"LOCAL_UNREADABLE {source_id} {exc}")
            failures += 1
            continue
        if digest != baseline:
            print(f"LOCAL_DRIFT {source_id} expected {baseline}, read {digest}")
            failures += 1
        else:
            print(f"LOCAL_MATCH {source_id} {digest}")
    return int(failures > 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=_REGISTRY)
    parser.add_argument("--timeout", type=float, default=12.0)
    parser.add_argument("--offline", action="store_true", help="check only the supplied PDFs beside the registry")
    args = parser.parse_args()
    rows = json.loads(args.registry.read_text(encoding="utf-8"))["sources"]
    if args.offline:
        return verify_owner_pdfs(rows, args.registry.parent / "official")
    urls = sorted({row["official_url"] for row in rows if row.get("official_url")})
    with ThreadPoolExecutor(max_workers=4) as executor:
        fetched = dict(zip(urls, executor.map(lambda url: fetch_digest(url, args.timeout), urls), strict=True))
    # Government sites sometimes reset a public request during a batch. Retry failed URLs at lower concurrency.
    retries = [url for url in urls if fetched[url][1] is not None]
    with ThreadPoolExecutor(max_workers=2) as executor:
        fetched.update(zip(retries, executor.map(lambda url: fetch_digest(url, args.timeout), retries), strict=True))

    counts = dict.fromkeys(("MATCH", "DRIFT", "UNREACHABLE", "NO_BASELINE", "NO_URL"), 0)
    for row in sorted(rows, key=lambda row: row["source_id"]):
        url = row.get("official_url")
        baseline = row.get("content_sha256")
        if not url:
            status, detail = "NO_URL", row.get("verification_note", "")
        else:
            actual, error = fetched[url]
            if error:
                status, detail = "UNREACHABLE", f"{error} | {url}"
            elif not baseline:
                status, detail = "NO_BASELINE", f"{actual} | {url}"
            elif baseline == actual:
                status, detail = "MATCH", f"{actual} | {url}"
            else:
                status, detail = "DRIFT", f"expected {baseline}, fetched {actual} | {url}"
        counts[status] += 1
        print(f"{status} {row['source_id']} {detail}")
    print(" ".join(f"{status}={count}" for status, count in counts.items()))
    return int(any(counts[key] for key in ("DRIFT", "UNREACHABLE", "NO_BASELINE", "NO_URL")))


if __name__ == "__main__":
    raise SystemExit(main())
