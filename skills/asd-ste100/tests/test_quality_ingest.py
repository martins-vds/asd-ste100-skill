import copy

import pytest

from ste100.data import DataError, digest
from ste100.ingest import prepare, validate_review_binding, validate_review_entry, validate_review_page
from test_ingest import extraction, candidate, reviewed_candidate


def test_complete_synthetic_candidate_contract(extraction):
    packet = candidate(extraction)
    # Locks all source rows and candidate metadata, not merely its self-computed checksum.
    assert digest(packet) == "7d2204d9fc5e2e2c42d1436eeba7aa3cd51836c42c277738f77463170221cc18"
    assert packet["geometry"] == {"columns": [160, 320, 480], "body_top": 60, "body_bottom": 700}
    assert [p["pdf_page"] for p in packet["pages"]] == [1, 2]
    assert packet["entries"][1]["source_lines"][-1]["columns"] == ["", "continued", "", ""]
    assert packet["unassigned"][0]["columns"] == ["PREFIX", "", "", ""]


@pytest.mark.parametrize("columns", [[0, 320, 480], [160, float("inf"), 480], [160, 320]])
def test_column_errors_are_explicit(extraction, columns):
    with pytest.raises(DataError) as exc:
        prepare(extraction, columns, 60, 700)
    assert str(exc.value) == "Specify three increasing column boundaries."


@pytest.mark.parametrize("top,bottom", [(float("nan"), 700), (60, float("inf")), (-1, 700), (700, 700)])
def test_body_errors_are_explicit(extraction, top, bottom):
    with pytest.raises(DataError) as exc:
        prepare(extraction, [160, 320, 480], top, bottom)
    assert str(exc.value) == "Invalid body boundaries."


@pytest.mark.parametrize("field,value", [("width", "612"), ("height", float("nan"))])
def test_page_dimensions_must_be_finite_numbers(extraction, field, value):
    extraction["pages"][0][field] = value
    with pytest.raises(DataError) as exc:
        candidate(extraction)
    assert str(exc.value) == "Page dimensions must be finite numbers."


def test_geometry_and_missing_words_errors(extraction):
    extraction["pages"][0]["width"] = 480
    with pytest.raises(DataError) as exc:
        candidate(extraction)
    assert str(exc.value) == "Geometry lies outside an extracted page."
    extraction["pages"][0]["width"] = 612
    extraction["pages"][0]["words"] = None
    with pytest.raises(DataError) as exc:
        candidate(extraction)
    assert str(exc.value) == "Page needs positioned words."


@pytest.mark.parametrize("field,value", [
    ("text", ""), ("x0", None), ("x1", float("inf")), ("top", "70"), ("bottom", float("nan")),
])
def test_malformed_words_do_not_create_successful_empty_data(extraction, field, value):
    extraction["pages"][0]["words"][0][field] = value
    with pytest.raises(DataError) as exc:
        candidate(extraction)
    assert str(exc.value) == "Malformed positioned word."


def test_row_tolerance_and_body_bounds(extraction):
    words = extraction["pages"][0]["words"]
    words.extend([
        {"text": "inside", "x0": 180, "x1": 210, "top": 60, "bottom": 70},
        {"text": "excluded", "x0": 180, "x1": 220, "top": 700, "bottom": 710},
        {"text": "same-row", "x0": 180, "x1": 240, "top": 102, "bottom": 112},
        {"text": "next-row", "x0": 180, "x1": 240, "top": 102.1, "bottom": 112.1},
    ])
    packet = candidate(extraction)
    rows = packet["entries"][0]["source_lines"]
    assert rows[0]["columns"][1] == "First same-row sense"
    assert rows[1]["columns"][1] == "next-row"
    all_rows = packet["unassigned"] + [line for e in packet["entries"] for line in e["source_lines"]]
    assert any("inside" in row["columns"][1] for row in all_rows)
    assert all("excluded" not in row["columns"][1] for row in all_rows)


@pytest.mark.parametrize("change,message", [
    ("kind", "Expected reviewed candidate packet."),
    ("candidate-hash", "Review and original candidate hashes differ."),
    ("source-hash", "Missing source PDF hash."),
    ("geometry", "Do not change geometry inside a review. Prepare a new candidate."),
])
def test_review_binding_errors_preserve_reason(extraction, change, message):
    draft = candidate(extraction)
    review = reviewed_candidate(draft)
    if change == "kind":
        review["kind"] = "different"
    elif change == "candidate-hash":
        review["candidate_sha256"] = "b" * 64
    elif change == "source-hash":
        extraction["source_sha256"] = "invalid"
        draft = candidate(extraction)
        review = reviewed_candidate(draft)
    else:
        review["geometry"] = {}
    with pytest.raises(DataError) as exc:
        validate_review_binding(review, draft, extraction)
    assert str(exc.value) == message


def test_page_review_duplicate_and_evidence_errors(extraction):
    draft = candidate(extraction)
    original = {p["pdf_page"]: p for p in draft["pages"]}
    page = reviewed_candidate(draft)["pages"][0]
    with pytest.raises(DataError) as exc:
        validate_review_page(page, original, {1: page})
    assert str(exc.value) == "Duplicate page review."
    page["extraction_page_sha256"] = "changed"
    with pytest.raises(DataError) as exc:
        validate_review_page(page, original, {})
    assert str(exc.value) == "Reviewed page evidence was changed."


def test_review_entry_duplicate_and_required_evidence(extraction):
    draft = candidate(extraction)
    original = {e["candidate_id"]: e for e in draft["entries"]}
    item = reviewed_candidate(draft)["entries"][0]
    with pytest.raises(DataError) as exc:
        validate_review_entry(item, original, {item["candidate_id"]})
    assert str(exc.value) == "Unknown or duplicate entry candidate."
    for key in ("decision", "evidence"):
        broken = copy.deepcopy(item)
        broken[key] = ""
        with pytest.raises(DataError) as exc:
            validate_review_entry(broken, original, set())
        assert str(exc.value) == f"{item['candidate_id']}: explicit decision and evidence required."
