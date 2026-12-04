from unittest.mock import AsyncMock

import pytest

from haqmera.core.interfaces import Principal
from haqmera.places.maps import MapsClient
from haqmera.places.registry import load_directory
from haqmera.places.service import PlacesService
from haqmera.places.settings import PlacesSettings
from haqmera.storage.local import LocalDevRepository


@pytest.fixture
def repo():
    return LocalDevRepository()


@pytest.fixture
def worker():
    return Principal("test-worker", "dev")


@pytest.fixture
def maps():
    return AsyncMock(spec=MapsClient)


@pytest.fixture
def make_places(maps):
    def make(**overrides):
        settings = PlacesSettings(**overrides)
        return PlacesService(settings, load_directory(), maps)

    return make
