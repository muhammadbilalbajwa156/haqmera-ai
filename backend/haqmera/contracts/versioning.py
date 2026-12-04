"""Canonical document hashes and version selection."""

import json
from hashlib import sha256

from pydantic import BaseModel

from haqmera.runtime.errors import Conflict, NotFound
from haqmera.schemas.rights import ComplaintVersion, ContractVersion

DOCUMENT_ID = r"^[A-Za-z0-9_.:-]{3,80}$"
# Allow room for the storage encoding and indexing overhead of an inline version history.
_MAX_DOCUMENT_BYTES = 700_000


def content_hash(model: BaseModel | dict) -> str:
    data = model.model_dump(mode="json") if isinstance(model, BaseModel) else model
    canonical = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return sha256(canonical.encode()).hexdigest()


def select_version[T: (ContractVersion, ComplaintVersion)](versions: list[T], current: int, requested: int | None) -> T:
    wanted = current if requested is None else requested
    for version in versions:
        if version.version == wanted:
            return version
    raise NotFound()


def check_document_size(document: BaseModel) -> None:
    if len(document.model_dump_json().encode()) > _MAX_DOCUMENT_BYTES:
        raise Conflict()
