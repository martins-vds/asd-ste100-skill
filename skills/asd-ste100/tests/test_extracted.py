"""Whole-source engineering tests for private PDF drafts; no manual approval required."""

import csv
import hashlib
import os
from pathlib import Path
import re

import pytest

from ste100.data import DataError, Dictionary, read_json
from ste100.drafts import DraftIndex, audit, enrich


pytestmark = pytest.mark.extracted


@pytest.fixture(scope="module")
def private_source():
    names = ("STE100_SOURCE_PDF", "STE100_EXTRACTION", "STE100_CANDIDATE", "STE100_FIELD_DRAFTS")
    paths = {name: os.environ.get(name) for name in names}
    assert all(paths.values()), f"Private extraction test needs: {', '.join(names)}"
    return (
        Path(paths["STE100_SOURCE_PDF"]),
        read_json(paths["STE100_EXTRACTION"]),
        read_json(paths["STE100_CANDIDATE"]),
        read_json(paths["STE100_FIELD_DRAFTS"]),
        Path(paths["STE100_FIELD_DRAFTS"]).parent,
    )


def test_actual_pdf_hash_and_every_dictionary_page(private_source):
    source, extraction, candidate, packet, _ = private_source
    assert hashlib.sha256(source.read_bytes()).hexdigest() == extraction["source_sha256"]
    assert extraction["source_sha256"] == candidate["source_sha256"] == packet["source_sha256"]
    numbers = [p["pdf_page"] for p in extraction["pages"]]
    assert numbers == list(range(149, 435))
    assert len(packet["pages"]) == 286
    assert all(p["printed_page"] for p in packet["pages"])


def test_every_entry_field_reproduces_and_has_independent_pos_evidence(private_source):
    _, extraction, candidate, packet, _ = private_source
    report = audit(packet, candidate, extraction)
    assert packet == enrich(candidate, extraction)
    assert report["engineering_status"] == "passed", report["missing_fields"]
    assert all(not failures for failures in report["missing_fields"].values())
    assert report["independent_first_column_pos_markers"] == len(packet["entries"])
    assert report["pos_marker_to_entry_delta"] == 0
    assert report["compliance_status"] == "manual-source-validation-pending"


def test_every_form_and_field_is_traceable_to_actual_text(private_source):
    _, _, _, packet, _ = private_source
    for entry in packet["entries"]:
        # Support either explicitly hyphenated wrapping or a source-attested joined spelling.
        raw = "\n".join(entry["raw_columns"])
        source_spellings = [
            re.sub(r"\s+", " ", raw).casefold(),
            re.sub(r"\s+", " ", re.sub(r"-\s*\n\s*", "", raw)).casefold(),
            re.sub(r"\s+", " ", re.sub(r"-\s*\n\s*", "-", raw)).casefold(),
        ]
        for form in entry["forms"]:
            assert any(form.casefold() in text for text in source_spellings), (entry["id"], form)
        meaning_column = " ".join(entry["raw_columns"][1].split())
        if entry["approval_guess"]:
            assert entry["senses"], entry["id"]
            for sense in entry["senses"]:
                assert sense in meaning_column, (entry["id"], sense)
        else:
            assert entry["alternatives_source"] == meaning_column, entry["id"]
            for alternative in entry["alternatives"]:
                assert alternative in meaning_column, (entry["id"], alternative)
        assert entry["approved_examples"] == entry["raw_columns"][2]
        assert entry["nonapproved_examples"] == entry["raw_columns"][3]
        assert entry["review"] == {"decision": "", "evidence": "", "entry": None}


def test_lookup_every_headword_and_form_with_all_pos_preserved(private_source):
    _, _, _, packet, _ = private_source
    index = DraftIndex(packet)
    for entry in packet["entries"]:
        for query in (entry["headword"], entry["headword_display"], *entry["forms"]):
            matches = index.lookup(query.swapcase())
            assert any(match["id"] == entry["id"] for match in matches), (entry["id"], query)
    assert not index.lookup("__synthetic_no_match__")


def test_full_review_csv_matches_every_json_entry(private_source):
    _, _, _, packet, folder = private_source
    with (folder / "review.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == len(packet["entries"])
    by_id = {row["candidate_id"]: row for row in rows}
    assert len(by_id) == len(rows)
    import json
    for entry in packet["entries"]:
        row = by_id[entry["id"]]
        assert json.loads(row["forms"]) == entry["forms"]
        assert json.loads(row["senses"]) == entry["senses"]
        assert json.loads(row["restrictions"]) == entry["restrictions"]
        assert json.loads(row["notes"]) == entry["notes"]
        assert json.loads(row["alternatives"]) == entry["alternatives"]
        assert row["alternatives_source"] == entry["alternatives_source"]
        assert row["word_column"] == entry["raw_columns"][0]
        assert row["meaning_column"] == entry["raw_columns"][1]
        assert row["approved_examples"] == entry["approved_examples"]
        assert row["nonapproved_examples"] == entry["nonapproved_examples"]
        assert row["manual_decision"] == row["manual_evidence"] == row["manual_corrections"] == ""


def test_unreviewed_packet_does_not_bypass_dictionary_gate(private_source):
    _, _, _, packet, folder = private_source
    assert packet["verification"] == "unreviewed"
    with pytest.raises(DataError):
        Dictionary(folder / "field-drafts.json")
