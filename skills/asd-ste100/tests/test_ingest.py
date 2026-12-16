import copy
import json

import pytest

from ste100.data import DataError, Dictionary, digest
from ste100.ingest import assemble, prepare
from conftest import entry


def word(text, x, y):
    return {"text": text, "x0": x, "x1": x + 20, "top": y, "bottom": y + 10}


@pytest.fixture
def extraction():
    return {
        "kind": "extraction-candidate", "edition": 9, "source_sha256": "0" * 64,
        "pages": [
            {"pdf_page": 1, "width": 612, "height": 792, "words": [
                word("PREFIX", 20, 70),
                word("EXAMPLE", 20, 100), word("(n)", 80, 100),
                word("First", 180, 100), word("sense", 220, 100),
                word("Example", 340, 100), word("contrast", 490, 100),
                word("Further", 180, 112), word("explanation", 240, 112),
                word("testverb", 20, 130), word("(v)", 80, 130),
                word("REPLACE", 180, 130),
                word("HEADER", 20, 20),
            ]},
            {"pdf_page": 2, "width": 612, "height": 792, "words": [
                word("continued", 180, 70),
                word("LAST", 20, 100), word("(adj)", 80, 100),
                word("Last", 180, 100), word("sense", 220, 100),
            ]},
        ],
    }


def candidate(extraction):
    return prepare(extraction, [160, 320, 480], 60, 700)


def reviewed_candidate(draft):
    reviewed = copy.deepcopy(draft)
    for page in reviewed["pages"]:
        page.update(decision="verified", printed_page=f"synthetic-{page['pdf_page']}",
                    evidence="Synthetic page comparison.")
    for index, item in enumerate(reviewed["entries"]):
        approved = item["suggested_approved"]
        item["entry"] = entry(item["suggested_headword"], item["suggested_pos"], approved)
        item["entry"]["source"] = {
            "pdf_page": item["source_lines"][0]["pdf_page"],
            "printed_page": f"synthetic-{item['source_lines'][0]['pdf_page']}",
        }
        item.update(decision="verified", evidence="Synthetic source comparison.")
    reviewed["unassigned_evidence"] = "Synthetic prefix reviewed as non-entry text."
    return reviewed


def test_prepare_retains_columns_and_page_continuations(extraction):
    draft = candidate(extraction)
    assert [e["suggested_headword"] for e in draft["entries"]] == ["EXAMPLE", "testverb", "LAST"]
    assert [e["suggested_approved"] for e in draft["entries"]] == [True, False, True]
    assert draft["entries"][0]["source_lines"][0]["columns"] == [
        "EXAMPLE (n)", "First sense", "Example", "contrast",
    ]
    assert draft["entries"][1]["source_lines"][-1]["pdf_page"] == 2
    assert draft["unassigned"][0]["columns"][0] == "PREFIX"
    assert all(e["entry"] is None and e["decision"] == "" for e in draft["entries"])


def test_assemble_refuses_unreviewed_pages(extraction):
    draft = candidate(extraction)
    with pytest.raises(DataError, match="page 1"):
        assemble(draft, draft, extraction, "Test reviewer", "Local synthetic rights")


def test_assemble_refuses_tiny_inventory(extraction):
    draft = candidate(extraction)
    with pytest.raises(DataError, match="inventory"):
        assemble(reviewed_candidate(draft), draft, extraction, "Test reviewer", "Local synthetic rights")


def test_assemble_records_documented_inventory_discrepancy(extraction, tmp_path):
    draft = candidate(extraction)
    reviewed = reviewed_candidate(draft)
    reviewed["inventory_discrepancy_evidence"] = "Source rows differ from declared totals."
    dictionary, manifest = assemble(reviewed, draft, extraction, "Test reviewer", "Rights")
    approved = sum(e["approved"] for e in dictionary["entries"])
    assert manifest["inventory_discrepancy"] == {
        "declared": {"approved": 875, "nonapproved": 1274},
        "observed": {"approved": approved, "nonapproved": len(dictionary["entries"]) - approved},
        "explanation": "Source rows differ from declared totals.",
    }
    assert manifest["source_inventory"] == {"approved": 875, "nonapproved": 1274}
    paths = []
    for name, value in (("dictionary.json", dictionary), ("manifest.json", manifest)):
        paths.append(tmp_path / name)
        paths[-1].write_text(json.dumps(value))
    assert Dictionary(paths[0]).official_status(paths[1]) == manifest


def test_assemble_rejects_discrepancy_evidence_for_reconciled_inventory():
    draft, extraction = simulated_inventory_candidate()
    reviewed = reviewed_candidate(draft)
    reviewed["inventory_discrepancy_evidence"] = "Stale explanation."
    with pytest.raises(DataError) as exc:
        assemble(reviewed, draft, extraction, "Simulated reviewer", "Simulated rights")
    assert str(exc.value) == "Remove the inventory discrepancy evidence: totals reconcile."


@pytest.mark.parametrize("distribution,error", [
    ("authorized", None),
    ("public", "Declare local-only or authorized distribution."),
])
def test_assemble_distribution_requires_explicit_attestation(distribution, error):
    draft, extraction = simulated_inventory_candidate()
    reviewed = reviewed_candidate(draft)
    if error:
        with pytest.raises(DataError) as exc:
            assemble(reviewed, draft, extraction, "Reviewer", "Rights", distribution)
        assert str(exc.value) == error
        return
    _, manifest = assemble(reviewed, draft, extraction, "Reviewer", "Written permission", distribution)
    assert manifest["distribution"] == "authorized"
    assert manifest["rights_reference"] == "Written permission"
    assert "inventory_discrepancy" not in manifest


@pytest.mark.parametrize("defect", ["source", "geometry", "lines", "page", "blank-review"])
def test_review_cannot_silently_change_source_evidence(extraction, defect):
    draft = candidate(extraction)
    reviewed = reviewed_candidate(draft)
    if defect == "source":
        extraction["pages"][0]["width"] = 613
    elif defect == "geometry":
        reviewed["geometry"]["body_top"] = 20
    elif defect == "lines":
        reviewed["entries"][0]["source_lines"][0]["columns"][0] = "Changed"
    elif defect == "page":
        reviewed["pages"][0]["extraction_page_sha256"] = "changed"
    else:
        reviewed["entries"][0]["evidence"] = ""
    with pytest.raises(DataError):
        assemble(reviewed, draft, extraction, "Test reviewer", "Local synthetic rights")


@pytest.mark.parametrize("geometry", [([160, 160, 480], 60, 700),
                                     ([160, 320, 680], 60, 700),
                                     ([160, 320, 480], 700, 60)])
def test_bad_geometry_fails(extraction, geometry):
    with pytest.raises(DataError):
        prepare(extraction, *geometry)


def test_empty_headers_fail_instead_of_empty_dictionary(extraction):
    extraction["pages"][0]["words"] = [word("Without", 20, 100)]
    extraction["pages"][1]["words"] = []
    with pytest.raises(DataError, match="headers"):
        candidate(extraction)


def test_prepare_handles_wrapped_headers_without_losing_source(extraction):
    extraction["pages"] = [{
        "pdf_page": 1, "width": 612, "height": 792, "words": [
            word("WRAPPED", 20, 100), word("Definition", 180, 101),
            word("(adj)", 20, 112), word("continued", 180, 113),
            word("in", 20, 150), word("a", 45, 150), word("phrase", 65, 150),
            word("(prep)", 20, 162), word("Meaning", 180, 163),
        ],
    }]
    draft = candidate(extraction)
    assert [e["suggested_headword"] for e in draft["entries"]] == ["WRAPPED", "in a phrase"]
    assert [e["suggested_pos"] for e in draft["entries"]] == ["adj", "prep"]
    assert len(draft["entries"][0]["source_lines"]) == 2
    assert draft["entries"][0]["source_lines"][0]["columns"][1] == "Definition"
    assert draft["entries"][1]["source_lines"][1]["columns"][0] == "(prep)"


def test_prepare_does_not_join_across_gaps_or_pages(extraction):
    extraction["pages"][0]["words"].extend([
        word("NOTE", 20, 160), word("(adj)", 20, 200),
        word("TRAILING", 20, 220),
    ])
    extraction["pages"][1]["words"].insert(0, word("(adv)", 20, 70))
    assert len(candidate(extraction)["entries"]) == 3


def test_prepare_uses_explicit_mirrored_page_geometry(extraction):
    extraction["pages"][1]["words"] = [
        word("MIRRORED", 20, 100), word("(n)", 80, 100),
        word("Meaning", 140, 101), word("Example", 290, 101), word("Contrast", 440, 101),
    ]
    draft = prepare(extraction, [160, 320, 480], 60, 700,
                    even_page_columns=[130, 280, 430])
    assert draft["entries"][-1]["suggested_headword"] == "MIRRORED"
    assert draft["entries"][-1]["source_lines"][0]["columns"] == [
        "MIRRORED (n)", "Meaning", "Example", "Contrast",
    ]
    assert draft["geometry"]["even_page_columns"] == [130, 280, 430]


def test_parenthetical_variant_does_not_override_headword_case(extraction):
    extraction["pages"] = [{
        "pdf_page": 1, "width": 612, "height": 792, "words": [
            word("MATT", 20, 100), word("(or", 60, 100), word("MATTE)", 90, 100),
            word("(adj)", 20, 112), word("Not glossy", 180, 100),
        ],
    }]
    entry = candidate(extraction)["entries"][0]
    assert entry["suggested_headword"] == "MATT (or MATTE)"
    assert entry["suggested_approved"]


@pytest.mark.parametrize("columns", [[130, 130, 430], [130, 280, 700]])
def test_invalid_even_page_geometry_fails(extraction, columns):
    with pytest.raises(DataError):
        prepare(extraction, [160, 320, 480], 60, 700, even_page_columns=columns)


def simulated_inventory_candidate(numbers=(1,)):
    words = []
    for approved, count in [(True, 875), (False, 1274)]:
        for index in range(count):
            name = f"synthetic-{approved}-{index}"
            if approved:
                name = name.upper()
            words.append(word(f"{name} (n)", 20, 20 + len(words) * 12))
    height = 20 + len(words) * 12
    extraction = {
        "kind": "extraction-candidate", "edition": 9, "source_sha256": "0" * 64,
        "pages": [
            {"pdf_page": number, "width": 612, "height": height,
             "words": words if number == 1 else []}
            for number in numbers
        ],
    }
    return prepare(extraction, [160, 320, 480], 0, height), extraction


def test_assemble_complete_simulated_inventory_is_local_only():
    draft, extraction = simulated_inventory_candidate()
    reviewed = reviewed_candidate(draft)
    dictionary, manifest = assemble(reviewed, draft, extraction, "Simulated reviewer", "Simulated rights")
    assert len(dictionary["entries"]) == 2149
    assert manifest["distribution"] == "local-only"
    assert len(manifest["entry_evidence"]) == 2149
    assert manifest["dictionary_sha256"] == digest(dictionary)
    assert manifest["source_sha256"] == extraction["source_sha256"]
    assert manifest["verification_reference"] == f"review-packet-sha256:{digest(reviewed)}"
    assert digest(dictionary) == "18396988fb57cf5b023b7c5ff6ad31f18e7fec732dfd4bf516fba0ee7a63ce66"
    assert digest(manifest) == "08efd655c94129d99290e09c9038e0573060efefc9ff37356ea6f3d15576f61f"


@pytest.mark.parametrize("change", ["entry", "unassigned", "geometry"])
def test_rehashed_candidate_must_be_reproducible_from_extraction(extraction, change):
    draft = candidate(extraction)
    if change == "entry":
        draft["entries"][0]["source_lines"][0]["columns"][0] = "INVENTED (n)"
        draft["entries"][0]["suggested_headword"] = "INVENTED"
    elif change == "unassigned":
        draft["unassigned"][0]["columns"][0] = "Invented prefix"
    else:
        draft["geometry"]["body_top"] = 110
    draft["candidate_sha256"] = digest({
        key: value for key, value in draft.items() if key != "candidate_sha256"
    })
    reviewed = reviewed_candidate(draft)
    with pytest.raises(DataError) as exc:
        assemble(reviewed, draft, extraction, "Synthetic reviewer", "Local synthetic rights")
    assert str(exc.value) == "Candidate source lines are not reproducible from PDF extraction."
