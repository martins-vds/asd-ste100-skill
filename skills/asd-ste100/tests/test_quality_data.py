import copy
import json

import pytest

from conftest import entry
from ste100.data import DataError, Dictionary, load_glossary, validate_dictionary
from test_data import term


@pytest.mark.parametrize("field", ["term", "meaning", "domain", "approval_source", "referent"])
@pytest.mark.parametrize("value", [None, "", "  ", []])
def test_glossary_required_field_errors(term, field, value, tmp_path):
    term[field] = value
    path = tmp_path / "terms.json"
    path.write_text(json.dumps({"schema_version": 1, "terms": [term]}))
    with pytest.raises(DataError) as exc:
        load_glossary(path)
    assert str(exc.value) == f"Glossary term needs {field}."


@pytest.mark.parametrize("kind,category", [("TN", 1), ("TN", 22), ("TV", 1), ("TV", 4)])
def test_term_category_bounds(term, tmp_path, kind, category):
    term.update(kind=kind, category=category)
    path = tmp_path / "terms.json"
    path.write_text(json.dumps({"schema_version": 1, "terms": [term]}))
    assert load_glossary(path)["terms"] == [term]


@pytest.mark.parametrize("kind,category", [
    ("TN", 0), ("TN", 23), ("TN", True), ("TV", 0), ("TV", 5), ("TV", "1"),
])
def test_invalid_term_categories_are_not_silently_coerced(term, tmp_path, kind, category):
    term.update(kind=kind, category=category)
    path = tmp_path / "terms.json"
    path.write_text(json.dumps({"schema_version": 1, "terms": [term]}))
    with pytest.raises(DataError) as exc:
        load_glossary(path)
    assert str(exc.value) == f"Invalid {kind} category."


@pytest.mark.parametrize("category", [10, 15])
def test_verbatim_only_for_eligible_material(term, tmp_path, category):
    term.update(category=category, verbatim=True)
    path = tmp_path / "terms.json"
    path.write_text(json.dumps({"schema_version": 1, "terms": [term]}))
    assert load_glossary(path)["terms"][0]["verbatim"] is True
    term["kind"] = "TV"
    term["category"] = 1
    path.write_text(json.dumps({"schema_version": 1, "terms": [term]}))
    with pytest.raises(DataError) as exc:
        load_glossary(path)
    assert str(exc.value) == "Verbatim text requires quoted-material or documentation TN eligibility."


@pytest.mark.parametrize("field,value,message", [
    ("forms", None, "Glossary needs explicit forms."),
    ("forms", [], "Glossary needs explicit forms."),
    ("forms", ["other"], "Glossary forms must include the preferred term."),
    ("short_forms", "bad", "short_forms must be a string list."),
    ("short_forms", [""], "short_forms must be a string list."),
    ("verbatim", "yes", "verbatim must be boolean."),
    ("kind", None, "Glossary kind must be TN or TV."),
])
def test_term_form_and_policy_errors(term, tmp_path, field, value, message):
    term[field] = value
    path = tmp_path / "terms.json"
    path.write_text(json.dumps({"schema_version": 1, "terms": [term]}))
    with pytest.raises(DataError) as exc:
        load_glossary(path)
    assert str(exc.value) == message


def test_short_forms_and_case_sensitive_ambiguity(term, tmp_path):
    term["forms"] = ["TASK QUEUE", "queue of tasks"]
    term["short_forms"] = ["TQ"]
    path = tmp_path / "terms.json"
    path.write_text(json.dumps({"schema_version": 1, "terms": [term]}))
    assert load_glossary(path)["terms"] == [term]
    other = copy.deepcopy(term)
    other["term"] = "other"
    other["forms"] = ["other"]
    other["short_forms"] = ["tq"]
    path.write_text(json.dumps({"schema_version": 1, "terms": [term, other]}))
    with pytest.raises(DataError) as exc:
        load_glossary(path)
    assert str(exc.value) == "Ambiguous duplicate glossary form: tq"


def test_dictionary_search_empty_query_case_and_exact_limit(tmp_path):
    records = [entry(name, senses=[sense]) for name, sense in (
        ("panel", "A surface"), ("lamp", "A light"), ("surface", "A panel"),
    )]
    path = tmp_path / "dictionary.json"
    path.write_text(json.dumps({"schema_version": 1, "edition": 9, "entries": records}))
    dictionary = Dictionary(path)
    assert dictionary.search("", 2) == records[:2]
    assert dictionary.search("PANEL", 1) == records[:1]
    assert dictionary.search("SURFACE") == [records[0], records[2]]
    assert dictionary.search("light") == [records[1]]


@pytest.mark.parametrize("field,value,message", [
    ("headword", "", "missing headword."),
    ("pos", "adjective", "invalid part of speech."),
    ("approved", 1, "approved must be boolean."),
    ("forms", [], "list every permitted form; do not infer missing forms."),
    ("forms", ["other"], "forms must include headword."),
    ("senses", [], "approved entry needs senses."),
    ("notes", [""], "notes must be a string list."),
    ("alternatives", None, "alternatives must be a string list."),
    ("plural_allowed", None, "plural_allowed must be boolean."),
])
def test_dictionary_entry_error_contract(field, value, message):
    record = entry("item")
    record[field] = value
    with pytest.raises(DataError) as exc:
        validate_dictionary({"schema_version": 1, "edition": 9, "entries": [record]})
    assert str(exc.value) == f"{record['id']}: {message}"


@pytest.mark.parametrize("field,value,message", [
    ("schema_version", 2, "Manifest edition/date mismatch."),
    ("edition", 8, "Manifest edition/date mismatch."),
    ("issue_date", "2025-01-16", "Manifest edition/date mismatch."),
    ("dictionary_sha256", "wrong", "Dictionary checksum mismatch."),
    ("kind", "candidate", "Synthetic or candidate data cannot satisfy strict checks."),
    ("verification", "extracted", "Dictionary requires page-by-page verification, not only extraction."),
    ("reviewer", "", "Dictionary requires an identified reviewer and verification evidence."),
    ("verification_reference", " ", "Dictionary requires an identified reviewer and verification evidence."),
    ("source_inventory", {"approved": 874, "nonapproved": 1274}, "Source inventory has not been reconciled."),
    ("source_sha256", "0" * 63, "Missing source PDF SHA-256."),
    ("source_sha256", "0" * 63 + "z", "Missing source PDF SHA-256."),
    ("source_sha256", None, "Missing source PDF SHA-256."),
    ("distribution", "public", "Declare local-only or authorized distribution."),
    ("rights_reference", "", "Missing rights/usage reference."),
    ("verified_pages", [], "Missing verified dictionary pages."),
    ("verified_pages", [True], "Missing verified dictionary pages."),
    ("verified_pages", [0], "Missing verified dictionary pages."),
    ("verified_pages", [2], "Some entry pages were not verified."),
    ("inventory_reconciliation", "", "Explain how source word counts reconcile to entries, senses, and forms."),
    ("inventory_groups", {}, "Missing word-to-entry inventory reconciliation."),
    ("dictionary_page_range", [1], "Specify the complete dictionary PDF page range."),
    ("dictionary_page_range", [True, 1], "Specify the complete dictionary PDF page range."),
    ("dictionary_page_range", [2, 1], "Specify the complete dictionary PDF page range."),
    ("dictionary_page_range", [1, 2], "Page verification has gaps or includes out-of-range pages."),
])
def test_every_manifest_prerequisite_error(simulated_verified_paths, field, value, message):
    dictionary_path, manifest_path = simulated_verified_paths
    manifest = json.loads(manifest_path.read_text())
    manifest[field] = value
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(DataError) as exc:
        Dictionary(dictionary_path).official_status(manifest_path)
    assert str(exc.value) == message


@pytest.mark.parametrize("group,message", [
    (None, "Malformed inventory group."),
    ({"approved": 1, "entry_ids": ["missing"]}, "Malformed inventory group."),
    ({"approved": True, "entry_ids": []}, "Inventory groups need entry IDs."),
    ({"approved": True, "entry_ids": ["missing"]}, "Inventory references unknown entries."),
])
def test_inventory_group_errors_are_precise(simulated_verified_paths, group, message):
    dictionary_path, manifest_path = simulated_verified_paths
    manifest = json.loads(manifest_path.read_text())
    manifest["inventory_groups"][0] = group
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(DataError) as exc:
        Dictionary(dictionary_path).official_status(manifest_path)
    assert str(exc.value) == message


def test_verified_manifest_is_returned_unchanged_and_attached(simulated_verified_paths):
    dictionary_path, manifest_path = simulated_verified_paths
    manifest = json.loads(manifest_path.read_text())
    dictionary = Dictionary(dictionary_path)
    assert dictionary.official_status(manifest_path) == manifest
    assert dictionary.manifest == manifest
    manifest["distribution"] = "authorized"
    manifest_path.write_text(json.dumps(manifest))
    assert dictionary.official_status(manifest_path) == manifest
