"""Owner's 14-step demo on both real storage adapters, entirely through HTTP."""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
from demo_phase45 import demo_client, run_demo


@pytest.mark.parametrize("backend", ["local-dev", "firestore"])
def test_demo_workflow(backend, tmp_path):
    if backend == "firestore" and not os.environ.get("FIRESTORE_EMULATOR_HOST"):
        pytest.skip("Start the Firestore emulator on 127.0.0.1:8110 for the integration run")
    with demo_client(backend, tmp_path) as demo:
        run_demo(*demo)
