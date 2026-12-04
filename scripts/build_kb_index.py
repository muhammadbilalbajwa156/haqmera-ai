"""Embed every sample question of the reviewed answer bank into backend/haqmera/assistant/knowledge/kb_index.json.

Run after changing the bank:  ACCESS_TOKEN=$(gcloud auth print-access-token) PROJECT=<id> \
    PYTHONPATH=backend .venv/bin/python scripts/build_kb_index.py
Only asks that are new since the last run are sent; vectors for removed asks are dropped.
"""

import json
import os
import sys

import httpx

from haqmera.assistant.knowledge import knowledge_base
from haqmera.assistant.knowledge.semantic import DIMENSIONS, INDEX_PATH, LOCATION, MODEL, ask_key, encode

BATCH = 100


def main() -> int:
    token, project = os.environ["ACCESS_TOKEN"], os.environ["PROJECT"]
    url = (
        f"https://{LOCATION}-aiplatform.googleapis.com/v1/projects/{project}/locations/{LOCATION}"
        f"/publishers/google/models/{MODEL}:predict"
    )
    try:
        old = json.loads(INDEX_PATH.read_text(encoding="utf-8"))
        vectors = old["vectors"] if old.get("model") == MODEL and old.get("dimensions") == DIMENSIONS else {}
    except (OSError, ValueError, KeyError):
        vectors = {}
    asks = {ask_key(a): a for entry in knowledge_base().entries for a in entry.asks}
    todo = [(k, a) for k, a in asks.items() if k not in vectors]
    with httpx.Client(timeout=60, headers={"Authorization": f"Bearer {token}"}) as http:
        for start in range(0, len(todo), BATCH):
            chunk = todo[start : start + BATCH]
            body = {
                "instances": [{"content": a, "task_type": "SEMANTIC_SIMILARITY"} for _, a in chunk],
                "parameters": {"outputDimensionality": DIMENSIONS},
            }
            response = http.post(url, json=body)
            response.raise_for_status()
            for (key, _), row in zip(chunk, response.json()["predictions"], strict=True):
                vectors[key] = encode(row["embeddings"]["values"])
            print(f"embedded {min(start + BATCH, len(todo))}/{len(todo)}", file=sys.stderr)
    kept = {k: v for k, v in vectors.items() if k in asks}
    INDEX_PATH.write_text(
        json.dumps({"model": MODEL, "dimensions": DIMENSIONS, "vectors": kept}, separators=(",", ":")),
        encoding="utf-8",
    )
    print(f"{len(kept)} asks indexed ({len(todo)} new)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
