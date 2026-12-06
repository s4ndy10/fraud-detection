"""Export the actual local API contract without opening a database or server."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app import app  # noqa: E402


if __name__ == "__main__":
    target = ROOT / "api-specs" / "openapi.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(app.openapi(), indent=2) + "\n", encoding="utf-8")
    print(f"Exported runtime OpenAPI {app.openapi()['openapi']} to {target}")
