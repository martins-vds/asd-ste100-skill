import csv
import importlib.util
import json

import pytest

from ste100.data import DataError, Dictionary, digest
from ste100.drafts import audit, enrich, lookup, validate_packet
from ste100.ingest import prepare


def word(text, x, y):
    return {"text": text, "x0": x, "x1": x + 10, "top": y, "bottom": y + 10}


@pytest.fixture
def source():
    # Original synthetic prose and form names, never ASD dictionary fixtures.
    rows = [
        (100, ["WALK (v),", "1. To move on foot", "WALK TO THE PANEL.", ""]),
        (112, ["WALKS,", "", "", ""]),
        (124, ["WALKED,", "2. To move at a slow pace", "", ""]),
        (136, ["WALKED", "Use only in this context.", "", ""]),
        (148, ["No other verb forms.", "", "", ""]),
        (180, ["BROADER", "Not narrow", "USE A BROADER ROAD.", ""]),
        (192, ["(adj)", "", "", ""]),
        (204, ["(BROADEST)", "Do not use for a number.", "", ""]),
        (240, ["MATT (or MATTE) (adj)", "Not glossy", "", ""]),
        (280, ["according to (prep)", "REFER (v)", "REFER TO THE LABEL.", "According to the label."]),
        (292, ["", "Technical item (TN)", "", ""]),
        (304, ["", "You can use: AS SHOWN", "", ""]),
        (340, ["GROUP (n)", "Related items", "", ""]),
    ]
    extraction = {
        "schema_version": 1, "edition": 9, "kind": "extraction-candidate",
        "source_sha256": "a" * 64,
        "pages": [{
            "pdf_page": 1, "width": 612, "height": 792,
            "text": "Synthetic dictionary\nPage 2-1-A1",
            "words": [word(text, x, y) for y, cells in rows
                      for x, text in zip([20, 180, 340, 490], cells) if text],
        }, {
            "pdf_page": 2, "width": 612, "height": 792,
            "text": "Page 2-1-A2",
            "words": [word("Continuation of the group definition", 180, 70)],
        }],
    }
    candidate = prepare(extraction, [160, 320, 480], 60, 700)
    return candidate, extraction


def test_all_fields_and_source_preserved(source):
    candidate, extraction = source
    packet = enrich(candidate, extraction)
    assert validate_packet(packet) == packet
    walk = lookup(packet, "walk")[0]
    assert walk["forms"] == ["WALK", "WALKS", "WALKED"]
    assert walk["senses"] == ["1. To move on foot", "2. To move at a slow pace"]
    assert "No other verb forms." in walk["notes"]
    assert "Use only in this context." in walk["restrictions"]
    assert walk["approved_examples"] == "WALK TO THE PANEL."
    assert walk["review"]["entry"] is None
    assert walk["field_state"] == "extracted-unverified"
    broader = lookup(packet, "BROADEST")[0]
    assert broader["headword"] == "BROADER"
    assert broader["forms"] == ["BROADER", "BROADEST"]
    assert lookup(packet, "MATTE")[0]["forms"] == ["MATT", "MATTE"]
    according = lookup(packet, "according to")[0]
    assert according["senses"] == []
    assert "REFER (v)" in according["alternatives"]
    assert "Technical item (TN)" in according["alternatives_source"]
    assert "AS SHOWN" in according["notes"][0]
    assert according["nonapproved_examples"] == "According to the label."
    group = lookup(packet, "group")[0]
    assert group["source"]["pdf_pages"] == [1, 2]
    assert group["source"]["printed_pages"] == ["2-1-A1", "2-1-A2"]
    assert "Continuation" in group["senses"][0]
    assert any("plural" in issue for issue in group["issues"])
    assert packet["verification"] == "unreviewed"


def test_full_audit_counts_but_never_grants_compliance(source):
    candidate, extraction = source
    report = audit(enrich(candidate, extraction), candidate, extraction)
    assert report["engineering_status"] == "passed"
    assert report["compliance_status"] == "manual-source-validation-pending"
    assert report["entries"] == 5 and report["raw_column_cells_checked"] == 20
    assert report["observed_pos_rows"] == {"approved": 4, "nonapproved": 1}
    assert report["inventory_delta"] == {"approved": 4 - 875, "nonapproved": 1 - 1274}
    assert report["missing_fields"] == {
        "empty_meanings": [], "empty_alternatives_source": [], "unrecognized_printed_pages": [],
        "unmatched_pos_markers": [],
        "lookup_failures": [],
    }
    assert report["independent_first_column_pos_markers"] == 5
    assert report["pos_marker_to_entry_delta"] == 0


@pytest.mark.parametrize("change", ["candidate", "extraction", "source", "source-lines"])
def test_changed_source_is_rejected(source, change):
    candidate, extraction = source
    if change == "candidate":
        candidate["entries"][0]["suggested_headword"] = "OTHER"
    elif change == "extraction":
        extraction["pages"][0]["text"] = "Modified"
    elif change == "source":
        candidate["source_sha256"] = "b" * 64
    else:
        candidate["entries"][0]["source_lines"][0]["columns"][0] = "OTHER (v)"
    with pytest.raises(DataError):
        enrich(candidate, extraction)


@pytest.mark.parametrize("change", ["field", "review", "approval", "raw-column"])
def test_field_packet_cannot_claim_review_or_lose_raw_source(source, change):
    candidate, extraction = source
    packet = enrich(candidate, extraction)
    if change == "field":
        packet["entries"][0]["forms"] = ["FAKE"]
    elif change == "review":
        packet["entries"][0]["review"]["decision"] = "verified"
    elif change == "approval":
        packet["verification"] = "reviewed"
    else:
        packet["entries"][0]["raw_columns"][1] = "Discarded definition"
    if change != "field":
        packet["draft_sha256"] = digest({k: v for k, v in packet.items() if k != "draft_sha256"})
    with pytest.raises(DataError):
        validate_packet(packet)


def test_audit_rejects_rehashed_semantic_changes(source):
    candidate, extraction = source
    packet = enrich(candidate, extraction)
    packet["entries"][0]["forms"] = ["WALK", "FAKE"]
    packet["draft_sha256"] = digest({k: v for k, v in packet.items() if k != "draft_sha256"})
    with pytest.raises(DataError, match="reproducible"):
        audit(packet, candidate, extraction)


def test_missing_fields_are_failures_not_success_defaults(source):
    candidate, extraction = source
    extraction["pages"][0]["words"] = [
        word for word in extraction["pages"][0]["words"]
        if not (word["x0"] == 180 and word["top"] < 180)
    ]
    candidate = prepare(extraction, [160, 320, 480], 60, 700)
    packet = enrich(candidate, extraction)
    report = audit(packet, candidate, extraction)
    assert report["engineering_status"] == "needs-correction"
    assert report["missing_fields"]["empty_meanings"] == [candidate["entries"][0]["candidate_id"]]


def test_help_is_a_meaning_not_a_help_note(source):
    _, extraction = source
    for word in extraction["pages"][0]["words"]:
        if word["text"] == "Related items":
            word["text"] = "Help that is given"
    candidate = prepare(extraction, [160, 320, 480], 60, 700)
    packet = enrich(candidate, extraction)
    assert lookup(packet, "group")[0]["senses"][0].startswith("Help that is given")
    assert audit(packet, candidate, extraction)["engineering_status"] == "passed"


def test_form_line_breaks_are_not_merged_when_commas_are_missing(source):
    _, extraction = source
    for word in extraction["pages"][0]["words"]:
        if word["text"] in ("WALKS,", "WALKED,"):
            word["text"] = word["text"].rstrip(",")
    packet = enrich(prepare(extraction, [160, 320, 480], 60, 700), extraction)
    assert lookup(packet, "walk")[0]["forms"] == ["WALK", "WALKS", "WALKED"]
    assert not lookup(packet, "WALKS WALKED")


def test_nonapproved_prefix_is_a_separate_record_not_previous_entry_notes(source):
    _, extraction = source
    extraction["pages"][0]["words"].extend([
        word("re-", 20, 380), word("(prefix)", 80, 380),
        word("Use a separate word for the action.", 180, 381),
    ])
    candidate = prepare(extraction, [160, 320, 480], 60, 700)
    packet = enrich(candidate, extraction)
    prefix = lookup(packet, "re-")[0]
    assert prefix["pos"] == "prefix" and not prefix["approval_guess"]
    assert prefix["alternatives_source"] == "Use a separate word for the action. Continuation of the group definition"
    assert "re-" not in lookup(packet, "group")[0]["raw_columns"][0]
    assert audit(packet, candidate, extraction)["independent_first_column_pos_markers"] == 6


def test_dictionary_prefix_guidance_cannot_be_approved():
    from ste100.data import validate_dictionary
    from conftest import entry

    record = entry("re-", "n", False)
    record["pos"] = "prefix"
    validate_dictionary({"schema_version": 1, "edition": 9, "entries": [record]})
    record["approved"] = True
    with pytest.raises(DataError, match="prefix"):
        validate_dictionary({"schema_version": 1, "edition": 9, "entries": [record]})


@pytest.mark.parametrize(
    ("example", "expected", "issue"),
    [
        ("TURN COUNTERCLOCKWISE.", "COUNTERCLOCKWISE", "example spelling"),
        ("TURN COUNTERCLOCK-WISE.", "COUNTERCLOCK-WISE", "example spelling"),
        ("TURN THE ITEM.", "COUNTERCLOCK-WISE", "ambiguous"),
    ],
)
def test_wrapped_headword_hyphenation_is_source_linked(source, example, expected, issue):
    _, extraction = source
    extraction["pages"] = [{
        "pdf_page": 1, "width": 612, "height": 792, "text": "Page 2-1-A1",
        "words": [
            word("COUNTERCLOCK-", 20, 100), word("In the opposite direction", 180, 101),
            word("WISE", 20, 112), word("(adv)", 90, 112), word(example, 340, 101),
        ],
    }]
    packet = enrich(prepare(extraction, [160, 320, 480], 60, 700), extraction)
    entry = packet["entries"][0]
    assert entry["headword"] == expected and entry["forms"] == [expected]
    assert any(issue in text for text in entry["issues"])
    assert entry["raw_columns"][0] == "COUNTERCLOCK-\nWISE (adv)"


def test_drafts_cannot_load_as_an_official_dictionary(source, tmp_path):
    candidate, extraction = source
    path = tmp_path / "draft.json"
    path.write_text(json.dumps(enrich(candidate, extraction)))
    with pytest.raises(DataError):
        Dictionary(path)


@pytest.fixture
def importer():
    spec = importlib.util.spec_from_file_location("scripts.import-dictionary", "scripts/import-dictionary.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_fields_exports_every_entry_and_multiline_review_csv(source, importer, tmp_path):
    candidate, extraction = source
    root = tmp_path / ".ste100"
    root.mkdir()
    candidate_path, extraction_path = root / "candidate.json", root / "extraction.json"
    candidate_path.write_text(json.dumps(candidate))
    extraction_path.write_text(json.dumps(extraction))
    target = root / "fields"
    result = importer.fields(candidate_path, extraction_path, target)
    assert result["entries"] == 5
    packet = json.loads((target / "field-drafts.json").read_text())
    with (target / "review.csv").open(newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 5
    assert rows[0]["word_column"] == packet["entries"][0]["raw_columns"][0]
    assert json.loads(rows[0]["forms"]) == ["WALK", "WALKS", "WALKED"]
    assert all(row["manual_decision"] == row["manual_evidence"] == "" for row in rows)
    assert importer.main(["inspect", str(target / "field-drafts.json"), "walk"]) == 0
    assert importer.main(["inspect", str(target / "field-drafts.json"), "missing"]) == 4
    assert importer.main(["audit", str(target / "field-drafts.json"),
                          "--candidate", str(candidate_path), "--extraction", str(extraction_path)]) == 0
    with pytest.raises(DataError, match="exists"):
        importer.fields(candidate_path, extraction_path, target)
    assert importer.main(["fields", str(candidate_path), "--extraction", str(extraction_path),
                          "--output", str(tmp_path / "public")]) == 3


def test_inspect_rejects_blank_query(source):
    with pytest.raises(DataError):
        lookup(enrich(*source), " ")


def test_export_cleanup_removes_only_files_created_by_this_run(source, importer, tmp_path, monkeypatch):
    candidate, extraction = source
    root = tmp_path / ".ste100"
    root.mkdir()
    candidate_path, extraction_path = root / "candidate.json", root / "extraction.json"
    candidate_path.write_text(json.dumps(candidate))
    extraction_path.write_text(json.dumps(extraction))
    target = root / "fields"
    original = importer.write_new

    def conflicting_write(path, value, created=None):
        if path.name == "audit.json":
            path.write_text("Concurrent content, not created by this export")
        return original(path, value, created)

    monkeypatch.setattr(importer, "write_new", conflicting_write)
    with pytest.raises(FileExistsError):
        importer.fields(candidate_path, extraction_path, target)
    assert (target / "audit.json").read_text() == "Concurrent content, not created by this export"
    assert not (target / "field-drafts.json").exists()


def test_export_cleans_partial_csv_on_write_failure(source, importer, tmp_path, monkeypatch):
    candidate, extraction = source
    root = tmp_path / ".ste100"
    root.mkdir()
    candidate_path, extraction_path = root / "candidate.json", root / "extraction.json"
    candidate_path.write_text(json.dumps(candidate))
    extraction_path.write_text(json.dumps(extraction))
    target = root / "fields"

    def fail_writer(*args, **kwargs):
        raise OSError("Simulated full disk")

    monkeypatch.setattr(importer.csv, "DictWriter", fail_writer)
    with pytest.raises(OSError, match="full disk"):
        importer.fields(candidate_path, extraction_path, target)
    assert not target.exists()
