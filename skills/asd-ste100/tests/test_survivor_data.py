import codecs
import copy
import json
from pathlib import Path

import pytest
from conftest import entry

from ste100 import data


@pytest.mark.parametrize(
    "raw,message",
    [
        (None, "Dictionary must be an object."),
        ([], "Dictionary must be an object."),
        ({}, "Expected dictionary schema 1, Issue 9."),
        ({"schema_version": 2, "edition": 9}, "Expected dictionary schema 1, Issue 9."),
        ({"schema_version": 1, "edition": 8}, "Expected dictionary schema 1, Issue 9."),
        (
            {"schema_version": 1, "edition": 9, "entries": []},
            "Dictionary entries must not be empty.",
        ),
        (
            {"schema_version": 1, "edition": 9, "entries": {}},
            "Dictionary entries must not be empty.",
        ),
        (
            {"schema_version": 1, "edition": 9, "entries": None},
            "Dictionary entries must not be empty.",
        ),
    ],
)
def test_dictionary_shape_errors(raw, message):
    with pytest.raises(data.DataError) as exc:
        data.validate_dictionary(raw)
    assert str(exc.value) == message


def test_entry_identity_errors_preserve_set():
    for value in (None, [], "entry"):
        ids = {"existing"}
        with pytest.raises(data.DataError) as exc:
            data.validate_entry(value, ids)
        assert str(exc.value) == "Each dictionary entry must be an object."
        assert ids == {"existing"}
    for identifier in (None, "", " ", "existing"):
        ids = {"existing"}
        with pytest.raises(data.DataError) as exc:
            data.validate_entry(entry("word", id=identifier), ids)
        assert str(exc.value) == "Dictionary entry IDs must be unique."
        assert ids == {"existing"}


@pytest.mark.parametrize(
    "source",
    [
        None,
        {},
        {"pdf_page": 1},
        {"printed_page": "page", "pdf_page": 0},
        {"printed_page": "", "pdf_page": 1},
        {"printed_page": "page", "pdf_page": True},
    ],
)
def test_entry_source_errors_identify_entry(source):
    with pytest.raises(data.DataError) as exc:
        data.validate_dictionary(
            {
                "schema_version": 1,
                "edition": 9,
                "entries": [entry("word", source=source)],
            }
        )
    assert (
        str(exc.value) == "synthetic-word-n: missing printed and PDF page provenance."
    )


def test_nonapproved_entry_requires_alternatives():
    with pytest.raises(data.DataError) as exc:
        data.validate_dictionary(
            {
                "schema_version": 1,
                "edition": 9,
                "entries": [entry("word", approved=False, alternatives=[])],
            }
        )
    assert str(exc.value) == "synthetic-word-n: nonapproved entry needs alternatives."


def test_dictionary_path_and_default_search_limit(tmp_path):
    raw = {
        "schema_version": 1,
        "edition": 9,
        "entries": [entry(f"word-{i}") for i in range(25)],
    }
    path = tmp_path / "words.json"
    path.write_text(json.dumps(raw))
    dictionary = data.Dictionary(path)
    assert dictionary.path == path
    assert dictionary.search("word") == raw["entries"][:20]


@pytest.mark.parametrize("manifest", [None, [], "manifest"])
def test_manifest_object_required(manifest):
    with pytest.raises(data.DataError) as exc:
        data.validate_manifest_identity(manifest, "a" * 64)
    assert str(exc.value) == "Manifest must be an object."


@pytest.mark.parametrize("fingerprint", ["X" * 64, "A" * 64])
def test_source_fingerprint_requires_lowercase_hex(fingerprint):
    with pytest.raises(data.DataError) as exc:
        data.validate_manifest_rights(
            {
                "source_sha256": fingerprint,
                "distribution": "local-only",
                "rights_reference": "Synthetic permission",
            }
        )
    assert str(exc.value) == "Missing source PDF SHA-256."


def test_source_fingerprint_accepts_all_lowercase_hex():
    assert (
        data.validate_manifest_rights(
            {
                "source_sha256": "0123456789abcdef" * 4,
                "distribution": "local-only",
                "rights_reference": "Synthetic permission",
            }
        )
        is None
    )


def test_inventory_group_requires_consistent_approval_and_explained_grouping():
    by_id = {"first": {"approved": True}, "second": {"approved": True}}
    with pytest.raises(data.DataError) as exc:
        data.validate_inventory_group(
            {"approved": False, "entry_ids": ["first"]}, by_id
        )
    assert str(exc.value) == "Inventory approval conflicts with entries."
    for explanation in (None, "", " "):
        with pytest.raises(data.DataError) as exc:
            data.validate_inventory_group(
                {
                    "approved": True,
                    "entry_ids": ["first", "second"],
                    "explanation": explanation,
                },
                by_id,
            )
        assert (
            str(exc.value) == "Explain grouping of multiple entries as one source word."
        )
    assert data.validate_inventory_group(
        {
            "approved": True,
            "entry_ids": ["first", "second"],
            "explanation": "Two senses of one source word.",
        },
        by_id,
    ) == ["first", "second"]


@pytest.mark.parametrize(
    "groups",
    [
        [{"approved": True, "entry_ids": ["first"]}],
        [
            {"approved": True, "entry_ids": ["first"]},
            {"approved": True, "entry_ids": ["first"]},
        ],
    ],
)
def test_inventory_must_cover_entries_exactly_once(groups):
    with pytest.raises(data.DataError) as exc:
        data.validate_inventory(
            {
                "inventory_reconciliation": "Synthetic reconciliation",
                "inventory_groups": groups,
            },
            {"first": {"approved": True}, "second": {"approved": False}},
        )
    assert str(exc.value) == "Inventory groups must cover every entry exactly once."


def test_inventory_totals_are_checked_after_coverage():
    with pytest.raises(data.DataError) as exc:
        data.validate_inventory(
            {
                "inventory_reconciliation": "Synthetic reconciliation",
                "inventory_groups": [{"approved": True, "entry_ids": ["first"]}],
            },
            {"first": {"approved": True}},
        )
    assert str(exc.value) == "Reconciled inventory differs from Issue 9 totals."


def test_page_ranges_include_first_and_last_positive_page():
    assert (
        data.validate_page_range({"dictionary_page_range": [2, 4]}, [2, 3, 4]) is None
    )
    with pytest.raises(data.DataError) as exc:
        data.validate_page_range({"dictionary_page_range": [0, 1]}, [0, 1])
    assert str(exc.value) == "Specify the complete dictionary PDF page range."


def test_alternatives_must_reference_approved_entries():
    good, bad = entry("good"), entry("bad", approved=False)
    bad["alternative_refs"] = [good["id"]]
    by_id = {e["id"]: e for e in (good, bad)}
    assert data.validate_alternative_refs([good, bad], by_id) is None
    bad["alternative_refs"] = [bad["id"]]
    with pytest.raises(data.DataError) as exc:
        data.validate_alternative_refs([good, bad], by_id)
    assert str(exc.value) == "synthetic-bad-n: invalid alternative entry references."


@pytest.mark.parametrize(
    "raw",
    [
        None,
        [],
        {},
        {"schema_version": 2, "terms": []},
        {"schema_version": 1, "terms": None},
        {"schema_version": 1, "terms": {}},
    ],
)
def test_glossary_shape_errors(raw, tmp_path):
    path = tmp_path / "terms.json"
    path.write_text(json.dumps(raw))
    with pytest.raises(data.DataError) as exc:
        data.load_glossary(path)
    assert str(exc.value) == "Expected glossary schema 1 with terms."


def test_glossary_object_and_short_form_collision(tmp_path):
    path = tmp_path / "terms.json"
    path.write_text('{"schema_version": 1, "terms": [null]}')
    with pytest.raises(data.DataError) as exc:
        data.load_glossary(path)
    assert str(exc.value) == "Glossary terms must be objects."
    term = {
        "term": "task queue",
        "meaning": "A queue",
        "kind": "TN",
        "category": 19,
        "domain": "tests",
        "approval_source": "fixture",
        "referent": "queue",
        "forms": ["task queue"],
        "short_forms": ["TQ"],
    }
    other = copy.deepcopy(term)
    other.update(term="another queue", forms=["another queue"], short_forms=["tq"])
    path.write_text(json.dumps({"schema_version": 1, "terms": [term, other]}))
    with pytest.raises(data.DataError) as exc:
        data.load_glossary(path)
    assert str(exc.value) == "Ambiguous duplicate glossary form: tq"


def test_minimal_term_accepts_omitted_optional_forms_and_verbatim(tmp_path):
    term = {
        "term": "task queue",
        "meaning": "A queue",
        "kind": "TN",
        "category": 19,
        "domain": "tests",
        "approval_source": "fixture",
        "referent": "queue",
        "forms": ["task queue"],
    }
    raw = {"schema_version": 1, "terms": [term]}
    path = tmp_path / "terms.json"
    path.write_text(json.dumps(raw))
    assert data.load_glossary(path) == raw
    assert "short_forms" not in term and "verbatim" not in term
    term["verbatim"] = True
    with pytest.raises(data.DataError) as exc:
        data.validate_glossary_term(term)
    assert str(exc.value) == (
        "Verbatim text requires quoted-material or documentation TN eligibility."
    )


def test_json_read_contract_requires_explicit_utf8(monkeypatch, tmp_path):
    path = tmp_path / "data.json"
    path.write_text('{"text": "2 µA"}', encoding="utf-8")
    original_open = Path.open
    calls = []

    def open_file(path, *args, **kwargs):
        assert kwargs.get("encoding") is not None
        assert codecs.lookup(kwargs["encoding"]).name == "utf-8"
        calls.append(path)
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", open_file)
    assert data.read_json(path) == {"text": "2 µA"}
    assert calls == [path]


def discrepancy_manifest(**changes):
    manifest = {
        "inventory_reconciliation": "Synthetic reconciliation",
        "inventory_groups": [{"approved": True, "entry_ids": ["first"]}],
        "inventory_discrepancy": {
            "declared": {"approved": 875, "nonapproved": 1274},
            "observed": {"approved": 1, "nonapproved": 0},
            "explanation": "Synthetic source discrepancy.",
        },
    }
    manifest["inventory_discrepancy"].update(changes)
    return manifest


def test_documented_inventory_discrepancy_is_accepted():
    data.validate_inventory(discrepancy_manifest(), {"first": {"approved": True}})


@pytest.mark.parametrize("changes", [
    {"observed": {"approved": 0, "nonapproved": 1}},
    {"declared": {"approved": 1, "nonapproved": 0}},
    {"explanation": " "},
    {"extra": "field"},
])
def test_inventory_discrepancy_must_match_observed_totals(changes):
    with pytest.raises(data.DataError) as exc:
        data.validate_inventory(discrepancy_manifest(**changes), {"first": {"approved": True}})
    assert str(exc.value) in {
        "Reconciled inventory differs from Issue 9 totals.",
        "Reviewed word inventory does not reconcile to Issue 9; correct candidates "
        "or document the observed source discrepancy.",
    }


def test_reconciled_inventory_rejects_recorded_discrepancy(simulated_verified_paths):
    dictionary_path, manifest_path = simulated_verified_paths
    manifest = json.loads(manifest_path.read_text())
    manifest["inventory_discrepancy"] = {"explanation": "Stale."}
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(data.DataError) as exc:
        data.Dictionary(dictionary_path).official_status(manifest_path)
    assert str(exc.value) == "Remove the inventory discrepancy: totals reconcile."
