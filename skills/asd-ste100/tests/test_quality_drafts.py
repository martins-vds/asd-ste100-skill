"""Exact-output and failure-path tests for field drafts, using original synthetic text."""

import copy
import re

import pytest

from ste100.data import DataError, digest
from ste100.drafts import (
    DraftIndex, _entry_columns, _field_counts, _lookup_audit, _page_records, _source_metrics, audit, enrich,
    lookup, validate_packet,
)
from ste100.ingest import prepare

ODD_COLUMNS = [160, 320, 480]
EVEN_COLUMNS = [200, 360, 520]


def positioned(text, x, y):
    return {"text": text, "x0": x, "x1": x + 10, "top": y, "bottom": y + 10}


def page(number, label, rows, starts, extra=()):
    words = [positioned(text, x, y) for y, cells in rows
             for x, text in zip(starts, cells) if text]
    return {
        "pdf_page": number, "width": 612, "height": 792,
        "text": f"Synthetic glossary\n{label}" if label else "Synthetic glossary",
        "words": words + list(extra),
    }


def build_extraction():
    odd = [20, 180, 340, 490]
    even = [20, 220, 380, 530]
    first = [
        (100, ["MOVE (v),", "1. To go to a new place", "MOVE THE CART.", "Shift the cart."]),
        (112, ["MOVES, MOVED", "To go fast", "MOVE IT NOW.", ""]),
        (124, ["(MOVING) also MOVE", "2. To change position", "", ""]),
        (136, ["No other forms.", "Use only for objects.", "", ""]),
        (170, ["LIFT (n)", "A machine that raises loads", "", ""]),
        (200, ["LIFT (v)", "To raise", "LIFT THE BOX.", ""]),
        (230, ["hoist (v)", "LIFT (v),", "", "Hoist the box."]),
        (242, ["", "RAISE (v)", "", ""]),
    ]
    second = [
        (100, ["STEADY (adj)", "Not moving", "", ""]),
        (112, ["kept level", "", "", ""]),
        (124, ["and still", "", "", ""]),
        (140, ["", "", "", ""]),
    ]
    tug = [positioned("tug (v)", 170, 160), positioned("Pull with force", 220, 160),
           positioned("PULL THE ROPE.", 380, 160), positioned("Tug the rope.", 530, 160),
           positioned("Tug it hard.", 530, 172)]
    third = [
        (100, ["EMPTY (adj)", "", "", ""]),
        (130, ["nudge (v)", "", "", ""]),
    ]
    top_edge = positioned("Preface (n) text", 340, 60)
    footer = positioned("Footer (v)", 20, 700)
    marker_edge = positioned("(n)", 200, 100)
    continuation = positioned("or ELEVATE (v)", 220, 70)
    return {
        "schema_version": 1, "edition": 9, "kind": "extraction-candidate",
        "source_sha256": "c" * 64,
        "pages": [
            page(1, "Page 2-1-B1", first, odd, [top_edge, footer]),
            page(2, "Page 2-1-B2", second, even, [continuation, marker_edge, *tug]),
            page(3, None, third, odd),
        ],
    }


@pytest.fixture
def sources():
    extraction = build_extraction()
    candidate = prepare(extraction, ODD_COLUMNS, 60, 700, even_page_columns=EVEN_COLUMNS)
    return candidate, extraction


@pytest.fixture
def packet(sources):
    return enrich(*sources)


def rehash(packet):
    packet["draft_sha256"] = digest({k: v for k, v in packet.items() if k != "draft_sha256"})
    return packet


def exact(message):
    return "^" + re.escape(message) + "$"


def single_page(words, label="Page 2-1-C1"):
    extraction = {
        "schema_version": 1, "edition": 9, "kind": "extraction-candidate", "source_sha256": "d" * 64,
        "pages": [{"pdf_page": 1, "width": 612, "height": 792, "text": label, "words": words}],
    }
    return enrich(prepare(extraction, ODD_COLUMNS, 60, 700), extraction)["entries"]


ENTRY_CONSTANTS = {
    "field_state": "extracted-unverified",
    "plural_policy": "requires-standard-and-entry-review",
    "review": {"decision": "", "evidence": "", "entry": None},
}


def source(first, pages, printed):
    return {"pdf_page": first, "printed_page": printed[0], "pdf_pages": pages, "printed_pages": printed}


EXPECTED_ENTRIES = [
    {
        "id": "page-1-entry-1", "headword_display": "MOVE", "headword": "MOVE", "pos": "v",
        "approval_guess": True, "forms": ["MOVE", "MOVES", "MOVED", "MOVING"],
        "forms_source": ["MOVES, MOVED", "(MOVING) also MOVE"],
        "senses": ["1. To go to a new place To go fast", "2. To change position"],
        "restrictions": ["Use only for objects.", "No other forms."],
        "notes": ["No other forms.", "Use only for objects."],
        "alternatives": [], "alternatives_source": "",
        "approved_examples": "MOVE THE CART.\nMOVE IT NOW.", "nonapproved_examples": "Shift the cart.",
        "raw_columns": [
            "MOVE (v),\nMOVES, MOVED\n(MOVING) also MOVE\nNo other forms.",
            "1. To go to a new place\nTo go fast\n2. To change position\nUse only for objects.",
            "MOVE THE CART.\nMOVE IT NOW.", "Shift the cart.",
        ],
        "source": source(1, [1], ["2-1-B1"]),
        "issues": ["Definition/alternative versus help-note split is heuristic; consult raw column."],
    },
    {
        "id": "page-1-entry-2", "headword_display": "LIFT", "headword": "LIFT", "pos": "n",
        "approval_guess": True, "forms": ["LIFT"], "forms_source": [],
        "senses": ["A machine that raises loads"], "restrictions": [], "notes": [],
        "alternatives": [], "alternatives_source": "", "approved_examples": "", "nonapproved_examples": "",
        "raw_columns": ["LIFT (n)", "A machine that raises loads", "", ""],
        "source": source(1, [1], ["2-1-B1"]),
        "issues": ["Noun plural eligibility requires the standard and entry restrictions, not inference."],
    },
    {
        "id": "page-1-entry-3", "headword_display": "LIFT", "headword": "LIFT", "pos": "v",
        "approval_guess": True, "forms": ["LIFT"], "forms_source": [], "senses": ["To raise"],
        "restrictions": [], "notes": [], "alternatives": [], "alternatives_source": "",
        "approved_examples": "LIFT THE BOX.", "nonapproved_examples": "",
        "raw_columns": ["LIFT (v)", "To raise", "LIFT THE BOX.", ""],
        "source": source(1, [1], ["2-1-B1"]), "issues": [],
    },
    {
        "id": "page-1-entry-4", "headword_display": "hoist", "headword": "hoist", "pos": "v",
        "approval_guess": False, "forms": ["hoist"], "forms_source": [], "senses": [],
        "restrictions": [], "notes": [], "alternatives": ["LIFT (v)", "RAISE (v)", "ELEVATE (v)"],
        "alternatives_source": "LIFT (v), RAISE (v) or ELEVATE (v)",
        "approved_examples": "", "nonapproved_examples": "Hoist the box.",
        "raw_columns": ["hoist (v)", "LIFT (v),\nRAISE (v)\nor ELEVATE (v)", "", "Hoist the box."],
        "source": source(1, [1, 2], ["2-1-B1", "2-1-B2"]),
        "issues": ["Cross-page entry continuation; verify every cited page."],
    },
    {
        "id": "page-2-entry-5", "headword_display": "STEADY", "headword": "STEADY", "pos": "adj",
        "approval_guess": True, "forms": ["STEADY"], "forms_source": [], "senses": ["(n) Not moving"],
        "restrictions": ["kept level and still"], "notes": ["kept level and still"],
        "alternatives": [], "alternatives_source": "", "approved_examples": "", "nonapproved_examples": "",
        "raw_columns": ["STEADY (adj)\nkept level\nand still", "(n) Not moving", "", ""],
        "source": source(2, [2], ["2-1-B2"]),
        "issues": ["Unlabelled first-column text may be a supplementary phrase; verify boundary."],
    },
    {
        "id": "page-2-entry-6", "headword_display": "tug", "headword": "tug", "pos": "v",
        "approval_guess": False, "forms": ["tug"], "forms_source": [], "senses": [],
        "restrictions": [], "notes": [], "alternatives": [], "alternatives_source": "Pull with force",
        "approved_examples": "PULL THE ROPE.", "nonapproved_examples": "Tug the rope.\nTug it hard.",
        "raw_columns": ["tug (v)", "Pull with force", "PULL THE ROPE.", "Tug the rope.\nTug it hard."],
        "source": source(2, [2], ["2-1-B2"]),
        "issues": ["No POS-labelled alternative parsed; consult complete alternatives source."],
    },
    {
        "id": "page-3-entry-7", "headword_display": "EMPTY", "headword": "EMPTY", "pos": "adj",
        "approval_guess": True, "forms": ["EMPTY"], "forms_source": [], "senses": [],
        "restrictions": [], "notes": [], "alternatives": [], "alternatives_source": "",
        "approved_examples": "", "nonapproved_examples": "", "raw_columns": ["EMPTY (adj)", "", "", ""],
        "source": source(3, [3], [None]),
        "issues": ["Meaning/alternatives column is empty.", "Printed page label not recognized on PDF page 3."],
    },
    {
        "id": "page-3-entry-8", "headword_display": "nudge", "headword": "nudge", "pos": "v",
        "approval_guess": False, "forms": ["nudge"], "forms_source": [], "senses": [],
        "restrictions": [], "notes": [], "alternatives": [], "alternatives_source": "",
        "approved_examples": "", "nonapproved_examples": "", "raw_columns": ["nudge (v)", "", "", ""],
        "source": source(3, [3], [None]),
        "issues": [
            "Meaning/alternatives column is empty.",
            "No POS-labelled alternative parsed; consult complete alternatives source.",
            "Printed page label not recognized on PDF page 3.",
        ],
    },
]


def test_packet_metadata_and_page_records_are_exact(sources, packet):
    candidate, extraction = sources
    assert {key: value for key, value in packet.items() if key not in ("entries", "pages")} == {
        "schema_version": 1, "edition": 9, "kind": "dictionary-field-drafts",
        "verification": "unreviewed", "distribution": "local-only",
        "notice": "Complete field extraction for inspection; not an approved dictionary or compliance result.",
        "source_sha256": "c" * 64,
        "candidate_sha256": candidate["candidate_sha256"],
        "extraction_sha256": digest(extraction),
        "unassigned": [{
            "pdf_page": 1, "top": 60, "columns": ["", "", "Preface (n) text", ""],
            "words_sha256": candidate["unassigned"][0]["words_sha256"],
        }],
        "draft_sha256": digest({k: v for k, v in packet.items() if k != "draft_sha256"}),
    }
    assert packet["pages"] == [
        {"pdf_page": number, "printed_page": printed, "extraction_page_sha256": digest(page),
         "review_state": "unreviewed"}
        for number, printed, page in zip([1, 2, 3], ["2-1-B1", "2-1-B2", None], extraction["pages"])
    ]
    # Regression binding for this original synthetic fixture, including retained source lines.
    assert packet["draft_sha256"] == "9800090f4aa67df2f06455e987a9e1532101b9fd0b5d4f0955d5bec626c1c15a"


def test_every_entry_field_is_exact_and_source_lines_are_verbatim(sources, packet):
    candidate, _ = sources
    observed = [{k: v for k, v in entry.items() if k != "source_lines"} for entry in packet["entries"]]
    assert observed == [{**expected, **ENTRY_CONSTANTS} for expected in EXPECTED_ENTRIES]
    assert [entry["source_lines"] for entry in packet["entries"]] == [
        item["source_lines"] for item in candidate["entries"]
    ]


LIMITATIONS = [
    "Full raw columns are retained; normalized field splits and capitalization are provisional.",
    "No generated inflections or invented meanings; explicit forms may need interpretation.",
    "No review attestation, dictionary permission, or compliance certification is created.",
    "Inventory discrepancy is measured, not padded or silently deduplicated.",
]


def test_audit_report_is_exact(sources, packet):
    report = audit(packet, *sources)
    assert report == {
        "schema_version": 1, "scope": "All-entry field extraction engineering audit; not source approval",
        "engineering_status": "needs-correction",
        "compliance_status": "manual-source-validation-pending",
        "draft_sha256": packet["draft_sha256"], "entries": 8, "pages": 3,
        "raw_column_cells_checked": 32, "reproducible": True,
        "missing_fields": {
            "empty_meanings": ["page-3-entry-7"], "empty_alternatives_source": ["page-3-entry-8"],
            "unrecognized_printed_pages": [3], "unmatched_pos_markers": [], "lookup_failures": [],
        },
        # 21 + 11 + 2 body words: the top-edge word counts; the bottom-edge footer does not.
        "body_words_retained_by_reproducible_mapping": 34,
        # The even-page heading at x=170 counts only with even-page boundaries; x=200 does not.
        "independent_first_column_pos_markers": 8,
        "pos_marker_to_entry_delta": 0,
        "headword_and_form_lookups_tested": 11,
        "source_declared_inventory": {"approved": 875, "nonapproved": 1274},
        "observed_pos_rows": {"approved": 5, "nonapproved": 3},
        "inventory_delta": {"approved": -870, "nonapproved": -1271},
        "distinct_display_headwords": {"approved": 4, "nonapproved": 3},
        "multi_pos_groups": [{"approval_guess": True, "headword": "lift",
                              "entry_ids": ["page-1-entry-2", "page-1-entry-3"]}],
        "page_entry_counts": [{"pdf_page": 1, "entries_starting": 4},
                              {"pdf_page": 2, "entries_starting": 2},
                              {"pdf_page": 3, "entries_starting": 2}],
        "fields_extracted": {"forms": 8, "senses": 4, "restrictions_or_notes": 2,
                             "alternatives_source": 2, "approved_examples": 3, "nonapproved_examples": 3},
        "limitations": LIMITATIONS,
    }


def test_marker_mismatch_and_lookup_failures_are_reported(sources, packet):
    candidate, extraction = sources
    assert _source_metrics(extraction, candidate["geometry"], 7) == (8, 34, [{"markers": 8, "entries": 7}])
    assert _source_metrics(extraction, candidate["geometry"], 8) == (8, 34, [])

    class EmptyIndex:
        def lookup(self, query):
            return []

    assert _lookup_audit(packet["entries"][:2], EmptyIndex()) == (5, [
        {"id": "page-1-entry-1", "query": "MOVE"}, {"id": "page-1-entry-1", "query": "MOVES"},
        {"id": "page-1-entry-1", "query": "MOVED"}, {"id": "page-1-entry-1", "query": "MOVING"},
        {"id": "page-1-entry-2", "query": "LIFT"},
    ])


def test_lookup_is_case_insensitive_and_returns_an_empty_list(packet):
    index = DraftIndex(packet)
    assert index.packet is packet
    assert [entry["id"] for entry in index.lookup("Lift")] == ["page-1-entry-2", "page-1-entry-3"]
    assert [entry["id"] for entry in lookup(packet, "moving")] == ["page-1-entry-1"]
    assert index.lookup("absent") == []
    with pytest.raises(DataError, match=exact("Lookup needs a nonempty query.")):
        index.lookup("  ")


def recandidate(candidate):
    candidate["candidate_sha256"] = digest({k: v for k, v in candidate.items() if k != "candidate_sha256"})
    return candidate


def change_kind(candidate, extraction):
    candidate["kind"] = "other"


def wrong_type(candidate, extraction):
    return ["not", "a", "candidate"], extraction


def change_candidate(candidate, extraction):
    candidate["unassigned"] = []


def change_extraction(candidate, extraction):
    extraction["pages"][2]["text"] = "Changed"


def change_source(candidate, extraction):
    candidate["source_sha256"] = "e" * 64
    recandidate(candidate)


def change_geometry(candidate, extraction):
    del candidate["geometry"]["even_page_columns"]
    recandidate(candidate)


@pytest.mark.parametrize(("change", "message"), [
    (change_kind, "Expected source-linked entry candidate."),
    (wrong_type, "Expected source-linked entry candidate."),
    (change_candidate, "Candidate checksum mismatch."),
    (change_extraction, "Extraction checksum mismatch."),
    (change_source, "Source PDF checksums differ."),
    (change_geometry, "Candidate source lines are not reproducible from PDF extraction."),
])
def test_enrich_rejects_each_source_mismatch_with_exact_message(sources, change, message):
    candidate, extraction = copy.deepcopy(sources)
    changed = change(candidate, extraction)
    if changed:
        candidate, extraction = changed
    with pytest.raises(DataError, match=exact(message)):
        enrich(candidate, extraction)


def test_page_records_reject_duplicate_and_mismatched_pages(sources):
    candidate, extraction = sources
    duplicate = {**extraction, "pages": [extraction["pages"][0], extraction["pages"][0]]}
    with pytest.raises(DataError, match=exact("Duplicate extracted page.")):
        _page_records(duplicate, candidate)
    partial = {**extraction, "pages": extraction["pages"][:2]}
    with pytest.raises(DataError, match=exact("Candidate and extraction page coverage differ.")):
        _page_records(partial, candidate)
    unlabeled = {**extraction, "pages": [{**page, "text": None} for page in extraction["pages"]]}
    assert [page["printed_page"] for page in _page_records(unlabeled, candidate).values()] == [None] * 3


@pytest.mark.parametrize("change", [
    lambda item: item.update(source_lines=[]),
    lambda item: item["source_lines"].__setitem__(0, {**item["source_lines"][0], "pdf_page": 9}),
    lambda item: item["source_lines"][0]["columns"].pop(),
    lambda item: item["source_lines"][0]["columns"].__setitem__(3, None),
])
def test_entry_columns_reject_malformed_source_lines(sources, change):
    item = copy.deepcopy(sources[0]["entries"][0])
    change(item)
    with pytest.raises(DataError, match=exact("Malformed candidate source lines.")):
        _entry_columns(item, {1: {}, 2: {}, 3: {}})


@pytest.mark.parametrize("first_column", ["MOVE (n),", "No heading"])
def test_entry_columns_reject_heading_that_differs_from_candidate(sources, first_column):
    item = copy.deepcopy(sources[0]["entries"][0])
    item["source_lines"][0]["columns"][0] = first_column
    with pytest.raises(DataError, match=exact("page-1-entry-1: source heading differs from candidate.")):
        _entry_columns(item, {1: {}})


def set_entry(key, value):
    def change(packet):
        packet["entries"][0][key] = value
    return change


def set_packet(key, value):
    def change(packet):
        packet[key] = value
    return change


@pytest.mark.parametrize(("change", "message"), [
    (set_packet("kind", "dictionary"), "Expected Issue 9 field drafts."),
    (set_packet("schema_version", 2), "Expected Issue 9 field drafts."),
    (set_packet("edition", 8), "Expected Issue 9 field drafts."),
    (set_packet("verification", "reviewed"), "Field drafts must remain unreviewed and local-only."),
    (set_packet("distribution", "public"), "Field drafts must remain unreviewed and local-only."),
    (set_packet("entries", []), "Field drafts need entries."),
    (set_packet("entries", {"id": "x"}), "Field drafts need entries."),
    (lambda packet: packet["entries"].append(dict(packet["entries"][0])), "Duplicate field-draft IDs."),
    (set_entry("headword", " "), "Draft headword or field state missing."),
    (set_entry("field_state", "verified"), "Draft headword or field state missing."),
    (set_entry("approval_guess", 1), "Approval guess must be boolean."),
    (set_entry("pos", "noun"), "Field draft has invalid POS."),
    (set_entry("forms", []), "Draft requires explicit source form candidates."),
    (set_entry("forms", ["MOVE", ""]), "Draft requires explicit source form candidates."),
    *[(set_entry(key, [""]), f"Draft {key} must be a string list.")
      for key in ("senses", "restrictions", "notes", "alternatives", "forms_source", "issues")],
    *[(set_entry(key, None), f"Draft {key} must be text.")
      for key in ("alternatives_source", "approved_examples", "nonapproved_examples")],
    (set_entry("review", {"decision": "", "evidence": "", "entry": {}}),
     "Do not put manual decisions in untouched field drafts; use a separate review packet."),
    (lambda packet: packet["entries"][0]["raw_columns"].__setitem__(2, "MOVE THE CART."),
     "page-1-entry-1: raw columns lost source content."),
])
def test_validate_packet_rejects_each_invalid_field_with_exact_message(packet, change, message):
    change(packet)
    with pytest.raises(DataError, match=exact(message)):
        validate_packet(rehash(packet))


def test_validate_packet_rejects_unhashed_change(packet):
    packet["notice"] = "Changed"
    with pytest.raises(DataError, match=exact("Field-draft checksum mismatch.")):
        validate_packet(packet)
    with pytest.raises(DataError, match=exact("Expected Issue 9 field drafts.")):
        validate_packet([packet])


def word_entry(words, label="Page 2-1-C1"):
    return single_page(words, label)[0]


@pytest.mark.parametrize(("examples", "headword", "issue"), [
    (["TURN IT COUNTERCLOCKWISE", "AGAIN."], "COUNTERCLOCKWISE",
     "Wrapped headword normalized using an example spelling; verify source hyphenation."),
    (["turn it counterclock-wise", "again."], "COUNTERCLOCK-WISE",
     "Wrapped headword normalized using an example spelling; verify source hyphenation."),
    (["TURN IT.", "AGAIN."], "COUNTERCLOCK-WISE",
     "Wrapped headword hyphenation is ambiguous; retained hyphen, verify source spelling."),
])
def test_wrapped_headword_issue_messages_are_exact(examples, headword, issue):
    entry = word_entry([
        positioned("COUNTERCLOCK-", 20, 100), positioned("In the other direction", 180, 100),
        positioned("WISE (adv)", 20, 112), positioned(examples[0], 340, 100),
        positioned(examples[1], 340, 112),
    ])
    assert (entry["headword"], entry["forms"], entry["issues"]) == (headword, [headword], [issue])


@pytest.mark.parametrize(("display", "forms"), [
    ("GREY (GRAY)", ["GREY"]),
    ("GREY (or GRAY)", ["GREY", "GRAY"]),
])
def test_parenthetical_headword_qualifier_issue_is_exact(display, forms):
    entry = word_entry([positioned(f"{display} (adj)", 20, 100), positioned("A colour", 180, 100)])
    assert entry["headword_display"] == display
    assert entry["forms"] == forms
    assert entry["issues"] == ["Parenthetical headword qualifier/variant requires interpretation."]


def test_form_tail_starts_after_heading_split_across_lines():
    entry = word_entry([
        positioned("SET", 20, 100), positioned("UP (v), SETS UP", 20, 112),
        positioned("To assemble", 180, 100),
    ])
    assert entry["headword"] == "SET UP"
    assert entry["forms_source"] == ["SETS UP"]
    assert entry["forms"] == ["SET UP", "SETS UP"]
    assert entry["notes"] == entry["restrictions"] == []


def test_blank_heading_tail_is_skipped_before_forms_and_notes():
    entry = word_entry([
        positioned("LOCK (v),   ", 20, 100), positioned("LOCKS", 20, 112),
        positioned("no other forms.", 20, 124), positioned("To close", 180, 100),
    ])
    assert entry["forms"] == ["LOCK", "LOCKS"]
    assert entry["forms_source"] == ["LOCKS"]
    assert entry["notes"] == entry["restrictions"] == ["no other forms."]
    assert entry["issues"] == []


def test_also_prefixed_form_is_extracted_as_a_new_source_form():
    entry = word_entry([
        positioned("DRIFT (v),", 20, 100), positioned("DRIFTS, also DRIFTED", 20, 112),
        positioned("To move slowly", 180, 100),
    ])
    assert entry["forms_source"] == ["DRIFTS, also DRIFTED"]
    assert entry["forms"] == ["DRIFT", "DRIFTS", "DRIFTED"]


def test_multiple_help_note_lines_form_one_space_joined_restriction():
    entry = word_entry([
        positioned("CLAMP (v)", 20, 100), positioned("To hold tightly", 180, 100),
        positioned("Use only for tools.", 180, 112), positioned("Never for people.", 180, 124),
    ])
    assert entry["senses"] == ["To hold tightly"]
    assert entry["restrictions"] == ["Use only for tools. Never for people."]
    assert entry["notes"] == ["Use only for tools. Never for people."]


def test_approved_meanings_with_pos_labels_are_not_parsed_as_alternatives():
    entry = word_entry([positioned("SHIFT (v)", 20, 100), positioned("To move like PUSH (v)", 180, 100)])
    assert entry["approval_guess"] is True
    assert entry["senses"] == ["To move like PUSH (v)"]
    assert entry["alternatives"] == []
    assert entry["alternatives_source"] == ""
    assert entry["issues"] == []


def counted(restrictions, notes):
    return {"forms": [], "senses": [], "restrictions": restrictions, "notes": notes,
            "alternatives_source": "", "approved_examples": "", "nonapproved_examples": ""}


def test_field_counts_count_restrictions_or_notes_independently():
    entries = [counted(["Only one."], []), counted([], ["Note only."]),
               counted(["Both."], ["Both."]), counted([], [])]
    assert _field_counts(entries) == {
        "forms": 0, "senses": 0, "restrictions_or_notes": 3, "alternatives_source": 0,
        "approved_examples": 0, "nonapproved_examples": 0,
    }


def test_audit_rejects_irreproducible_packet_with_exact_message(sources, packet):
    packet["entries"][0]["forms"] = ["MOVE"]
    with pytest.raises(DataError, match=exact(
        "Field extraction is not reproducible from retained source evidence."
    )):
        audit(rehash(packet), *sources)


@pytest.mark.parametrize("change", [
    lambda candidate: candidate.pop("geometry"),
    lambda candidate: candidate.update(geometry=[160, 320, 480]),
    lambda candidate: candidate["geometry"].pop("columns"),
    lambda candidate: candidate["geometry"].pop("body_top"),
    lambda candidate: candidate["geometry"].pop("body_bottom"),
])
def test_enrich_rejects_missing_or_incomplete_geometry(sources, change):
    candidate, extraction = sources
    change(candidate)
    with pytest.raises(DataError, match=exact("Candidate geometry is missing or incomplete.")):
        enrich(recandidate(candidate), extraction)
