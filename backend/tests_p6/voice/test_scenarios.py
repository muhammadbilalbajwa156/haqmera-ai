import pytest

from evaluations.phase6.mock import dataset, exercise


@pytest.mark.parametrize("scenario", dataset(), ids=lambda row: row["id"])
async def test_voice_scenario(scenario):
    await exercise(scenario)
