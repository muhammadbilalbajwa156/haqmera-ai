"""Select the configured storage adapter without silent fallback."""

import os

from google.auth.exceptions import GoogleAuthError
from google.cloud.firestore_v1 import AsyncClient

from haqmera.config import Environment, Settings, StorageBackend
from haqmera.core.interfaces import Repository
from haqmera.runtime.errors import Unavailable
from haqmera.storage.firestore import FirestoreRepository
from haqmera.storage.local import LocalDevRepository


def build_repository(settings: Settings) -> Repository:
    if settings.storage_backend == StorageBackend.LOCAL_DEV:
        if settings.environment == Environment.PRODUCTION:
            raise ValueError("Production requires Firestore.")
        return LocalDevRepository(getattr(settings, "local_data_file", None))
    emulator = os.getenv("FIRESTORE_EMULATOR_HOST")
    if emulator and settings.environment == Environment.PRODUCTION:
        raise ValueError("Production requires Firestore outside the emulator.")
    project = settings.google_cloud_project or settings.firebase_project_id
    try:
        return FirestoreRepository(AsyncClient(project=project or ("demo-haqmera" if emulator else None)))
    except GoogleAuthError:
        raise Unavailable() from None
