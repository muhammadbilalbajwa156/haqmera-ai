"""Private object bytes. Only the authenticated API exposes downloads."""

from functools import partial
from pathlib import Path
from shutil import rmtree
from tempfile import NamedTemporaryFile
from threading import RLock
from urllib.parse import quote

from anyio.to_thread import run_sync
from google.api_core.exceptions import GoogleAPICallError, NotFound, PreconditionFailed, RetryError
from google.auth.exceptions import GoogleAuthError
from google.cloud import storage
from google.cloud.storage.retry import DEFAULT_RETRY

from haqmera.config import Environment, Settings
from haqmera.runtime.errors import InvalidRequest, Unavailable
from haqmera.storage.records import document_id


def user_prefix(category: str, user_id: str) -> str:
    return f"{category}/{quote(document_id(user_id), safe='')}/"


def _segments(path: str, *, prefix: bool = False) -> tuple[str, ...]:
    parts = tuple(path.split("/"))
    if (
        len(parts) != 3
        or parts[0] not in {"evidence", "reports"}
        or (prefix and parts[2] != "")
        or any(
            not part
            or part in {".", ".."}
            or not part.isascii()
            or not all(char.isalnum() or char in "-_~.%=" for char in part)
            for part in (parts[:2] if prefix else parts)
        )
    ):
        raise InvalidRequest()
    return parts[:2] if prefix else parts


class LocalObjectStore:
    def __init__(self, root: Path = Path(".local_data/objects")) -> None:
        self.root = root.resolve()
        self._lock = RLock()

    def _path(self, path: str, *, prefix: bool = False) -> Path:
        target = self.root.joinpath(*_segments(path, prefix=prefix))
        if target.resolve() != target:
            raise InvalidRequest()
        return target

    async def put(self, path: str, data: bytes, content_type: str) -> None:
        def write() -> None:
            with self._lock:
                target = self._path(path)
                if target.exists():
                    if target.read_bytes() != data:
                        raise Unavailable()
                    return
                target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                temporary = None
                try:
                    with NamedTemporaryFile(dir=target.parent, delete=False) as stream:
                        temporary = Path(stream.name)
                        stream.write(data)
                    temporary.replace(target)
                finally:
                    if temporary is not None:
                        temporary.unlink(missing_ok=True)

        try:
            await run_sync(write)
        except OSError:
            raise Unavailable() from None

    async def get(self, path: str) -> bytes | None:
        def read() -> bytes:
            with self._lock:
                return self._path(path).read_bytes()

        try:
            return await run_sync(read)
        except FileNotFoundError:
            return None
        except OSError:
            raise Unavailable() from None

    async def delete(self, path: str) -> None:
        def remove() -> None:
            with self._lock:
                self._path(path).unlink(missing_ok=True)

        try:
            await run_sync(remove)
        except OSError:
            raise Unavailable() from None

    async def delete_prefix(self, prefix: str) -> int:
        def remove() -> int:
            with self._lock:
                target = self._path(prefix, prefix=True)
                if not target.exists():
                    return 0
                count = sum(path.is_file() for path in target.rglob("*"))
                rmtree(target)
                return count

        try:
            return await run_sync(remove)
        except OSError:
            raise Unavailable() from None


class GCSObjectStore:
    def __init__(self, bucket: storage.Bucket) -> None:
        self.bucket = bucket

    async def put(self, path: str, data: bytes, content_type: str) -> None:
        _segments(path)
        try:
            await run_sync(
                partial(
                    self.bucket.blob(path).upload_from_string,
                    data,
                    content_type=content_type,
                    timeout=10,
                    if_generation_match=0,
                    retry=DEFAULT_RETRY.with_timeout(30),
                )
            )
        except PreconditionFailed:
            if await self.get(path) != data:
                raise Unavailable() from None
        except (GoogleAPICallError, GoogleAuthError, RetryError):
            raise Unavailable() from None

    async def get(self, path: str) -> bytes | None:
        _segments(path)
        try:
            return await run_sync(partial(self.bucket.blob(path).download_as_bytes, timeout=10), abandon_on_cancel=True)
        except NotFound:
            return None
        except (GoogleAPICallError, GoogleAuthError, RetryError):
            raise Unavailable() from None

    async def delete(self, path: str) -> None:
        _segments(path)
        await self._delete_objects(path, exact=True)

    async def delete_prefix(self, prefix: str) -> int:
        _segments(prefix, prefix=True)
        return await self._delete_objects(prefix, exact=False)

    async def _delete_objects(self, prefix: str, *, exact: bool) -> int:
        def remove() -> int:
            deleted = 0
            for blob in self.bucket.list_blobs(prefix=prefix, versions=True, timeout=10):
                if exact and blob.name != prefix:
                    continue
                try:
                    blob.delete(if_generation_match=blob.generation, timeout=10)
                except NotFound:
                    continue
                deleted += 1
            return deleted

        try:
            return await run_sync(remove)
        except (GoogleAPICallError, GoogleAuthError, RetryError):
            raise Unavailable() from None


def build_object_store(settings: Settings) -> GCSObjectStore | LocalObjectStore:
    if settings.evidence_bucket:
        try:
            client = storage.Client(project=settings.google_cloud_project)
        except (GoogleAPICallError, GoogleAuthError):
            raise Unavailable() from None
        return GCSObjectStore(client.bucket(settings.evidence_bucket))
    if settings.environment == Environment.PRODUCTION:
        raise Unavailable()
    return LocalObjectStore()
