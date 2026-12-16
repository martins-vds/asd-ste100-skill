from copy import deepcopy
from dataclasses import asdict
from types import SimpleNamespace

import pytest
from spacy.tokens import Doc
from spacy.vocab import Vocab

from ste100.checker import analyze, apply_review, lexical_checks, record_counts, terminology_checks
from ste100.data import DataError, digest
from ste100.document import (
    Count, Document, Region, _map_inline_code, count_words, parse_document, sentence_spans,
)


def expected_finding(text, rule, start, end, message, evidence, level="review"):
    value = {
        "rule": rule, "level": level, "message": message,
        "source": f"ASD-STE100 Issue 9, Part 1, Section {rule[0]}, Rule {rule}",
        "position": {
            "start": start, "end": end, "line": text.count("\n", 0, start) + 1,
            "column": start - text.rfind("\n", 0, start),
        },
        "excerpt": text[start:end], "evidence": evidence,
    }
    value["id"] = digest(value)[:20]
    return value


def glossary_term(kind="TN", name="alpha beta gamma delta", verbatim=False):
    return {
        "term": name, "kind": kind, "forms": [name], "short_forms": ["AB"],
        "referent": "synthetic-device", "verbatim": verbatim,
        "approval_source": "Synthetic approved immutable label",
    }


@pytest.mark.parametrize("kind", ["TN", "TV"])
@pytest.mark.parametrize("pos", ["NOUN", "VERB", "ADJ"])
@pytest.mark.parametrize("word_count", [3, 4])
@pytest.mark.parametrize("verbatim", [False, True])
def test_glossary_phrase_complete_findings(kind, pos, word_count, verbatim):
    name = " ".join(["alpha", "beta", "gamma", "delta"][:word_count])
    term = glossary_term(kind, name, verbatim)
    text = "Heading\n\n" + name
    region = Region(9, name)
    doc = Document(text, [region])
    parsed = Doc(Vocab(), words=name.split(), pos=[pos] * word_count)
    dictionary = SimpleNamespace(index={}, lookup=lambda word: [])
    report = {"findings": [], "dictionary_evidence": {}}

    lexical_checks(report, doc, region, parsed, dictionary, {"terms": [term]})

    expected = []
    if pos != {"TN": "NOUN", "TV": "VERB"}[kind] and not verbatim:
        rule = {"TN": "1.7", "TV": "1.13"}[kind]
        expected.append(expected_finding(
            text, rule, 9, len(text), f"Possible {kind} role mismatch ({pos}).", [term],
        ))
    expected.append(expected_finding(
        text, {"TN": "1.5", "TV": "1.12"}[kind], 9, len(text),
        "Verify category, domain approval, and intended meaning.", [term],
    ))
    if kind == "TN" and word_count == 4:
        expected.append(expected_finding(
            text, "2.2", 9, len(text),
            "Verify full first occurrence and any shortened form or hyphenation.", [term],
        ))
    assert report == {"findings": expected, "dictionary_evidence": {}}


@pytest.mark.parametrize("approved", [False, True])
def test_dictionary_phrase_preserves_exact_evidence_and_severity(approved):
    entry = {
        "id": "synthetic-phrase", "headword": "put on", "approved": approved,
        "pos": "v", "alternatives": ["Use a different construction."],
        "senses": ["Synthetic meaning"],
    }
    text = "Title\n\nPut on"
    region = Region(7, "Put on")
    parsed = Doc(Vocab(), words=["Put", "on"], pos=["VERB", "ADP"])
    dictionary = SimpleNamespace(index={"put on": [entry]}, lookup=lambda word: [entry])
    report = {"findings": [], "dictionary_evidence": {}}

    lexical_checks(report, Document(text, [region]), region, parsed, dictionary, {"terms": []})

    message = (
        "Check this phrase's listed sense and grammatical role." if approved else
        "This phrase is not approved; consult its alternatives or an eligible glossary term."
    )
    assert report == {
        "findings": [expected_finding(
            text, "1.3" if approved else "1.1", 7, 13, message,
            [{"dictionary_entry": "synthetic-phrase"}], "review" if approved else "violation",
        )],
        "dictionary_evidence": {"synthetic-phrase": entry},
    }


@pytest.mark.parametrize("kind", ["TN", "TV"])
@pytest.mark.parametrize("word_count", [3, 4])
@pytest.mark.parametrize("short_first", [False, True])
def test_first_use_checks_exact_length_role_and_source(kind, word_count, short_first):
    name = " ".join(["alpha", "beta", "gamma", "delta"][:word_count])
    term = glossary_term(kind, name)
    pieces = ["ab", name] if short_first else [name, "ab"]
    text = "Title\n\n" + "\n\n".join(pieces)
    doc = parse_document(text, "descriptive")
    report = {"findings": [], "dictionary_evidence": {}}

    terminology_checks(report, doc, {"terms": [term]})

    expected = []
    if kind == "TN" and word_count == 4 and short_first:
        expected.append(expected_finding(
            text, "2.2", 7, 9,
            "The first detected use is a short form, not the full official name; verify introduction.",
            [term],
        ))
    assert report == {"findings": expected, "dictionary_evidence": {}}


def test_consistent_referent_names_include_all_evidence_in_glossary_order():
    terms = [glossary_term(name=name) for name in ("alpha", "beta", "gamma")]
    text = "Heading\n\nGAMMA beta alpha."
    report = {"findings": [], "dictionary_evidence": {}}

    terminology_checks(report, parse_document(text, "descriptive"), {"terms": terms})

    message = "Several preferred glossary names identify this referent; establish one consistent name."
    assert report == {
        "findings": [
            expected_finding(text, "1.11", 15, 19, message, terms),
            expected_finding(text, "1.11", 9, 14, message, terms),
        ],
        "dictionary_evidence": {},
    }


@pytest.mark.parametrize("raw", ["prefix without code", "prefix `unclosed", "prefix ``wrong`"])
def test_unmapped_inline_code_returns_original_cursor_and_exact_disclosure(raw):
    doc = Document(" " * 17 + raw)
    cursor = _map_inline_code(doc, raw, 17, 17 + len(raw), 2)
    assert cursor == 2
    assert doc.exclusions == []
    assert doc.unsupported == [{
        "start": 17, "end": 17 + len(raw), "kind": "unmapped-inline-code",
    }]


def test_inline_code_mapping_preserves_nonzero_opener_and_exact_delimiter_length():
    raw = "prefix ``a`b`` tail"
    doc = Document(" " * 17 + raw)
    cursor = _map_inline_code(doc, raw, 17, 17 + len(raw), 2)
    assert cursor == 14
    assert doc.exclusions == [{"start": 24, "end": 31, "kind": "inline-code"}]
    assert doc.unsupported == []


@pytest.mark.parametrize(("text", "expected"), [
    ('Read "the (inner words) title".', Count(2, [], [])),
    ("Read “the (inner words) title”.", Count(2, [], [])),
    ("Open (single) panel.", Count(3, [], [])),
    ("Open (two words) panel.", Count(3, [(6, 15, "two words")], [])),
    ('Open ) ) ("unfinished', Count(2, [], [
        "Unmatched closing parenthesis.", "Unmatched closing parenthesis.",
        "Unclosed parenthesis.", "Unbalanced quotation marks.",
    ])),
])
def test_count_units_retain_exact_inner_offsets_and_ambiguity_order(text, expected):
    assert count_words(text) == expected


def test_overlapping_units_require_review_but_nested_units_do_not():
    text = "alpha beta gamma"
    assert count_words(text, [{"start": 0, "end": 10}, {"start": 6, "end": 16}]) == Count(
        2, [], ["Overlapping counting units.", "Overlapping counting units."],
    )
    assert count_words(text, [{"start": 0, "end": 16}, {"start": 6, "end": 10}]) == Count(
        1, [], [],
    )


@pytest.mark.parametrize(("start", "end"), [(-1, 2), (0, 0), (1, 0), (0, 4)])
def test_count_annotation_invalid_boundaries_have_exact_error(start, end):
    with pytest.raises(ValueError) as error:
        count_words("abc", [{"start": start, "end": end}])
    assert str(error.value) == "Counting annotation lies outside its sentence."


def test_sentence_offsets_keep_quoted_punctuation_and_parenthetical_sentences_opaque():
    text = 'Read "A. B!" (one? two). Next.'
    assert sentence_spans(text) == [(0, 24), (24, 30)]


@pytest.mark.parametrize(("text_type", "words", "rule", "cap"), [
    ("procedural", 20, "5.1", 20), ("procedural", 21, "5.1", 20),
    ("descriptive", 25, "6.3", 25), ("descriptive", 26, "6.3", 25),
    ("unclassified", 26, None, 25),
])
def test_count_limit_findings_preserve_exact_cap_message_and_offset(text_type, words, rule, cap):
    sentence = " ".join(["word"] * words) + "."
    text = "Title\n\n" + sentence
    report = {"findings": [], "dictionary_evidence": {}}
    counts = []
    record_counts(report, Document(text), sentence, 7, text_type, [], None, counts)
    assert counts == [{"start": 7, "end": len(text), "words": words, "kind": "outer"}]
    expected = []
    if words > cap and rule:
        expected.append(expected_finding(
            text, rule, 7, len(text), f"Sentence has {words} words; limit {cap}.", [], "violation",
        ))
    assert report == {"findings": expected, "dictionary_evidence": {}}


def test_immutable_label_mask_preserves_count_source_and_coverage_review():
    term = glossary_term(name="can't; label", verbatim=True)
    text = 'Read "can\'t; label".'
    report = analyze(text, "label.txt", "procedural", "text", None, {"terms": [term]}, None)
    assert report["findings"] == []
    assert report["dictionary_evidence"] == {}
    assert report["counts"] == [{"start": 0, "end": 20, "words": 2, "kind": "outer"}]
    assert report["coverage"] == {
        "format": "text", "text_type": "procedural",
        "regions": [{"start": 0, "end": 20, "kind": "paragraph", "text_type": "procedural"}],
        "verbatim": [{"start": 6, "end": 18, "approval_source": term["approval_source"]}],
        "excluded": [], "unsupported": [],
    }
    task = next(task for task in report["review_tasks"] if task["id"] == "coverage:verbatim")
    assert task == {
        "id": "coverage:verbatim", "rule": "1.5", "state": "pending",
        "prompt": "Verify each verbatim span is an immutable reference/quotation with actual authority and eligible TN use, not authored prose hidden from checks.",
    }
    assert report["status"] == "blocked" and report["exit_code"] == 3


def review_case():
    report = {
        "binding": "synthetic-binding", "prerequisites": [], "findings": [],
        "coverage": {"unsupported": []},
        "review_tasks": [
            {"id": "rule:1.5", "rule": "1.5", "state": "pending"},
            {"id": "rule:GR-2", "rule": "GR-2", "state": "pending"},
        ],
        "rule_outcomes": [
            {"rule": "1.5", "state": "review-required"},
            {"rule": "GR-2", "state": "review-required"},
        ],
    }
    review = {
        "schema_version": 1, "binding": "synthetic-binding",
        "reviewer": "Synthetic reviewer", "reviewer_type": "human",
        "decisions": [{"id": "rule:1.5", "decision": "satisfied", "evidence": "Checked scope."}],
    }
    return report, review


@pytest.mark.parametrize(("field", "value", "message"), [
    ("schema_version", 2, "Expected review schema 1."),
    ("binding", "another-binding", "Review is stale or belongs to different input/configuration."),
    ("reviewer", " ", "Review needs an identified human or agent reviewer."),
    ("reviewer_type", "robot", "Review needs an identified human or agent reviewer."),
    ("decisions", {}, "Review decisions must be a list."),
])
def test_review_header_errors_do_not_mutate_report(field, value, message):
    report, review = review_case()
    before = deepcopy(report)
    review[field] = value
    with pytest.raises(DataError) as error:
        apply_review(report, review)
    assert str(error.value) == message
    assert report == before


@pytest.mark.parametrize(("decision", "message"), [
    (None, "Review decision must be an object."),
    ({}, "Unknown or duplicate review task."),
    ({"id": "missing"}, "Unknown or duplicate review task."),
    ({"id": "rule:1.5", "decision": "invalid"}, "Invalid review decision for rule:1.5."),
    ({"id": "rule:1.5", "decision": "satisfied", "evidence": " "},
     "Review evidence required for rule:1.5."),
    ({"id": "rule:1.5", "decision": "not-adopted", "evidence": "Checked scope."},
     "Only a recommendation can be marked not-adopted."),
])
def test_review_decision_errors_are_exact_and_leave_first_task_pending(decision, message):
    report, review = review_case()
    before = deepcopy(report)
    review["decisions"] = [decision]
    with pytest.raises(DataError) as error:
        apply_review(report, review)
    assert str(error.value) == message
    assert report == before


def test_recorded_violation_and_unadopted_recommendation_have_complete_report_shape():
    report, review = review_case()
    review["reviewer_type"] = "agent"
    review["decisions"] = [
        {"id": "rule:1.5", "decision": "violation", "evidence": "Missing domain approval."},
        {"id": "rule:GR-2", "decision": "not-adopted", "evidence": "Publication policy."},
    ]
    expected = deepcopy(report)
    expected["findings"] = [{
        "id": "review:rule:1.5", "rule": "1.5", "level": "violation",
        "message": "Missing domain approval.", "position": None, "excerpt": "", "evidence": [],
        "source": "Recorded contextual review",
    }]
    expected["review_tasks"] = [
        {"id": "rule:1.5", "rule": "1.5", "state": "violation", "evidence": "Missing domain approval."},
        {"id": "rule:GR-2", "rule": "GR-2", "state": "not-adopted", "evidence": "Publication policy."},
    ]
    expected["rule_outcomes"] = [
        {"rule": "1.5", "state": "violation"}, {"rule": "GR-2", "state": "not-adopted"},
    ]
    expected.update(reviewer={"name": "Synthetic reviewer", "type": "agent"},
                    status="violations", exit_code=1)
    assert apply_review(report, review) is report
    assert report == expected


REPORT_CONTRACTS = [
    ("imperative", "Open the panels.", "procedural", "text", {}, None, None,
     {"1.3"}, "aa57fb6c16ab48633ea57e2a6a5e976b1b831301ec27ac46a3b8b098d3e013a2"),
    ("unknown", "Badword.", "descriptive", "text", {}, None, None,
     {"1.1"}, "f01065e5681090885e84fe5ead04df54b32363dc180425b6c05efa6938771fe9"),
    ("approved-phrase", "Put on the panel.", "procedural", "text", {}, None, None,
     {"1.3", "9.3"}, "be6e1940b857533f15e88bb176ff7bffc4bf56a6fefb0042bd4285e870d29d0e"),
    ("perfect-passive", "The panel may have been opened.", "descriptive", "text", {}, None, None,
     {"3.2", "3.3", "3.4", "3.6"}, "47fa4a0af8c2ff0f62ffe64f39f8742b14cf37399c868143b0342ad227e09a81"),
    ("gerund", "Opening the panel is difficult.", "descriptive", "text", {}, None, None,
     {"3.5"}, "fd7ca9f7ddf823ddc18afd3d4f7c6fd0354a5555f52dae47d2f928675abf2883"),
    ("nominalization", "Perform an inspection with the operator.", "procedural", "text", {}, None, None,
     {"3.7", "GR-2"}, "12ca9eb10eaf68a9fda9fd1fb13e3ea3ab3c131b281c8acbb7e64bbc23c6fc82"),
    ("discourse", "She knows this is the operator's panel.", "descriptive", "text", {}, None, None,
     {"GR-1", "GR-3", "GR-4", "GR-7", "GR-8"}, "7ed92d1fd926bb1b4c657d24a05d28eed75b1b466b7d3e6d8f509c5293ee7a8a"),
    ("warning", "Warning: Open the panel before damage occurs.", "procedural", "text", {}, None, None,
     {"7.1", "7.2", "7.3", "5.4"}, "b4b26b102df37df09da1c8bdae2e7cf228ef6590aab2486a0f3de6126ef721cd"),
    ("contractions", "The panel can't open; it's stuck, e.g. now.", "descriptive", "text", {}, None, None,
     {"4.2", "8.1", "GR-6"}, "c2bf3d0da50e0a87cace63227b826d76fa6a1ee1c9e4cd7f7efb1dafb746b42e"),
    ("list", "Do these steps:\n\n- open the panel,\n- Close it or", "procedural", "markdown", {}, None, None,
     {"4.3"}, "ea7f391e29353f137c640971460049ce45f87884edff6cf505733becca4104ea"),
    ("table", "| A | A |\n|---|---|\n| Open | Open |", "descriptive", "markdown", {}, None, None,
     {"1.3"}, "dc039588aa55e9dc42a0b55b0790a57cc8363f4c551a1ec674fa3e2043ae370d"),
    ("excluded", "# Heading\n\nOpen **the panel**.\n\nRead `x;y`.\n\n```py\nx=1\n```",
     "procedural", "markdown", {}, None, None, {"1.3"}, "a83ad2c629c7d50d807e066ebafc4b48f6f7e5759d034feebb0a5160dba65dc8"),
    ("unsupported", 'Open &amp; close <b>the panel</b>. [Read](url "Title prose")',
     "descriptive", "markdown", {}, None, None, {"1.3"}, "9e7344d1628248c39cafe46160010a3788708500628b67854779aaced4a5eb07"),
    ("count-limit", " ".join(["word"] * 21) + ".", "procedural", "text", {}, None, None,
     {"5.1"}, "6bb837dbdcfeb73b10bce7f2d35a0a2266775ec62112948c8adadaee6828fdfb"),
    ("inner-count", "Open it (" + " ".join(["word"] * 26) + ").", "descriptive", "text",
     {}, None, None, {"6.3"}, "97c78e9124ccd1dde8766863f9562324fdcc0624d3359d8316560efe1e6e9be7"),
    ("mixed", "Open it.\n\nThe panel is green.", "mixed", "text",
     {"sections": [{"start": 0, "end": 8, "text_type": "procedural"}]}, None, None,
     {"1.3"}, "6a9d2de2e247d099ef77d7e45fabb6666fd2a3293ac35ddadcdbd1a5d859af48"),
    ("meaning", "Open module A12 at 3 volts only after inspection.", "procedural", "text",
     {}, None, "Do not open module B13 at 4 volts before inspection; it might fail.",
     {"5.4"}, "8435eeaa2299beb1d2d44970470d1f0bf96459dfdf30f02d89e7d4f15fab7ce3"),
    ("immutable", 'Read "can\'t; label".', "procedural", "text", {},
     {"terms": [glossary_term(name="can't; label", verbatim=True)]}, None,
     {"1.5"}, "b90c79e371d46c91bf8cb0ce1bce7cfc9806074679a61bad444ea0c0401b339c"),
    ("named-unit", "Visit New Example City.", "descriptive", "text",
     {"counting_units": [{"start": 6, "end": 22}]}, None, None, {"8.6"}, "2827636daba37f87925d5f9d236320e5f97729e8c5ab6600825a9a5ee91abed2"),
    ("long-name", "AB. Alpha beta gamma delta.", "descriptive", "text", {},
     {"terms": [glossary_term()]}, None, {"2.2"}, "03747c1dfd39d5ab7ff5f2a6cd0e6a19d05c82a89232a76332236d6efc6f8cbd"),
]


def stable_report(report):
    """Normalize only the environment/implementation fingerprint and its binding."""
    snapshot = deepcopy(report)
    del snapshot["binding"]
    for field in ("python", "dependencies", "model", "implementation"):
        del snapshot["versions"][field]
    return snapshot


@pytest.mark.parametrize(
    ("name", "text", "text_type", "fmt", "config", "terms", "original", "rules", "fingerprint"),
    REPORT_CONTRACTS, ids=[case[0] for case in REPORT_CONTRACTS],
)
def test_complete_analyze_contract(
    name, text, text_type, fmt, config, terms, original, rules, fingerprint, dictionary, nlp,
):
    report = analyze(
        text, f"{name}.txt", text_type, fmt, dictionary, terms or {"terms": []}, nlp,
        config=config, original=original,
    )
    assert rules <= {finding["rule"] for finding in report["findings"]}
    assert len(report["rule_outcomes"]) == 61
    assert report["counts"] and report["coverage"]["regions"]
    assert report["status"] == "blocked" and report["exit_code"] == 3
    assert digest(stable_report(report)) == fingerprint


PARSER_CONTRACTS = [
    ("table", "| A | A |\n|---|---|\n| Same | Same |", "1c9a2611eab25dd7047d109f8a9330bf0219b1ff6b4792241ade620921ccf40d"),
    ("nested-list", "Steps:\n\n- Open it.\n  - Read the label.\n- Close it.", "6d5f774eaf8ca46042dd0bd46ce17dd7c2784e66642035c1b39ee886e42d9eda"),
    ("inline-code", "Read `` a`b `` and `c;d` now.", "66334619fff8b13f66e36459c1b03624ba3c444a3a7d6a2c1416418af70d01e2"),
    ("blocks", "# Heading\n\n> Read **the panel**.\n\n---\n\n```py\nx=1\n```\n\n    y=2\n", "c704a598b8c348089f8906426674ed480e8400c79b2ed78bf91c2b3b5f88f7c8"),
    ("unsupported", 'Use &amp; <b>text</b> ![Alt](pic). [Text](url "Title prose")', "01a68513ffdffb16d2151a8e84f2c63c9191579ce0e19772ba0d4ad58edb6190"),
    ("quotes", 'Read "A. B!" (one? two). Next.\n\nRead “title (inner words)”.', "e18c687498675b46a7e9b24171c21de43e28889154ac4a9e8b7df45bbbd56f87"),
]


@pytest.mark.parametrize(("name", "text", "fingerprint"), PARSER_CONTRACTS,
                         ids=[case[0] for case in PARSER_CONTRACTS])
def test_complete_markdown_parser_contract(name, text, fingerprint):
    doc = parse_document(text, "descriptive", "markdown")
    snapshot = asdict(doc)
    snapshot["counts"] = [asdict(count_words(region.text)) for region in doc.regions]
    snapshot["sentence_spans"] = [sentence_spans(region.text) for region in doc.regions]
    assert snapshot["text"] == text
    assert snapshot["regions"]
    assert digest(snapshot) == fingerprint
