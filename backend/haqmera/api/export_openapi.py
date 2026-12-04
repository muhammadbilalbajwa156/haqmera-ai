"""Write the frontend OpenAPI contract without initializing accounts or model clients."""

import json
from pathlib import Path

from haqmera.main import create_app


def main() -> None:
    destination = Path(__file__).resolve().parents[3] / "docs" / "openapi.json"
    destination.write_text(json.dumps(create_app().openapi(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
