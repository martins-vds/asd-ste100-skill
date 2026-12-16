import codecs
import platform
from copy import deepcopy
from importlib.metadata import PackageNotFoundError, version
from types import SimpleNamespace

import pytest
from markdown_it.token import Token
from spacy.lang.en import English
from spacy.tokens import Doc, Span

from ste100 import __version__, checker, document
from ste100.data import DataError, Dictionary, digest
from ste100.rules import fingerprint


@pytest.mark.parametrize(("pos", "word", "expected"), [
    ("DET", "a", {"art"}), ("DET", "an", {"art"}), ("DET", "the", {"art"}),
    ("DET", "this", {"adj", "pron"}), ("PART", "to", {"prep"}),
    ("PART", "not", {"adv", "prep"}), ("NOUN", "panel", {"n"}),
    ("PROPN", "Alpha", {"n"}), ("VERB", "open", {"v"}), ("AUX", "is", {"v"}),
    ("ADJ", "green", {"adj"}), ("ADV", "now", {"adv"}), ("PRON", "it", {"pron"}),
    ("ADP", "on", {"prep"}), ("CCONJ", "and", {"conj"}), ("SCONJ", "if", {"conj"}),
    ("PUNCT", ".", set()),
])
def test_exact_pos_candidate_sets(pos, word, expected):
    assert checker.pos_candidates(SimpleNamespace(pos_=pos, lower_=word.lower())) == expected


def token_doc(words, heads, deps, pos, tags=None, lemmas=None):
    return Doc(English().vocab, words=words, heads=heads, deps=deps, pos=pos,
               tags=tags or pos, lemmas=lemmas or [word.lower() for word in words])


GRAMMAR_CASES = [
    ("aux-only-passive", ["may", "be", "opened"], [2, 2, 2], ["aux", "auxpass", "ROOT"],
     ["AUX", "AUX", "VERB"], ["MD", "VB", "VBN"], "paragraph", "descriptive", {"3.2", "3.3", "3.6"}),
    ("subject-only-passive", ["panel", "opened"], [1, 1], ["nsubjpass", "ROOT"],
     ["NOUN", "VERB"], ["NN", "VBN"], "paragraph", "descriptive", {"3.6"}),
    ("particle", ["We", "turn", "off"], [1, 1, 1], ["nsubj", "ROOT", "prt"],
     ["PRON", "VERB", "ADP"], ["PRP", "VB", "RP"], "paragraph", "descriptive", {"9.3"}),
    ("prep-after", ["We", "depend", "upon"], [1, 1, 1], ["nsubj", "ROOT", "prep"],
     ["PRON", "VERB", "ADP"], ["PRP", "VB", "IN"], "paragraph", "descriptive", {"9.3"}),
    ("prep-before", ["Upon", "we", "depend"], [2, 2, 2], ["prep", "nsubj", "ROOT"],
     ["ADP", "PRON", "VERB"], ["IN", "PRP", "VB"], "paragraph", "descriptive", {"9.3"}),
    ("plural", ["panels"], [0], ["ROOT"], ["NOUN"], ["NNS"], "paragraph", "descriptive", set()),
    ("proper-plural", ["Panels"], [0], ["ROOT"], ["NOUN"], ["NNPS"], "paragraph", "descriptive", set()),
    ("numbered-noun", ["two", "panels"], [1, 1], ["nummod", "ROOT"],
     ["NUM", "NOUN"], ["CD", "NN"], "paragraph", "descriptive", set()),
    ("proper-modifiers", ["Alpha", "green", "new", "unit"], [3, 3, 3, 3],
     ["compound", "amod", "amod", "ROOT"], ["PROPN", "ADJ", "ADJ", "PROPN"],
     ["NNP", "JJ", "JJ", "NNP"], "paragraph", "descriptive", {"2.1"}),
    ("post-modifiers", ["unit", "green", "new", "Alpha"], [0, 0, 0, 0],
     ["ROOT", "amod", "amod", "compound"], ["PROPN", "ADJ", "ADJ", "PROPN"],
     ["NNP", "JJ", "JJ", "NNP"], "paragraph", "descriptive", {"2.1"}),
    ("nonverb-list-subject", ["panel", "green"], [1, 1], ["nsubj", "ROOT"],
     ["NOUN", "ADJ"], ["NN", "JJ"], "item", "descriptive", {"4.3"}),
    ("nonverb-list-fragment", ["very", "green"], [1, 1], ["advmod", "ROOT"],
     ["ADV", "ADJ"], ["RB", "JJ"], "item", "descriptive", set()),
    ("period-list", ["Open", ".", " "], [0, 0, 0], ["ROOT", "punct", "dep"],
     ["VERB", "PUNCT", "SPACE"], ["VB", ".", "_SP"], "item", "procedural", set()),
    ("imperative-subject", ["you", "open"], [1, 1], ["nsubj", "ROOT"],
     ["PRON", "VERB"], ["PRP", "VB"], "paragraph", "procedural", {"5.3"}),
    ("concurrent-verbs", ["Open", "close"], [0, 0], ["ROOT", "conj"],
     ["VERB", "VERB"], ["VB", "VB"], "paragraph", "procedural", {"5.2"}),
    ("nonverb-conjunction", ["Open", "panel"], [0, 0], ["ROOT", "conj"],
     ["VERB", "NOUN"], ["VB", "NN"], "paragraph", "procedural", set()),
    ("heading-actions", ["Open", "close"], [0, 0], ["ROOT", "conj"],
     ["VERB", "VERB"], ["VB", "VB"], "heading", "procedural", set()),
    ("cell-actions", ["Open", "close"], [0, 0], ["ROOT", "conj"],
     ["VERB", "VERB"], ["VB", "VB"], "cell", "procedural", set()),
]
GRAMMAR_HASHES = {
    "aux-only-passive": "ceec957d9b999958d25a2ed7d7d2d8faa99b01d7dfd923d3fa2d6a7c1cd21ec3",
    "subject-only-passive": "2a4d45276213d7c39384378d6fde6dc9c93a53f7236801af19e89048aba80ab1",
    "particle": "eab899b3be0b995f5a33ab1145a3a1bad33c87cac4c57a53daf4fed91c862b87",
    "prep-after": "9f65fe22c1fb4ba58d5e080d7a185afe1436e6a2c3ca22c313957701a4620740",
    "prep-before": "416a20038ab7976947cc1c2e475a618974b3a2851e2db3e351cc488b7082aed3",
    "plural": "f2fc4d8bc5345a3327ecdb8b725a7b4cc5ab705589076dc99f8a0de58fcd82ed",
    "proper-plural": "f2fc4d8bc5345a3327ecdb8b725a7b4cc5ab705589076dc99f8a0de58fcd82ed",
    "numbered-noun": "f2fc4d8bc5345a3327ecdb8b725a7b4cc5ab705589076dc99f8a0de58fcd82ed",
    "proper-modifiers": "05f4b3495d474845ff6622a4965dc9ae0d4a7d17cc94239f56fa6a2fe6d2375c",
    "post-modifiers": "d28b2ee0d8b096350e46ed5417554d0f0e5c12b7b8f2649e44dc097d1782a15c",
    "nonverb-list-subject": "958a643b5eb430a947f0859a3fd58f51302bbaeeaa97bce58c9290e51b737781",
    "nonverb-list-fragment": "f2fc4d8bc5345a3327ecdb8b725a7b4cc5ab705589076dc99f8a0de58fcd82ed",
    "period-list": "f2fc4d8bc5345a3327ecdb8b725a7b4cc5ab705589076dc99f8a0de58fcd82ed",
    "imperative-subject": "75a2efd0f511db8ce140ba7bdc5dbea7475a55633cf1d385f376a80e45c3771d",
    "concurrent-verbs": "8f55b0eecb8aa905dcff9f3422e0ac297b9d169169f759012689ad15b1c16404",
    "nonverb-conjunction": "d2563b3acc6585e64f8982146bd4e8a5c63f42e691f28f21607ea91dba249c83",
    "heading-actions": "f2fc4d8bc5345a3327ecdb8b725a7b4cc5ab705589076dc99f8a0de58fcd82ed",
    "cell-actions": "f2fc4d8bc5345a3327ecdb8b725a7b4cc5ab705589076dc99f8a0de58fcd82ed",
}


@pytest.mark.parametrize(
    ("name", "words", "heads", "deps", "pos", "tags", "kind", "text_type", "rules"),
    GRAMMAR_CASES, ids=[case[0] for case in GRAMMAR_CASES],
)
def test_controlled_dependency_findings(name, words, heads, deps, pos, tags, kind, text_type, rules):
    parsed = token_doc(words, heads, deps, pos, tags)
    region = document.Region(9, parsed.text, kind, text_type)
    doc = document.Document("Heading\n\n" + parsed.text, [region])
    report = {"findings": [], "dictionary_evidence": {}}
    checker.grammar_checks(report, doc, region, parsed)
    assert rules <= {finding["rule"] for finding in report["findings"]}
    assert digest(report) == GRAMMAR_HASHES[name]


@pytest.mark.parametrize("word", ["you", "we", "he", "she", "him", "her", "his", "hers", "man", "woman"])
def test_pronoun_and_neutral_language_eligibility(word):
    parsed = token_doc([word], [0], ["ROOT"], ["PRON"], ["PRP"])
    region = document.Region(0, parsed.text)
    report = {"findings": [], "dictionary_evidence": {}}
    checker.grammar_checks(report, document.Document(parsed.text), region, parsed)
    expected_rules = [] if word in {"you", "we"} else ["GR-3", "GR-7"]
    assert [finding["rule"] for finding in report["findings"]] == expected_rules


@pytest.mark.parametrize("head", ["show", "recommend", "ensure", "know", "confirm", "say"])
@pytest.mark.parametrize(("marker", "dep"), [("that", "mark"), ("that", "det"), ("if", "mark"), ("if", "dep")])
def test_explicit_that_requires_actual_clause_marker(head, marker, dep):
    parsed = token_doc([head, marker, "works"], [0, 2, 0], ["ROOT", dep, "ccomp"],
                       ["VERB", "SCONJ", "VERB"], ["VB", "IN", "VB"],
                       [head, marker, "work"])
    report = {"findings": [], "dictionary_evidence": {}}
    checker.grammar_checks(report, document.Document(parsed.text), document.Region(0, parsed.text), parsed)
    findings = [finding for finding in report["findings"] if finding["rule"] == "GR-1"]
    expected = head != "say" and (marker, dep) != ("that", "mark")
    assert bool(findings) == expected
    if expected:
        assert findings[0]["position"]["start"] == parsed[2].idx
        assert findings[0]["excerpt"] == "works"


@pytest.mark.parametrize("head", ["do", "make", "perform", "conduct", "check"])
def test_nominalization_governing_verb_eligibility(head):
    parsed = token_doc([head, "inspection"], [0, 0], ["ROOT", "dobj"],
                       ["VERB", "NOUN"], ["VB", "NN"], [head, "inspection"])
    report = {"findings": [], "dictionary_evidence": {}}
    checker.grammar_checks(report, document.Document(parsed.text), document.Region(0, parsed.text), parsed)
    assert any(finding["rule"] == "3.7" for finding in report["findings"]) == (head != "check")


@pytest.mark.parametrize("label", ["PERSON", "ORG", "GPE", "PRODUCT"])
@pytest.mark.parametrize("size", [1, 2, 3])
def test_named_entity_count_annotations_need_multiword_eligible_name(label, size):
    parsed = token_doc(["Alpha", "Beta", "Gamma"][:size], [0] * size,
                       ["ROOT"] + ["compound"] * (size - 1), ["PROPN"] * size)
    parsed.ents = [Span(parsed, 0, size, label=label)]
    report = {"findings": [], "dictionary_evidence": {}}
    region = document.Region(9, parsed.text)
    checker.grammar_checks(report, document.Document("Heading\n\n" + parsed.text), region, parsed)
    findings = [finding for finding in report["findings"] if finding["rule"] == "8.6"]
    assert bool(findings) == (label != "PRODUCT" and size > 1)
    if findings:
        assert findings[0]["position"]["start"] == 9
        assert findings[0]["position"]["end"] == 9 + parsed[-1].idx + len(parsed[-1])


def assert_binding(report, text, filename, text_type, fmt, config, original):
    assert report["binding"] == digest({
        "text": text, "file": filename, "config": config, "format": fmt,
        "text_type": text_type, "versions": report["versions"], "engine": __version__,
        "original": digest(original) if original is not None else None,
        "prerequisites": report["prerequisites"], "findings": report["findings"],
        "tasks": report["review_tasks"], "coverage": report["coverage"],
    })


@pytest.mark.parametrize(("text", "fmt", "original"), [
    ("Open it.", "text", None),
    ("- Open it.", "markdown", "Do not close it."),
    ("", "text", ""),
])
def test_analysis_binding_and_version_metadata_are_complete(text, fmt, original, dictionary, nlp):
    config = {"directives": ["Synthetic domain policy"]}
    report = checker.analyze(text, "bound.txt", "procedural", fmt, dictionary, {"terms": []},
                             nlp, prerequisites=["Explicit preflight failure."], config=config,
                             original=original)
    assert report["prerequisites"][0] == "Explicit preflight failure."
    assert report["versions"]["dictionary"] == dictionary.hash
    assert report["versions"]["glossary"] == digest({"terms": []})
    assert report["versions"]["rules"] == fingerprint()
    assert report["versions"]["python"] == platform.python_version()
    assert report["versions"]["dependencies"] == {
        name: version(name) for name in ("markdown-it-py", "spacy", "thinc", "numpy")
    }
    assert report["versions"]["manifest"] is None
    assert report["versions"]["model"] == {
        "version": nlp.meta["version"], "name": nlp.meta["name"],
        "spacy": nlp.meta["spacy_version"], "sha256": nlp._ste100_fingerprint,
    }
    assert_binding(report, text, "bound.txt", "procedural", fmt, config, original)
    assert checker.review_template(report) == {
        "schema_version": 1, "binding": report["binding"], "reviewer": "", "reviewer_type": "",
        "decisions": [{"id": task["id"], "decision": "", "evidence": ""}
                      for task in report["review_tasks"]],
    }


def test_verified_dictionary_manifest_is_bound(simulated_verified_paths, nlp):
    path, manifest_path = simulated_verified_paths
    dictionary = Dictionary(path)
    dictionary.official_status(manifest_path)
    report = checker.analyze("Open the panel.", "verified.txt", "procedural", "text",
                             dictionary, {"terms": []}, nlp)
    assert report["versions"]["manifest"] == digest(dictionary.manifest)
    assert report["prerequisites"] == []


@pytest.mark.parametrize("missing_name", ["markdown-it-py", "spacy", "thinc", "numpy"])
def test_missing_dependency_is_reported_exactly(missing_name, monkeypatch):
    real_version = checker.version

    def unavailable(name):
        if name == missing_name:
            raise PackageNotFoundError(name)
        return real_version(name)

    monkeypatch.setattr(checker, "version", unavailable)
    dependencies, errors = checker._dependency_versions()
    assert dependencies == {name: None if name == missing_name else real_version(name)
                            for name in ("markdown-it-py", "spacy", "thinc", "numpy")}
    assert errors == [f"Required analysis dependency {missing_name} is missing; restore the lockfile."]


@pytest.mark.parametrize(("text", "expected"), [
    ("", ["Strict analysis requires the official dictionary.",
          "Strict analysis requires the pinned local English model.",
          "No analyzable prose; an empty or excluded-only document cannot pass."]),
    ("Open it.", ["Strict analysis requires the official dictionary.",
                  "Strict analysis requires the pinned local English model."]),
])
def test_absent_prerequisites_preserve_exact_diagnostics(text, expected):
    report = checker.analyze(text, "missing.txt", "descriptive", "text", None, {"terms": []}, None)
    assert report["prerequisites"] == expected
    assert report["versions"]["model"] is None


@pytest.mark.parametrize("length_delta", [-1, 0, 1])
def test_exact_local_model_limit_retains_coverage(nlp, monkeypatch, length_delta):
    text = "Open it."
    monkeypatch.setattr(nlp, "max_length", len(text) + length_delta)
    report = checker.analyze(text, "limit.txt", "descriptive", "text", None, {"terms": []}, nlp)
    if length_delta <= 0:
        assert report["coverage"]["unsupported"] == [{
            "start": 0, "end": len(text), "kind": "region-exceeds-local-model-limit",
        }]
        assert report["prerequisites"] == [
            "Strict analysis requires the official dictionary.",
            "Region at offset 0 exceeds the local model limit.",
        ]
        assert report["counts"] == []
    else:
        assert report["coverage"]["unsupported"] == []
        assert report["counts"] == [{"start": 0, "end": len(text), "words": 2, "kind": "outer"}]


@pytest.mark.parametrize(("start", "end", "expected"), [
    (0, 8, []), (0, 7, []), (1, 8, []),
    (0, 9, ["Counting unit at offset 0 is outside a mapped prose region."]),
])
def test_counting_unit_region_edges_are_inclusive(start, end, expected):
    report = checker.analyze("Open it.", "unit.txt", "descriptive", "text", None, {"terms": []},
                             None, config={"counting_units": [{"start": start, "end": end}]})
    assert report["prerequisites"][2:] == expected


@pytest.mark.parametrize(("text", "fmt", "expected_kind"), [
    ("A. Open it.", "text", "plain-text-list-layout-use-markdown"),
    ("A. Open it.", "markdown", "non-Markdown-list-layout"),
    ("a. Open it.", "markdown", "non-Markdown-list-layout"),
    ("• Open it.", "markdown", "non-Markdown-list-layout"),
])
def test_unsupported_list_layout_has_complete_mapping(text, fmt, expected_kind):
    doc = document.parse_document(text, "procedural", fmt)
    assert doc.unsupported == [{"start": 0, "end": len(text), "kind": expected_kind}]
    assert doc.exclusions == []


def test_plain_format_default_and_markdown_html_block_are_distinct():
    text = "**Open it.**"
    assert document.parse_document(text, "descriptive").regions == [
        document.Region(0, text, text_type="descriptive"),
    ]
    assert document.parse_document("<div>Text</div>\n", "descriptive", "markdown").unsupported == [
        {"start": 0, "end": 16, "kind": "html_block"},
    ]


def test_multiline_region_and_ordered_list_mapping():
    text = "Read it.\nNext line.\n\n1. Open it.\n2. Close it.\n\nFinal."
    doc = document.parse_document(text, "procedural", "markdown")
    assert doc.regions == [
        document.Region(0, "Read it.\nNext line.", text_type="procedural"),
        document.Region(24, "Open it.", "item", "procedural", 1),
        document.Region(36, "Close it.", "item", "procedural", 1),
        document.Region(47, "Final.", text_type="procedural"),
    ]


def test_inline_child_fallback_preserves_unmapped_code_span():
    raw = "missing code"
    child = Token("code_inline", "code", 0)
    doc = document.Document(raw)
    masked = list(" " * len(raw))
    assert document._map_inline_child(doc, child, raw, 0, len(raw), masked, 3) == 3
    assert doc.unsupported == [{"start": 0, "end": len(raw), "kind": "unmapped-inline-code"}]
    assert masked == list(" " * len(raw))


def test_inline_link_without_title_never_discloses_nonexistent_prose():
    doc = document.parse_document("[Read](url) it.", "procedural", "markdown")
    assert doc.unsupported == []
    assert doc.regions == [document.Region(1, "Read       it.", text_type="procedural")]


@pytest.mark.parametrize("quote", ['"', "“"])
def test_only_nested_punctuation_is_masked_with_offsets_preserved(quote):
    close_quote = '"' if quote == '"' else "”"
    text = f'{quote}X.!?{close_quote} (outer (inner.) X! next?) End.'
    expected = f'{quote}Xxxx{close_quote} (outer (innerx) Xx nextx) End.'
    assert document._mask_nested_sentence_punctuation(text) == expected


def test_parenthetical_following_word_is_not_erased():
    assert document.count_words("(a)b") == document.Count(2, [], [])
    assert document._mask_counting_spans("(a)b", [(0, 3)], []) == list("X  b")
    assert document._mask_counting_spans("ab cd", [(0, 2), (3, 5)], []) == list("X  X ")


def test_adjacent_units_and_exact_opaque_inner_edges():
    assert document.count_words("abcde", [{"start": 0, "end": 2}, {"start": 2, "end": 5}]) == document.Count(2, [], [])
    assert document.count_words("(two words)", [{"start": 1, "end": 10}]).inner == []
    ambiguous = []
    assert document._accepted_spans([(0, 2), (2, 5)], ambiguous) == [(0, 2), (2, 5)]
    assert ambiguous == []


@pytest.mark.parametrize(("text", "start", "units", "expected"), [
    ("A. B.", 9, [{"start": 9, "end": 14}], [(0, 5)]),
    ("A. B.", 9, [{"start": 12, "end": 14}], [(0, 2), (2, 5)]),
    ("A. B.", 9, [{"start": 8, "end": 14}], [(0, 2), (2, 5)]),
])
def test_count_sentence_annotation_offsets_preserve_uncovered_punctuation(text, start, units, expected):
    assert checker.counting_spans(text, start, units, None) == expected


def test_parenthetical_ambiguity_has_exact_review_severity_and_source_position():
    sentence = " ".join(["word"] * 21) + ' "'
    text = "Heading\n\n" + sentence
    counts = []
    report = {"findings": [], "dictionary_evidence": {}}
    checker.record_counts(report, document.Document(text), sentence, 9, "procedural", [], None, counts)
    assert counts == [{"start": 9, "end": len(text), "words": 21, "kind": "outer"}]
    assert [(finding["rule"], finding["level"], finding["message"], finding["position"])
            for finding in report["findings"]] == [
        ("8.5", "review", "Unbalanced quotation marks.",
         {"start": 9, "end": len(text), "line": 3, "column": 1}),
        ("5.1", "review", "Sentence has 21 words; limit 20.",
         {"start": 9, "end": len(text), "line": 3, "column": 1}),
    ]


def test_count_annotation_conversion_preserves_sentence_edge_units():
    assert checker._count_annotations(9, "alpha beta", [{"start": 9, "end": 19}]) == document.Count(1, [], [])
    assert checker._count_annotations(9, "alpha beta", [{"start": 15, "end": 19}]) == document.Count(2, [], [])


def test_non_dictionary_evidence_with_partial_entry_keys_remains_inline():
    evidence = [{"headword": "synthetic"}, {"id": "context"}, {"id": "entry", "headword": "panel"}]
    report = {"findings": [], "dictionary_evidence": {}}
    checker.add_finding(report, document.Document("panel"), "1.3", 0, 5, "Inspect sense.", evidence=evidence)
    assert report["findings"][0]["evidence"] == [
        {"headword": "synthetic"}, {"id": "context"}, {"dictionary_entry": "entry"},
    ]
    assert report["dictionary_evidence"] == {"entry": evidence[2]}


def test_phrase_source_priority_and_full_overlap_boundaries():
    term = {"term": "alpha beta", "forms": ["Alpha Beta"], "short_forms": ["AB"]}
    dictionary = SimpleNamespace(index={"alpha beta": []}, lookup=lambda value: [{"id": "entry"}])
    assert checker._phrases(dictionary, {"terms": [term]}) == {
        "alpha beta": [("dictionary", [{"id": "entry"}]), ("glossary", term)],
        "ab": [("glossary", term)],
    }
    phrases = {"alpha beta": [("glossary", term)], "beta": ["short"], "bet": ["partial"]}
    assert checker._phrase_matches("alpha beta beta bet", phrases) == [
        (0, 10, [("glossary", term)]), (11, 15, ["short"]), (16, 19, ["partial"]),
    ]


def test_duplicate_review_decision_keeps_completed_first_decision():
    report = {"binding": "bound", "review_tasks": [{"id": "rule:1.5", "rule": "1.5", "state": "pending"}],
              "findings": [], "prerequisites": [], "coverage": {"unsupported": []}, "rule_outcomes": []}
    review = {"schema_version": 1, "binding": "bound", "reviewer": "Reviewer", "reviewer_type": "human",
              "decisions": [{"id": "rule:1.5", "decision": "satisfied", "evidence": "Checked."}] * 2}
    with pytest.raises(DataError, match="^Unknown or duplicate review task\\.$"):
        checker.apply_review(report, review)
    assert report["review_tasks"] == [{"id": "rule:1.5", "rule": "1.5", "state": "satisfied", "evidence": "Checked."}]


@pytest.mark.parametrize("automatic_violation", [False, True])
def test_review_cannot_override_existing_violations_or_missing_tasks(automatic_violation):
    report = {"binding": "bound", "review_tasks": [{"id": "rule:1.5", "rule": "1.5", "state": "pending"}],
              "findings": [], "prerequisites": [], "coverage": {"unsupported": []},
              "rule_outcomes": [{"rule": "1.5", "state": "violation" if automatic_violation else "review-required"},
                                {"rule": "1.3", "state": "not-applicable"}]}
    if automatic_violation:
        report["findings"].append({"rule": "1.5", "level": "violation"})
    review = {"schema_version": 1, "binding": "bound", "reviewer": "Reviewer", "reviewer_type": "human",
              "decisions": [{"id": "rule:1.5", "decision": "exception", "evidence": "Checked exception."}]}
    checker.apply_review(report, review)
    assert report["rule_outcomes"] == [
        {"rule": "1.5", "state": "violation" if automatic_violation else "exception"},
        {"rule": "1.3", "state": "not-applicable"},
    ]


@pytest.mark.parametrize("phrase", ["note: Read it.", "Note: Read it.", "NOTE Read it.", "Open it before use.", "Open it when ready."])
def test_procedural_condition_and_note_review_is_explicit(phrase, nlp):
    report = checker.analyze(phrase, "note.txt", "procedural", "text", None, {"terms": []}, nlp)
    relevant = [finding for finding in report["findings"] if finding["rule"] in {"5.4", "5.5"}]
    rule = "5.5" if phrase.lower().startswith("note") else "5.4"
    message = {
        "5.4": "Verify prerequisite conditions precede the command and use the necessary separator.",
        "5.5": "Verify this note provides information, not an instruction.",
    }[rule]
    assert [(finding["rule"], finding["message"], finding["excerpt"]) for finding in relevant] == [(rule, message, phrase)]


@pytest.mark.parametrize(("word", "lemma", "pos", "tag", "rule"), [
    ("panels", "panel", "NOUN", "NNPS", "1.3"),
    ("quickest", "quick", "ADJ", "JJS", "1.4"),
    ("opening", "open", "AUX", "MD", "3.1"),
])
def test_lexical_lemma_and_role_boundaries(word, lemma, pos, tag, rule, dictionary):
    parsed = token_doc([word], [0], ["ROOT"], [pos], [tag], [lemma])
    report = {"findings": [], "dictionary_evidence": {}}
    checker.lexical_checks(report, document.Document(parsed.text), document.Region(0, parsed.text),
                           parsed, dictionary, {"terms": []})
    assert [finding["rule"] for finding in report["findings"]] == [rule]
    assert report["findings"][0]["evidence"] == [
        {"dictionary_entry": dictionary.lookup(lemma)[0]["id"]},
    ]
    assert report["dictionary_evidence"] == {dictionary.lookup(lemma)[0]["id"]: dictionary.lookup(lemma)[0]}


def test_phrase_overlap_can_end_exactly_where_next_phrase_begins():
    phrases = {"alpha-": ["first"], "-beta": ["second"]}
    assert checker._phrase_matches("alpha--beta", phrases) == [(0, 6, ["first"]), (6, 11, ["second"])]
    assert checker._phrase_matches("beta--alpha", {"-alpha": ["long"], "beta-": ["short"]}) == [
        (5, 11, ["long"]), (0, 5, ["short"]),
    ]
    assert checker._phrase_matches("a b c", {"c": ["short"], "a b c": ["long"]}) == [(0, 5, ["long"])]


def test_token_exactly_after_phrase_is_still_lexically_checked(dictionary):
    parsed = Doc(English().vocab, words=["alpha-", "-badword"], spaces=[False, False],
                 heads=[0, 0], deps=["ROOT", "dobj"], pos=["NOUN", "NOUN"], tags=["NN", "NN"],
                 lemmas=["alpha-", "-badword"])
    term = {"term": "alpha-", "kind": "TN", "forms": ["alpha-"]}
    report = {"findings": [], "dictionary_evidence": {}}
    checker.lexical_checks(report, document.Document(parsed.text), document.Region(0, parsed.text),
                           parsed, dictionary, {"terms": [term]})
    assert [(finding["rule"], finding["excerpt"]) for finding in report["findings"]] == [
        ("1.5", "alpha-"), ("1.5", "-badword"),
    ]
    assert report["findings"][0]["evidence"] == [term]
    assert report["findings"][1]["position"] == {"start": 6, "end": 14, "line": 1, "column": 7}


@pytest.mark.parametrize("decision", ["exception", "not-applicable"])
def test_recorded_nonviolation_decisions_and_pending_rule_states(decision):
    report = {
        "binding": "bound", "prerequisites": [], "findings": [{"rule": "1.5", "level": "review"}],
        "coverage": {"unsupported": []},
        "review_tasks": [{"id": "rule:1.5", "rule": "1.5", "state": "pending"},
                         {"id": "rule:1.3", "rule": "1.3", "state": "pending"}],
        "rule_outcomes": [{"rule": "1.5", "state": "review-required"},
                          {"rule": "1.3", "state": "review-required"}],
    }
    review = {"schema_version": 1, "binding": "bound", "reviewer": "Reviewer", "reviewer_type": "human",
              "decisions": [{"id": "rule:1.5", "decision": decision, "evidence": "Checked."}]}
    checker.apply_review(report, review)
    assert report["rule_outcomes"] == [
        {"rule": "1.5", "state": decision}, {"rule": "1.3", "state": "review-required"},
    ]
    assert report["status"] == "review-required" and report["exit_code"] == 2


def test_review_violation_copies_original_finding_position():
    position = {"start": 9, "end": 14, "line": 3, "column": 1}
    report = {
        "binding": "bound", "prerequisites": [], "findings": [], "coverage": {"unsupported": []},
        "review_tasks": [{"id": "finding", "rule": "1.5", "state": "pending", "position": position}],
        "rule_outcomes": [{"rule": "1.5", "state": "review-required"}],
    }
    review = {"schema_version": 1, "binding": "bound", "reviewer": "Reviewer", "reviewer_type": "human",
              "decisions": [{"id": "finding", "decision": "violation", "evidence": "Not approved."}]}
    checker.apply_review(report, review)
    assert report["findings"] == [{
        "id": "review:finding", "rule": "1.5", "level": "violation", "message": "Not approved.",
        "position": position, "excerpt": "", "evidence": [], "source": "Recorded contextual review",
    }]
    assert report["rule_outcomes"] == [{"rule": "1.5", "state": "violation"}]


def test_existing_rule_violation_is_not_reviewed_away_without_duplicate_finding():
    report = {
        "binding": "bound", "prerequisites": [], "findings": [], "coverage": {"unsupported": []},
        "review_tasks": [{"id": "rule:1.5", "rule": "1.5", "state": "pending"}],
        "rule_outcomes": [{"rule": "1.5", "state": "violation"}],
    }
    review = {"schema_version": 1, "binding": "bound", "reviewer": "Reviewer", "reviewer_type": "human",
              "decisions": [{"id": "rule:1.5", "decision": "satisfied", "evidence": "Checked."}]}
    checker.apply_review(report, review)
    assert report["rule_outcomes"] == [{"rule": "1.5", "state": "violation"}]


def test_model_sentence_boundaries_are_retained_in_parenthetical_counts(nlp):
    sentence = "Open it (U.S. panels work. Close them.) now."
    counts = []
    report = {"findings": [], "dictionary_evidence": {}}
    checker.record_counts(report, document.Document(sentence), sentence, 0, "procedural", [], nlp, counts)
    assert counts == [
        {"start": 0, "end": len(sentence), "words": 4, "kind": "outer"},
        {"start": 9, "end": 26, "words": 3, "kind": "parenthetical"},
        {"start": 27, "end": 38, "words": 2, "kind": "parenthetical"},
    ]
    assert report == {"findings": [], "dictionary_evidence": {}}


def test_nested_count_offsets_include_later_sentence_start(nlp):
    sentence = "Open it (First (two words). U.S. panels work.)."
    report = {"findings": [], "dictionary_evidence": {}}
    counts = []
    checker.record_counts(report, document.Document(sentence), sentence, 0, "procedural", [], nlp, counts)
    assert counts == [
        {"start": 0, "end": len(sentence), "words": 3, "kind": "outer"},
        {"start": 9, "end": 27, "words": 2, "kind": "parenthetical"},
        {"start": 16, "end": 25, "words": 2, "kind": "parenthetical"},
        {"start": 28, "end": 45, "words": 3, "kind": "parenthetical"},
    ]


@pytest.mark.parametrize("sentence_count", [4, 6, 7])
@pytest.mark.parametrize("use_model", [False, True])
def test_paragraph_limit_counts_outer_sentences_not_parentheticals(nlp, sentence_count, use_model):
    text = " ".join(["The panel (green light) is ready."] * sentence_count)
    report = {"findings": [], "dictionary_evidence": {}}
    counts = []
    checker._record_region_counts(
        report, document.Document(text), document.Region(0, text), text, [],
        nlp if use_model else None, counts,
    )
    assert sum(item["kind"] == "outer" for item in counts) == sentence_count
    assert sum(item["kind"] == "parenthetical" for item in counts) == sentence_count
    assert [item["rule"] for item in report["findings"]] == (
        ["6.6"] if sentence_count > 6 else []
    )


ADDITIONAL_REPORT_CASES = [
    ("hazard", "DAMAGE occurs.", "descriptive", "text"),
    ("seventh-sentence", " ".join(["The panel is green."] * 7), "descriptive", "text"),
    ("two-paragraphs", " ".join(["Open it."] * 4) + "\n\n" + " ".join(["Close it."] * 4), "descriptive", "text"),
    ("bare-list", "- Open it.\n- Read it.\n- Close it", "procedural", "markdown"),
    ("separate-lists", "- Open it.\n- Close it.\n\nIntroduction\n\n1. Read it.\n2. Stop.", "procedural", "markdown"),
    ("trailing-intro", "Steps:   \n\n- Open it.\n- Close it.", "procedural", "markdown"),
    ("missing-intro", "Introduction\n\n- Open it.\n- Close it.", "procedural", "markdown"),
    ("lowercase-list", "Steps:\n\n- open it\n- close it", "procedural", "markdown"),
    ("shifted-sentences", "The lamp is green. Note: Open it when ready.", "procedural", "text"),
    ("abbreviated-count", "Open it (U.S. panels work. Close them.) now.", "procedural", "text"),
]
ADDITIONAL_REPORT_HASHES = {
    "hazard": "2bb8dc3ccbe1c6be74a5388679fbde59411699225730b79969d650865e551b9f",
    "seventh-sentence": "d19433dd1d5f2957385920da67f2be67d71e02b059694e8f1e27f84f851deb2c",
    "two-paragraphs": "e0fbd77dfede39aff189cef76fd0138ebb3b5418bf474cd5b8bbd6b1d815f1a1",
    "bare-list": "322859604fb9312cf49298a91a5484fa8b77bda12c4767cf643447662cf7f77c",
    "separate-lists": "28ee8d39e6c9ebd3e29f635a56788954207a98ca0cf5a116ecc8368ba4248ecd",
    "trailing-intro": "cd616236c10613c3f7e2ed844b16d15113cb09787d68ced438dad13aea3c9f00",
    "missing-intro": "d7add661407be6f7145f5f9b33b19c5d557ca02ac528909ba04bacaa82b32acf",
    "lowercase-list": "5f62a03b9a9320f28e3aef0bef358aead5ff80251b69f2a497d912d9c1a4aaf0",
    "shifted-sentences": "45589963b37d4bac34cd574f75fad3a2eb6c23904d5a9a7025f8eed3511646fd",
    "abbreviated-count": "fe1a90b6d9cab15dcd8fc3a267794e3911e5cddfeb9fa8121dee3af1f0b01399",
}


def report_snapshot(report):
    snapshot = deepcopy(report)
    del snapshot["binding"]
    for field in ("python", "dependencies", "model", "implementation"):
        del snapshot["versions"][field]
    return snapshot


@pytest.mark.parametrize(("name", "text", "text_type", "fmt"), ADDITIONAL_REPORT_CASES,
                         ids=[case[0] for case in ADDITIONAL_REPORT_CASES])
def test_structural_and_hazard_report_regressions(name, text, text_type, fmt, dictionary, nlp):
    report = checker.analyze(text, f"{name}.txt", text_type, fmt, dictionary, {"terms": []}, nlp)
    assert digest(report_snapshot(report)) == ADDITIONAL_REPORT_HASHES[name]
    assert_binding(report, text, f"{name}.txt", text_type, fmt, {}, None)


def test_absent_terms_do_not_stop_other_referents_and_short_forms_are_optional():
    terms = [
        {"term": "missing", "forms": ["missing"], "referent": "missing", "kind": "TN"},
        {"term": "alpha beta gamma delta", "forms": ["alpha beta gamma delta"],
         "referent": "alpha", "kind": "TN"},
        {"term": "other", "forms": ["other"], "referent": "other", "kind": "TN"},
    ]
    doc = document.parse_document("Alpha beta gamma delta.\n\nOther.", "descriptive")
    report = {"findings": [], "dictionary_evidence": {}}
    checker.terminology_checks(report, doc, {"terms": terms})
    assert report == {"findings": [], "dictionary_evidence": {}}
    terms.append({"term": "alternate", "forms": ["alternate"], "referent": "other", "kind": "TN"})
    doc = document.parse_document("Alpha beta gamma delta.\n\nOther alternate.", "descriptive")
    checker.terminology_checks(report, doc, {"terms": terms})
    assert [(finding["rule"], finding["excerpt"], finding["evidence"]) for finding in report["findings"]] == [
        ("1.11", "alternate", terms[2:]),
    ]


def test_partial_token_phrase_uses_expanded_grammatical_head():
    parsed = token_doc(["state-of-the-art"], [0], ["ROOT"], ["NOUN"], ["NN"])
    term = {"term": "state-of", "kind": "TN", "forms": ["state-of"]}
    report = {"findings": [], "dictionary_evidence": {}}
    checker.lexical_checks(report, document.Document(parsed.text), document.Region(0, parsed.text),
                           parsed, SimpleNamespace(index={}, lookup=lambda word: []), {"terms": [term]})
    assert [(finding["rule"], finding["excerpt"], finding["evidence"]) for finding in report["findings"]] == [
        ("1.5", "state-of", [term]),
    ]


@pytest.mark.parametrize(("text", "messages"), [
    ("a", ["Vertical-list item begins with a lowercase letter."]),
    ("Open it;", ["Vertical-list items must not end with a comma or semicolon."]),
    ("Open it OR", ["Check this incomplete list item."]),
])
def test_list_item_shape_and_uppercase_conjunctions(text, messages):
    report = {"findings": [], "dictionary_evidence": {}}
    region = document.Region(9, text, "item")
    checker._check_list_region(report, document.Document("Heading\n\n" + text), region)
    assert [finding["message"] for finding in report["findings"]] == messages
    assert [finding["rule"] for finding in report["findings"]] == ["4.3"]
    assert report["findings"][0]["position"] == {"start": 9, "end": 9 + len(text), "line": 3, "column": 1}


def test_uppercase_candidate_surface_differences_are_casefolded():
    report = {"review_tasks": []}
    checker.meaning_checks(report, "Open module A12.", "MUST OPEN MODULE B13 AFTER INSPECTION.")
    tasks = {task["id"]: task for task in report["review_tasks"]}
    assert tasks["meaning:modality"]["candidate_terms"] == {"must": 1}
    assert tasks["meaning:conditions"]["candidate_terms"] == {"after": 1}
    assert tasks["meaning:identifiers"]["candidate_terms"] == {"b13": 1}


def test_verbatim_masks_only_approved_source_span_and_preserves_length():
    term = {"approval_source": "Synthetic authority"}
    region = document.Region(9, "Read ABC now.")
    report = {"coverage": {"verbatim": []}}
    assert checker._mask_verbatim(report, region, [(5, 8, [("glossary", term)])]) == "Read X   now."
    assert report == {"coverage": {"verbatim": [
        {"start": 14, "end": 17, "approval_source": "Synthetic authority"},
    ]}}


def test_optional_model_fingerprint_is_absent_without_changing_metadata():
    local_model = English()
    local_model.add_pipe("sentencizer")
    report = checker.analyze("Open it.", "blank-model.txt", "descriptive", "text",
                             None, {"terms": []}, local_model)
    assert report["versions"]["model"] == {
        "version": local_model.meta["version"], "name": local_model.meta["name"],
        "spacy": local_model.meta["spacy_version"], "sha256": None,
    }
    assert report["prerequisites"] == ["Strict analysis requires the official dictionary."]


def test_identical_findings_are_deduplicated_without_losing_dictionary_evidence():
    report = {"findings": [], "dictionary_evidence": {}}
    entry = {"id": "synthetic", "headword": "panel"}
    doc = document.Document("panel")
    checker.add_finding(report, doc, "1.3", 0, 5, "Check sense.", evidence=[entry])
    first = deepcopy(report)
    checker.add_finding(report, doc, "1.3", 0, 5, "Check sense.", evidence=[entry])
    assert report == first


def test_implementation_digest_reads_python_resources_with_explicit_utf8(monkeypatch):
    reads = []

    class Resource:
        def __init__(self, name, text):
            self.name = name
            self.text = text

        def read_text(self, encoding=None):
            assert encoding is not None
            assert codecs.lookup(encoding).name == "utf-8"
            reads.append(self.name)
            return self.text

    resources = [
        Resource("alpha.py", "α = 1\n"), Resource("beta.py", "β = 2\n"),
        Resource("notes.txt", "not implementation"), Resource("MODULE.PY", "not selected"),
    ]

    def package_resources(package):
        assert package == "ste100"
        return SimpleNamespace(iterdir=lambda: iter(resources))

    monkeypatch.setattr(checker, "files", package_resources)
    report = checker.analyze("Open it.", "resources.txt", "descriptive", "text",
                             None, {"terms": []}, None)
    assert reads == ["alpha.py", "beta.py"]
    assert report["versions"]["implementation"] == digest({"alpha.py": "α = 1\n", "beta.py": "β = 2\n"})


def test_particle_preceding_verb_keeps_verb_end_in_phrase():
    parsed = token_doc(["off", "switch"], [1, 1], ["prt", "ROOT"],
                       ["ADP", "VERB"], ["RP", "VB"])
    report = {"findings": [], "dictionary_evidence": {}}
    region = document.Region(9, parsed.text)
    checker.grammar_checks(report, document.Document("Heading\n\n" + parsed.text), region, parsed)
    assert [(finding["rule"], finding["excerpt"], finding["position"]) for finding in report["findings"]] == [
        ("9.3", "off switch", {"start": 9, "end": 19, "line": 3, "column": 1}),
    ]


def test_uppercase_procedural_condition_is_not_missed(nlp):
    text = "Open it AFTER inspection."
    report = checker.analyze(text, "condition.txt", "procedural", "text", None, {"terms": []}, nlp)
    findings = [finding for finding in report["findings"] if finding["rule"] == "5.4"]
    assert [(finding["message"], finding["excerpt"]) for finding in findings] == [
        ("Verify prerequisite conditions precede the command and use the necessary separator.", text),
    ]


def test_nested_count_annotations_are_converted_from_document_offsets(nlp):
    text = "Heading\n\nOpen it (A. B. label)."
    counts = []
    report = {"findings": [], "dictionary_evidence": {}}
    units = [{"start": 18, "end": 23}]
    checker.record_counts(report, document.Document(text), text[9:], 9, "procedural", units, nlp, counts)
    assert counts == [
        {"start": 9, "end": len(text), "words": 3, "kind": "outer"},
        {"start": 18, "end": 29, "words": 2, "kind": "parenthetical"},
    ]
    assert report == {"findings": [], "dictionary_evidence": {}}


def test_unquoted_verbatim_term_is_one_count_unit_at_nonzero_region_start(nlp):
    text = "Heading\n\nRead Alpha beta gamma delta now."
    term = {
        "term": "Alpha beta gamma delta", "forms": ["Alpha beta gamma delta"],
        "kind": "TN", "referent": "label", "verbatim": True,
        "approval_source": "Synthetic immutable label authority",
    }
    report = checker.analyze(text, "verbatim.txt", "procedural", "text",
                             None, {"terms": [term]}, nlp)
    assert report["coverage"]["verbatim"] == [
        {"start": 14, "end": 36, "approval_source": term["approval_source"]},
    ]
    assert report["counts"] == [
        {"start": 0, "end": 7, "words": 1, "kind": "outer"},
        {"start": 9, "end": len(text), "words": 3, "kind": "outer"},
    ]


def test_list_group_trailing_whitespace_preserves_valid_introduction_and_ending():
    text = "Steps:  \nOpen it.  \nClose it.  "
    regions = [
        document.Region(0, "Steps:  "),
        document.Region(9, "Open it.  ", "item", list_id=1),
        document.Region(20, "Close it.  ", "item", list_id=1),
    ]
    report = {"findings": [], "dictionary_evidence": {}}
    checker._check_list_groups(report, document.Document(text, regions))
    assert report == {"findings": [], "dictionary_evidence": {}}


def test_inline_region_requires_inline_type_and_source_map():
    text = "Read it."
    doc = document.Document(text)
    paragraph = Token("paragraph_open", "p", 1)
    paragraph.map = [0, 1]
    document._record_inline(doc, text, paragraph, [0, len(text)], [], [], {})
    inline = Token("inline", "", 0)
    document._record_inline(doc, text, inline, [0, len(text)], [], [], {})
    assert doc == document.Document(text)


def test_table_cursor_starts_at_zero_and_advances_for_adjacent_cell_content():
    text = "AB"
    doc = document.Document(text)
    token = Token("inline", "", 0)
    token.map = [0, 1]
    child = Token("text", "", 0)
    child.content = ""
    token.children = [child]
    cursors = {}
    document._record_inline(doc, text, token, [0, 2], ["td_open"], [], cursors)
    assert doc.regions == []
    assert cursors == {(0, 2): 0}
    child.content = "A"
    document._record_inline(doc, text, token, [0, 2], ["td_open"], [], cursors)
    assert doc.regions == [document.Region(0, "A", "cell")]
    assert cursors == {(0, 2): 1}
    child.content = "B"
    document._record_inline(doc, text, token, [0, 2], ["td_open"], [], cursors)
    assert doc.regions == [document.Region(0, "A", "cell"), document.Region(1, "B", "cell")]
    assert cursors == {(0, 2): 2}


def test_analyze_plain_text_does_not_interpret_markdown_layout():
    report = checker.analyze("**Open it.**", "plain.txt", "descriptive", "text", None, {"terms": []}, None)
    assert report["coverage"]["regions"] == [
        {"start": 0, "end": 12, "kind": "paragraph", "text_type": "descriptive"},
    ]
    assert report["counts"] == [
        {"start": 0, "end": 10, "words": 2, "kind": "outer"},
        {"start": 10, "end": 12, "words": 0, "kind": "outer"},
    ]
