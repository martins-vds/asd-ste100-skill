import json

import pytest

from ste100.data import Dictionary, digest
from ste100.nlp import load_model


@pytest.fixture(scope="session")
def nlp():
    return load_model()


def entry(word, pos="n", approved=True, forms=None, **changes):
    value = {
        "id": f"synthetic-{word}-{pos}", "headword": word, "pos": pos,
        "approved": approved, "forms": forms or [word],
        "senses": ["A deliberately synthetic test meaning."] if approved else [],
        "notes": [], "alternatives": [] if approved else ["Use another construction."],
        "plural_allowed": pos == "n", "source": {"printed_page": "synthetic", "pdf_page": 1},
    }
    value.update(changes)
    return value


@pytest.fixture
def dictionary_raw():
    return {
        "schema_version": 1, "edition": 9,
        "entries": [
            entry("the", "art"), entry("a", "art"), entry("panel"),
            entry("open", "v", forms=["open", "opens", "opened"]),
            entry("put on", "v", forms=["put on", "puts on"]),
            entry("oil"), entry("quick", "adj", forms=["quick", "quicker"]),
            entry("badword", approved=False),
        ],
    }


@pytest.fixture
def dictionary_path(tmp_path, dictionary_raw):
    path = tmp_path / "dictionary.json"
    path.write_text(json.dumps(dictionary_raw))
    return path


@pytest.fixture
def dictionary(dictionary_path):
    return Dictionary(dictionary_path)


@pytest.fixture
def glossary():
    return {"schema_version": 1, "terms": []}


@pytest.fixture
def simulated_verified_paths(tmp_path, dictionary_raw):
    """Simulate a verifier's attestation format, NOT actual official content."""
    for approved, target in ((True, 875), (False, 1274)):
        existing = sum(e["approved"] == approved for e in dictionary_raw["entries"])
        dictionary_raw["entries"].extend(
            entry(f"synthetic-{approved}-{i}", approved=approved) for i in range(target - existing)
        )
    path = tmp_path / "simulated-dictionary.json"
    path.write_text(json.dumps(dictionary_raw))
    manifest = {
        "schema_version": 1, "edition": 9, "issue_date": "2025-01-15",
        "dictionary_sha256": digest(dictionary_raw), "kind": "official",
        "verification": "reviewed", "reviewer": "SIMULATED unit-test verifier, not ASD",
        "verification_reference": "SIMULATED attestation for exercising validator branches only",
        "source_inventory": {"approved": 875, "nonapproved": 1274},
        "source_sha256": "0" * 64, "distribution": "local-only",
        "rights_reference": "SIMULATED data; no real official-data rights asserted",
        "verified_pages": [1], "dictionary_page_range": [1, 1],
        "inventory_reconciliation": "SIMULATED one generated entry per group",
        "inventory_groups": [
            {"approved": e["approved"], "entry_ids": [e["id"]]} for e in dictionary_raw["entries"]
        ],
    }
    manifest_path = tmp_path / "simulated-manifest.json"
    manifest_path.write_text(json.dumps(manifest))
    return path, manifest_path
