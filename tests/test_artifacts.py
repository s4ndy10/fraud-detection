import json
import re
from pathlib import Path

from backend.app import app


ROOT = Path(__file__).resolve().parents[1]


def test_document_links_resolve():
    files = [ROOT / "README.md"]
    for folder in ("docs", "diagrams", "presentation", "daily-commits"):
        files.extend((ROOT / folder).glob("*.md"))
    for path in files:
        for target in re.findall(r"\]\(([^)]+)\)", path.read_text()):
            if target.startswith(("https://", "http://", "#")):
                continue
            assert (path.parent / target.split("#")[0]).exists(), f"{path.name}: missing {target}"


def test_exported_openapi_matches_runtime():
    contract = json.loads((ROOT / "api-specs/openapi.json").read_text())
    assert contract == app.openapi(), "Run scripts/export_openapi.py after API changes"
