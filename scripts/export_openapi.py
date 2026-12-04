"""Regenerate docs/openapi.json from the FastAPI app (dev settings, no cloud access)."""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("AI_PROVIDER", "disabled")

from haqmera.main import create_app  # noqa: E402

spec = create_app().openapi()
(ROOT / "docs" / "openapi.json").write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n")
print(f"paths={len(spec['paths'])}")
