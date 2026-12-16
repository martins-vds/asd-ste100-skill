import copy
import json

import pytest

from ste100.data import DataError, Dictionary, digest, load_glossary, validate_dictionary
from conftest import entry


def test_lookup_is_case_insensitive(dictionary):
    assert dictionary.lookup("PANEL")[0]["headword"] == "panel"
    assert dictionary.lookup("panels") == []
    assert dictionary.lookup("absent") == []


def test_search_returns_bounded_results(dictionary):
    assert len(dictionary.search("synthetic", limit=2)) == 2
    assert dictionary.search("notfound") == []


@pytest.mark.parametrize(("field", "value"), [
    ("pos", "wrong"), ("pos", []), ("forms", []), ("senses", []),
    ("approved", "yes"), ("plural_allowed", 1), ("source", {}),
    ("headword", ""), ("id", None),
])
def test_reject_invalid_entries(dictionary_raw, field, value):
    dictionary_raw["entries"][0][field] = value
    with pytest.raises(DataError):
        validate_dictionary(dictionary_raw)


def test_duplicate_entry_rejected(dictionary_raw):
    dictionary_raw["entries"].append(copy.deepcopy(dictionary_raw["entries"][0]))
    with pytest.raises(DataError):
        validate_dictionary(dictionary_raw)


def test_multi_pos_and_senses_allowed(dictionary_raw):
    dictionary_raw["entries"] += [entry("open", "adj", senses=["First synthetic sense.", "Second synthetic sense."])]
    assert validate_dictionary(dictionary_raw)


def test_wrong_edition_rejected(dictionary_raw):
    dictionary_raw["edition"] = 8
    with pytest.raises(DataError):
        validate_dictionary(dictionary_raw)


def test_synthetic_manifest_cannot_pass(dictionary, tmp_path):
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps({"schema_version": 1, "edition": 9, "issue_date": "2025-01-15",
                                "dictionary_sha256": dictionary.hash, "kind": "synthetic"}))
    with pytest.raises(DataError, match="Synthetic"):
        dictionary.official_status(path)


def test_incomplete_official_attestation_rejected(dictionary, tmp_path):
    value = {
        "schema_version": 1, "edition": 9, "issue_date": "2025-01-15",
        "dictionary_sha256": dictionary.hash, "kind": "official",
        "verification": "reviewed", "reviewer": "Synthetic test",
        "verification_reference": "Synthetic test", "source_inventory": {"approved": 875, "nonapproved": 1274},
        "source_sha256": "0" * 64, "distribution": "local-only", "rights_reference": "Synthetic test",
        "verified_pages": [1], "inventory_reconciliation": "Synthetic test",
        "inventory_groups": [{"approved": e["approved"], "entry_ids": [e["id"]]} for e in dictionary.entries],
    }
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(value))
    with pytest.raises(DataError, match="totals"):
        dictionary.official_status(path)


@pytest.fixture
def term():
    return {"term": "task queue", "meaning": "A test-only queue.", "kind": "TN",
            "category": 19, "domain": "tests", "approval_source": "test fixture",
            "referent": "queue", "forms": ["task queue"], "short_forms": []}


def test_governed_glossary(tmp_path, term):
    path = tmp_path / "glossary.json"
    path.write_text(json.dumps({"schema_version": 1, "terms": [term]}))
    assert load_glossary(path)["terms"][0] == term


@pytest.mark.parametrize(("field", "value"), [
    ("kind", "word"), ("kind", []), ("category", 23),
    ("domain", ""), ("approval_source", ""), ("forms", []), ("meaning", ""),
])
def test_glossary_cannot_be_an_allowlist(tmp_path, term, field, value):
    term[field] = value
    path = tmp_path / "glossary.json"
    path.write_text(json.dumps({"schema_version": 1, "terms": [term]}))
    with pytest.raises(DataError):
        load_glossary(path)


def test_invalid_json_is_explicit(tmp_path):
    path = tmp_path / "dictionary.json"
    path.write_text("{")
    with pytest.raises(DataError, match="Cannot read JSON"):
        Dictionary(path)


def test_complete_attestation_format_is_usable_not_authenticated(simulated_verified_paths):
    path, manifest_path = simulated_verified_paths
    dictionary = Dictionary(path)
    manifest = dictionary.official_status(manifest_path)
    # This proves structural validation, never that a claimed attestation is true.
    assert manifest["reviewer"].startswith("SIMULATED")
    assert dictionary.manifest is manifest


@pytest.mark.parametrize("defect", ["gap", "duplicate", "checksum", "alternative"])
def test_reconciliation_integrity(simulated_verified_paths, defect):
    path, manifest_path = simulated_verified_paths
    dictionary = Dictionary(path)
    manifest = json.loads(manifest_path.read_text())
    if defect == "gap":
        manifest["dictionary_page_range"] = [1, 2]
    elif defect == "duplicate":
        manifest["inventory_groups"][0]["entry_ids"].append(manifest["inventory_groups"][0]["entry_ids"][0])
        manifest["inventory_groups"][0]["explanation"] = "Invalid duplicate for test."
    elif defect == "checksum":
        manifest["dictionary_sha256"] = "wrong"
    else:
        dictionary.entries[0]["alternative_refs"] = ["does-not-exist"]
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(DataError):
        dictionary.official_status(manifest_path)
