"""Single allowlist for indexing and source attribution."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from haqmera.legal.registry import load_registry
from haqmera.schemas.rights import LegalSource

OFFICIAL = Path(__file__).resolve().parents[1] / "data" / "official"
CODE = "pb-labour-code-2026"
CODE_STATUS = "enacted; commencement not yet verified; not applied"
NOTICE = "pb-minimum-wage-2025"
TRANSCRIPT = "punjab-minimum-wage-notification-2025.transcript.txt"
# The registry pins the scan. The reviewed transcript is a separate artifact.
TRANSCRIPT_SHA256 = "8d4d27d36de03744149b15d275a2ab5920f7f1d5041e1e9ff0b8cb744fcad79b"


@dataclass(frozen=True, slots=True)
class OfficialDocument:
    filename: str
    body_start_page: int
    transcript: str | None = None

    @property
    def index_filename(self) -> str:
        return self.transcript or self.filename

    @property
    def mime_type(self) -> str:
        return "text/plain" if self.transcript else "application/pdf"


DOCUMENTS = {
    "pb-payment-wages": OfficialDocument("payment-of-wages-act-1936-punjab.pdf", 3),
    "pb-minimum-wages-act": OfficialDocument("punjab-minimum-wages-act-2019.pdf", 3),
    NOTICE: OfficialDocument("punjab-minimum-wage-notification-2025.pdf", 1, TRANSCRIPT),
    CODE: OfficialDocument("punjab-labour-code-2026.pdf", 14),
}


def source_record(source_id: str) -> LegalSource:
    record = load_registry().get_source(source_id)
    if record is None or not record.content_sha256 or not record.official_url or not record.last_verified:
        raise ValueError(f"Missing source verification for {source_id}")
    return record


def verified_files(directory: Path = OFFICIAL) -> dict[str, bytes]:
    expected = {document.filename: source_record(key).content_sha256 for key, document in DOCUMENTS.items()}
    expected[TRANSCRIPT] = TRANSCRIPT_SHA256
    verified = {}
    for filename, digest in expected.items():
        content = (directory / filename).read_bytes()
        if sha256(content).hexdigest() != digest:
            raise ValueError(f"SHA-256 mismatch: {filename}")
        verified[filename] = content
    return verified
