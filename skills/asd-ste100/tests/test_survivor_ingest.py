import copy

import pytest
from conftest import entry
from test_ingest import candidate, reviewed_candidate, simulated_inventory_candidate
from test_ingest import extraction as extraction  # noqa: PLC0414

from ste100 import ingest
from ste100.data import DataError, digest


@pytest.mark.parametrize(
    "raw",
    [
        None,
        {},
        {"kind": "other", "edition": 9},
        {"kind": "extraction-candidate", "edition": 8},
    ],
)
def test_extraction_identity_errors(raw):
    with pytest.raises(DataError) as exc:
        ingest.validate_extraction_geometry(raw, [1, 2, 3], 0, 10, None)
    assert str(exc.value) == "Expected an Issue 9 extraction candidate."


@pytest.mark.parametrize("pages", [None, [], {}])
def test_extraction_needs_nonempty_page_list(pages):
    with pytest.raises(DataError) as exc:
        ingest.validate_extraction_geometry(
            {
                "kind": "extraction-candidate",
                "edition": 9,
                "pages": pages,
            },
            [1, 2, 3],
            0,
            10,
            None,
        )
    assert str(exc.value) == "Extraction needs pages."


def test_geometry_accepts_zero_top_and_page_bottom(extraction):
    draft = ingest.prepare(extraction, [160, 320, 480], 0, 792)
    assert len(draft["pages"]) == 2
    assert ingest.validate_columns([0.5, 2, 3], "bad") is None
    with pytest.raises(DataError) as exc:
        ingest.validate_columns([1, 2, 2], "Distinct boundaries required.")
    assert str(exc.value) == "Distinct boundaries required."


def test_even_page_geometry_error(extraction):
    with pytest.raises(DataError) as exc:
        ingest.prepare(extraction, [160, 320, 480], 60, 700, [160, 160, 480])
    assert str(exc.value) == "Specify three increasing even-page column boundaries."


def test_no_header_error(extraction):
    for page in extraction["pages"]:
        page["words"] = []
    with pytest.raises(DataError) as exc:
        candidate(extraction)
    assert (
        str(exc.value)
        == "No entry headers matched. Review geometry and wrapped entry headings."
    )


@pytest.mark.parametrize("page", [None, {}, {"pdf_page": True}, {"pdf_page": "1"}])
def test_page_identity_error(page):
    ids = set()
    with pytest.raises(DataError) as exc:
        ingest.validate_page(page, ids)
    assert str(exc.value) == "Extraction page IDs must be unique integers."
    assert ids == set()


def test_duplicate_page_identity_is_rejected(extraction):
    with pytest.raises(DataError) as exc:
        ingest.validate_page(extraction["pages"][0], {1})
    assert str(exc.value) == "Extraction page IDs must be unique integers."


def test_page_validation_records_actual_id(extraction):
    page_ids = set()
    ingest.validate_page(extraction["pages"][0], page_ids)
    assert page_ids == {1}
    ingest.validate_page(extraction["pages"][1], page_ids)
    assert page_ids == {1, 2}


def test_parenthetical_name_casing_uses_first_headword_part():
    draft = {"entries": [], "unassigned": []}
    lines = [
        {
            "pdf_page": 1,
            "top": 90,
            "columns": ["PRESS(pressure)(hydraulic) (n)", "", "", ""],
        }
    ]
    current = ingest.attach_entries(draft, lines, 1, None)
    assert current["suggested_headword"] == "PRESS(pressure)(hydraulic)"
    assert current["suggested_approved"] is True
    assert current["source_lines"] == lines


@pytest.mark.parametrize("numbers", [(1, 2), (1, 3)])
def test_assembly_contiguous_page_boundary_with_complete_inventory(numbers):
    draft, extraction = simulated_inventory_candidate(numbers)
    reviewed = reviewed_candidate(draft)
    if numbers == (1, 3):
        with pytest.raises(DataError) as exc:
            ingest.assemble(
                reviewed,
                draft,
                extraction,
                "Synthetic reviewer",
                "Local synthetic rights",
            )
        assert str(exc.value) == "Dictionary page review has gaps."
    else:
        dictionary, manifest = ingest.assemble(
            reviewed, draft, extraction, "Synthetic reviewer", "Local synthetic rights"
        )
        assert len(dictionary["entries"]) == 2149
        assert manifest["dictionary_page_range"] == [1, 2]
        assert manifest["verified_pages"] == [1, 2]


def test_wrapped_heading_gap_boundary_and_search_limit():
    def rows(parts):
        return [{"columns": [text, "", "", ""], "top": top} for text, top in parts]

    accepted = rows([("WRAPPED", 0), ("(adj)", 14)])
    match, end = ingest.wrapped_heading(accepted, "WRAPPED", 0, 1)
    assert match.groups() == ("WRAPPED", "adj")
    assert end == 2
    rejected = rows([("WRAPPED", 0), ("(adj)", 15)])
    assert ingest.wrapped_heading(rejected, "WRAPPED", 0, 1) == (None, 1)
    limited = rows([("WRAPPED", 0), ("FIRST", 10), ("SECOND", 20), ("(adj)", 30)])
    assert ingest.wrapped_heading(limited, "WRAPPED", 0, 1) == (None, 3)
    bare_pos = rows([("(adj)", 0), ("(n)", 10)])
    assert ingest.entry_heading(bare_pos, 0) == (None, 1)


@pytest.mark.parametrize(
    "reviewer,rights", [("", "rights"), ("reviewer", ""), ("", "")]
)
def test_assembly_requires_review_and_rights(extraction, reviewer, rights):
    draft = candidate(extraction)
    with pytest.raises(DataError) as exc:
        ingest.assemble(reviewed_candidate(draft), draft, extraction, reviewer, rights)
    assert str(exc.value) == "Identify reviewer and applicable local-use rights."


@pytest.mark.parametrize(
    "change,message",
    [
        ("candidate", "Original candidate was modified."),
        ("extraction", "Extraction was modified."),
        ("source", "Candidate source PDF hash differs from extraction."),
    ],
)
def test_binding_tampering_specific_errors(extraction, change, message):
    draft = candidate(extraction)
    review = reviewed_candidate(draft)
    if change == "candidate":
        draft["unassigned"].append({"changed": "line"})
    elif change == "extraction":
        extraction["pages"][0]["width"] += 1
    else:
        draft["source_sha256"] = "b" * 64
        draft["candidate_sha256"] = digest(
            {k: v for k, v in draft.items() if k != "candidate_sha256"}
        )
        review["candidate_sha256"] = draft["candidate_sha256"]
    with pytest.raises(DataError) as exc:
        ingest.validate_review_binding(review, draft, extraction)
    assert str(exc.value) == message


def test_binding_accepts_lowercase_hex_letters(extraction):
    extraction["source_sha256"] = "0123456789abcdef" * 4
    draft = candidate(extraction)
    assert ingest.validate_review_binding(
        reviewed_candidate(draft), draft, extraction
    ) == ("0123456789abcdef" * 4)


@pytest.mark.parametrize(
    "change,message",
    [
        ("missing-review", "Every original page needs a reviewed record."),
        ("missing-extraction", "Candidate page coverage differs from extraction."),
        ("altered-evidence", "Candidate page evidence differs from extraction."),
    ],
)
def test_reviewed_page_coverage_errors(extraction, change, message):
    draft = candidate(extraction)
    review = reviewed_candidate(draft)
    if change == "missing-review":
        review["pages"].pop()
    elif change == "missing-extraction":
        extraction.pop("pages")
    else:
        extraction["pages"][0]["width"] += 1
    with pytest.raises(DataError) as exc:
        ingest.reviewed_pages(review, draft, extraction)
    assert str(exc.value) == message


@pytest.mark.parametrize("page", [None, {}, {"pdf_page": True}, {"pdf_page": 3}])
def test_unknown_review_page_is_rejected(page):
    with pytest.raises(DataError) as exc:
        ingest.validate_review_page(page, {1: {}}, {})
    assert str(exc.value) == "Unknown review page."


@pytest.mark.parametrize(
    "field,value", [("decision", ""), ("printed_page", ""), ("evidence", "")]
)
def test_page_decision_requires_all_evidence(extraction, field, value):
    draft = candidate(extraction)
    page = reviewed_candidate(draft)["pages"][0]
    page[field] = value
    with pytest.raises(DataError) as exc:
        ingest.validate_review_page(
            page, {p["pdf_page"]: p for p in draft["pages"]}, {}
        )
    assert (
        str(exc.value)
        == "PDF page 1 needs verification and printed-page correspondence."
    )


def test_rejected_candidate_is_retained_as_evidence_and_does_not_stop_following_entries(
    extraction,
):
    draft = candidate(extraction)
    review = reviewed_candidate(draft)
    first = review["entries"][0]
    first.update(decision="not-an-entry", entry=None)
    pages = ingest.reviewed_pages(review, draft, extraction)
    canonical, groups, evidence = ingest.reviewed_entries(review, draft, pages)
    assert canonical == [item["entry"] for item in review["entries"][1:]]
    assert len(groups) == 2
    assert evidence == [
        {
            "candidate_id": item["candidate_id"],
            "decision": item["decision"],
            "evidence": item["evidence"],
        }
        for item in review["entries"]
    ]
    first["entry"] = entry("not allowed")
    with pytest.raises(DataError) as exc:
        ingest.reviewed_entries(review, draft, pages)
    assert str(exc.value) == "A rejected candidate must not supply an entry."


def test_every_entry_needs_review_and_ids_are_recorded(extraction):
    draft = candidate(extraction)
    review = reviewed_candidate(draft)
    review["entries"].pop()
    with pytest.raises(DataError) as exc:
        ingest.reviewed_entries(review, draft, {})
    assert (
        str(exc.value)
        == "Each original entry candidate needs an explicit reviewed record."
    )
    originals = {item["candidate_id"]: item for item in draft["entries"]}
    item = review["entries"][0]
    ids = set()
    identifier = ingest.validate_review_entry(item, originals, ids)
    assert ids == {identifier}
    item["source_lines"] = []
    with pytest.raises(DataError) as exc:
        ingest.validate_review_entry(item, originals, set())
    assert str(exc.value) == f"{identifier}: source lines must remain intact."


def test_entry_review_preserves_candidate_id_in_provenance_error(extraction):
    draft = candidate(extraction)
    review = reviewed_candidate(draft)
    pages = ingest.reviewed_pages(review, draft, extraction)
    item = review["entries"][0]
    item["entry"]["source"]["printed_page"] = "Incorrect page"
    with pytest.raises(DataError) as exc:
        ingest.reviewed_entries(review, draft, pages)
    assert str(exc.value) == (
        f"{item['candidate_id']}: printed-page provenance differs from page review."
    )


@pytest.mark.parametrize(
    "change,message",
    [
        ("source", "entry-id: entry must cite its retained source page."),
        ("printed", "entry-id: printed-page provenance differs from page review."),
        ("mixed", "A source word group has mixed approval."),
    ],
)
def test_reviewed_record_errors_identify_source(change, message):
    first = entry("first", source={"pdf_page": 1, "printed_page": "page-1"})
    item = {"entry": first, "source_lines": [{"pdf_page": 1}]}
    pages = {1: {"printed_page": "page-1"}, 2: {"printed_page": "page-2"}}
    if change == "source":
        item["source_lines"] = [{"pdf_page": 2}]
    elif change == "printed":
        first["source"]["printed_page"] = "wrong"
    else:
        item["entry"] = [
            first,
            entry("second", approved=False, source=copy.deepcopy(first["source"])),
        ]
    with pytest.raises(DataError) as exc:
        ingest.reviewed_records(item, "entry-id", pages)
    assert str(exc.value) == message


@pytest.mark.parametrize(
    "change,message",
    [
        ("unassigned", "Unassigned source lines must remain intact."),
        (
            "evidence",
            "Explain how unassigned/wrapped/header lines were reconciled, even when none exist.",
        ),
        (
            "inventory",
            "Reviewed word inventory does not reconcile to Issue 9; correct candidates "
            "or document the observed source discrepancy.",
        ),
    ],
)
def test_review_inventory_errors(change, message):
    original = {"unassigned": []}
    review = {"unassigned": [], "unassigned_evidence": "Reviewed all headers."}
    if change == "unassigned":
        review["unassigned"] = ["changed"]
    elif change == "evidence":
        review["unassigned_evidence"] = ""
    with pytest.raises(DataError) as exc:
        ingest.validate_review_inventory(review, original, [])
    assert str(exc.value) == message
