import copy

import pytest

from ste100.checker import analyze, apply_review, review_template
from ste100.data import DataError
from ste100.rules import RULES, inventory


def run(text, nlp=None, **options):
    return analyze(text, "fixture.txt", options.pop("text_type", "descriptive"),
                   options.pop("fmt", "text"), options.pop("dictionary", None),
                   options.pop("glossary", {"schema_version": 1, "terms": []}),
                   nlp, **options)


def test_exact_inventory():
    assert len([r for r in RULES if not r.id.startswith("GR")]) == 53
    assert len([r for r in RULES if r.id.startswith("GR")]) == 8
    assert len({r.id for r in RULES}) == 61
    assert all(item["source"] and item["test"] and item["review"] for item in inventory())


@pytest.mark.parametrize("rule", RULES, ids=lambda r: r.id)
def test_every_rule_has_review_path(rule, nlp):
    kind = rule.scope if rule.scope in {"procedural", "descriptive"} else "descriptive"
    result = run("Open the panel.", nlp, text_type=kind)
    assert any(t["id"] == f"rule:{rule.id}" and t["state"] == "pending" for t in result["review_tasks"])


@pytest.mark.parametrize(("kind", "count", "violates"), [
    ("procedural", 20, False), ("procedural", 21, True),
    ("descriptive", 25, False), ("descriptive", 26, True),
])
def test_exact_sentence_limits(kind, count, violates, nlp):
    result = run(" ".join(["word"] * count) + ".", nlp, text_type=kind)
    rule = "5.1" if kind == "procedural" else "6.3"
    assert any(f["rule"] == rule and f["level"] == "violation" for f in result["findings"]) == violates


@pytest.mark.parametrize(("number", "violates"), [(6, False), (7, True)])
def test_exact_paragraph_limits(number, violates, nlp):
    result = run(" ".join(["The panel is green."] * number), nlp)
    assert any(f["rule"] == "6.6" for f in result["findings"]) == violates


def test_multiline_sentence_not_reset_at_newline(nlp):
    result = run(" ".join(["word"] * 15) + "\n" + " ".join(["word"] * 11) + ".", nlp)
    assert any(f["rule"] == "6.3" for f in result["findings"])


def test_parenthetical_limit_checked_separately(nlp):
    result = run("Open it (" + " ".join(["word"] * 21) + ").", nlp, text_type="procedural")
    assert result["counts"][0]["words"] == 3
    assert any(f["rule"] == "5.1" and "Parenthetical" in f["message"] for f in result["findings"])


def test_modal_perfect_is_not_exempt(nlp):
    result = run("The task may have failed.", nlp)
    assert any(f["rule"] == "3.4" for f in result["findings"])


def test_known_passive_always_requires_review(nlp):
    result = run("The panel was opened by the operator.", nlp)
    assert any(f["rule"] == "3.6" for f in result["findings"])


def test_semicolon_source_offset(nlp):
    text = "# Heading\n\nOpen **the panel**; close it."
    result = run(text, nlp, fmt="markdown")
    finding = next(f for f in result["findings"] if f["rule"] == "8.1")
    assert finding["position"]["start"] == text.index(";")
    assert finding["position"]["line"] == 3


def test_lexical_unknown_and_disallowed_sense_review(nlp, dictionary):
    result = run("Open the panel. Badword.", nlp, dictionary=dictionary)
    assert any(f["rule"] == "1.1" and f["level"] == "violation" for f in result["findings"])
    assert any(f["rule"] == "1.3" and f["evidence"] for f in result["findings"])


def test_plural_allowed(nlp, dictionary):
    result = run("Open the panels.", nlp, dictionary=dictionary)
    assert not any(f["rule"] == "1.1" for f in result["findings"])


def test_approved_phrase_is_not_blanket_rejected(nlp, dictionary):
    result = run("Put on the panel.", nlp, dictionary=dictionary)
    assert not any(f["rule"] == "1.1" for f in result["findings"])
    assert any(f["rule"] == "1.3" and "phrase" in f["message"] for f in result["findings"])


def test_no_marketing_or_synonym_house_rule(nlp):
    result = run("Check the robust module. Verify the panel.", nlp)
    assert all(f["rule"] not in {"marketing-adjective", "synonym-rotation"} for f in result["findings"])
    assert any(t["rule"] == "9.4" for t in result["review_tasks"])


def complete_review(result):
    template = review_template(result)
    template.update(reviewer="Test reviewer", reviewer_type="human")
    for decision in template["decisions"]:
        decision.update(decision="satisfied", evidence="Synthetic fixture review only.")
    return template


def test_zero_findings_still_requires_review():
    result = run("Open it.")
    # Exercise result aggregation separately from unavailable official prerequisites.
    result["prerequisites"] = []
    from ste100.checker import outcome
    result["status"], result["exit_code"] = outcome(result)
    assert result["status"] == "review-required"
    assert result["exit_code"] == 2


def test_review_complete_not_certification():
    result = run("Open it.")
    result["prerequisites"] = []
    apply_review(result, complete_review(result))
    assert result["exit_code"] == 0
    assert "not independent certification" in result["notice"]


def test_cannot_review_away_semicolon():
    result = run("Open it; close it.")
    result["prerequisites"] = []
    apply_review(result, complete_review(result))
    assert result["exit_code"] == 1


def test_missing_data_blocks_even_complete_review():
    result = run("Open it.", prerequisites=["Official dictionary missing."])
    apply_review(result, complete_review(result))
    assert result["exit_code"] == 3


def test_stale_review_rejected():
    old = run("Open it.")
    new = run("Close it.")
    with pytest.raises(DataError, match="stale"):
        apply_review(new, complete_review(old))


def test_config_edits_invalidate_reviews():
    first = run("Open it.", config={"directives": ["Reference A"]})
    second = run("Open it.", config={"directives": ["Reference B"]})
    assert first["binding"] != second["binding"]


def test_partial_review_never_passes():
    result = run("Open it.")
    result["prerequisites"] = []
    template = complete_review(result)
    template["decisions"] = template["decisions"][:1]
    apply_review(result, template)
    assert result["exit_code"] == 2


@pytest.mark.parametrize("change", ["blank-evidence", "duplicate", "unknown", "not-adopted"])
def test_malformed_review_rejected(change):
    result = run("Open it.")
    template = complete_review(result)
    if change == "blank-evidence":
        template["decisions"][0]["evidence"] = ""
    elif change == "duplicate":
        template["decisions"].append(copy.deepcopy(template["decisions"][0]))
    elif change == "unknown":
        template["decisions"][0]["id"] = "absent"
    else:
        template["decisions"][0]["decision"] = "not-adopted"
    with pytest.raises(DataError):
        apply_review(result, template)


def test_mixed_missing_classification_blocked():
    assert run("Open it.", text_type="mixed")["exit_code"] == 3


def test_unsupported_markup_never_passes():
    result = run("<b>Open it.</b>", fmt="markdown")
    apply_review(result, complete_review(result))
    assert result["exit_code"] != 0


def test_code_exclusion_requires_review():
    result = run("Open `panel`.", fmt="markdown")
    assert any(t["id"] == "coverage:exclusions" for t in result["review_tasks"])


def test_empty_document_is_not_a_pass():
    assert run("")["exit_code"] == 3


def test_vertical_list_counts_do_not_merge(nlp):
    result = run("Check these:\n\n- The panel\n- The lamp.", nlp, fmt="markdown")
    assert [count["words"] for count in result["counts"]] == [2, 2, 2]


def test_list_rules_are_enforced(nlp):
    result = run("Items:\n\n- the panel,\n- The lamp", nlp, fmt="markdown")
    assert sum(f["rule"] == "4.3" and f["level"] == "violation" for f in result["findings"]) == 3


def test_library_cannot_skip_missing_prerequisites():
    result = run("Open it.")
    apply_review(result, complete_review(result))
    assert result["exit_code"] == 3


def test_unverified_dictionary_stays_blocked(nlp, dictionary):
    result = run("Open the panel.", nlp, dictionary=dictionary)
    apply_review(result, complete_review(result))
    assert result["exit_code"] == 3


def test_immutable_reference_needs_governed_scope_review(nlp):
    glossary = {"schema_version": 1, "terms": [{
        "term": "Wait; don't stop", "kind": "TN", "category": 10,
        "forms": ["Wait; don't stop"], "short_forms": [],
        "meaning": "A synthetic fixed label.", "approval_source": "Synthetic label source",
        "domain": "tests", "referent": "label", "verbatim": True,
    }]}
    result = run('Read "Wait; don\'t stop".', nlp, glossary=glossary)
    assert not any(f["rule"] in {"8.1", "4.2"} for f in result["findings"])
    assert result["counts"][0]["words"] == 2
    assert any(t["id"] == "coverage:verbatim" for t in result["review_tasks"])


def test_quotes_alone_do_not_silence_violations(nlp):
    result = run('Read "Wait; don\'t stop".', nlp)
    assert any(f["rule"] == "8.1" for f in result["findings"])
    assert any(f["rule"] == "4.2" for f in result["findings"])


def test_ner_names_request_counting_review(nlp):
    result = run("Visit New York City.", nlp)
    assert any(f["rule"] == "8.6" for f in result["findings"])


def test_counting_annotations_require_review(nlp):
    result = run("Visit New Example City.", nlp, config={
        "counting_units": [{"start": 6, "end": 22, "kind": "proper-name", "evidence": "Synthetic place"}]
    })
    assert result["counts"][0]["words"] == 2
    assert any(t["id"] == "coverage:counting-units" for t in result["review_tasks"])


def test_nlp_model_change_invalidates_review_binding(nlp):
    first = run("Open it.", nlp)
    previous = nlp._ste100_fingerprint
    nlp._ste100_fingerprint = "different"
    try:
        second = run("Open it.", nlp)
    finally:
        nlp._ste100_fingerprint = previous
    assert first["binding"] != second["binding"]


def test_nested_parenthetical_sentences_are_checked(nlp):
    text = "Open it (check the panel (" + " ".join(["word"] * 21) + "))."
    result = run(text, nlp, text_type="procedural")
    assert any(c["words"] == 21 and c["kind"] == "parenthetical" for c in result["counts"])
    assert any(f["rule"] == "5.1" and "Parenthetical" in f["message"] for f in result["findings"])


def test_counting_unit_outside_prose_blocks(nlp):
    result = run("`raw code`\n\nOpen it.", nlp, fmt="markdown",
                 config={"counting_units": [{"start": 0, "end": 10}]})
    assert any("outside a mapped" in error for error in result["prerequisites"])


def test_numbered_reference_does_not_change_cap(nlp):
    text = "Check No. 2 bearing."
    result = run(text, nlp, text_type="procedural")
    assert result["counts"][0]["words"] == 3


def test_noun_verb_role_restrictions(nlp, dictionary):
    glossary = {"schema_version": 1, "terms": [{
        "term": "frobnicate", "kind": "TV", "category": 2, "forms": ["frobnicate", "frobnication"],
        "meaning": "Synthetic computing process.", "approval_source": "Test",
        "domain": "tests", "referent": "process",
    }]}
    result = run("The frobnication is complete.", nlp, dictionary=dictionary, glossary=glossary)
    assert any(f["rule"] == "1.13" for f in result["findings"])


def test_large_region_has_explicit_blocker(nlp):
    old = nlp.max_length
    nlp.max_length = 5
    try:
        result = run("Open the panel.", nlp)
    finally:
        nlp.max_length = old
    assert result["exit_code"] == 3
    assert result["coverage"]["unsupported"][0]["kind"] == "region-exceeds-local-model-limit"


@pytest.mark.parametrize(("text", "rule"), [
    ("Install the panel with the red bolts.", "GR-2"),
    ("Put the panel beside the cover. Check it.", "GR-3"),
    ("This can cause damage.", "GR-4"),
    ("The manufacturer recommends you open the cover.", "GR-1"),
    ("The operator's tools are ready.", "GR-8"),
    ("She opens the panel.", "GR-7"),
    ("WARNING: Keep your hands away from the blade. The blade can cause injury.", "7.1"),
    ("CAUTION: Do not drop the panel. It can break.", "7.3"),
])
def test_additional_contextual_detectors(text, rule, nlp):
    result = run(text, nlp)
    assert any(f["rule"] == rule for f in result["findings"])


def test_full_sentence_list_item_punctuation_needs_review(nlp):
    result = run("Do these steps:\n\n- Open the panel\n- Close the panel.", nlp,
                 text_type="procedural", fmt="markdown")
    assert any(f["rule"] == "4.3" and "full-sentence" in f["message"] for f in result["findings"])


def test_short_technical_name_before_introduction(nlp):
    term = {
        "term": "long synthetic official valve assembly", "kind": "TN", "category": 1,
        "forms": ["long synthetic official valve assembly"], "short_forms": ["valve assembly"],
        "referent": "assembly", "domain": "test", "approval_source": "test",
        "meaning": "Synthetic test term.",
    }
    result = run("Open the valve assembly.", nlp, glossary={"schema_version": 1, "terms": [term]})
    assert any(f["rule"] == "2.2" and "first detected use" in f["message"] for f in result["findings"])


def test_equivalent_glossary_names_are_reviewed(nlp):
    common = {"kind": "TN", "category": 19, "referent": "queue", "domain": "test",
              "approval_source": "test", "meaning": "Synthetic queue."}
    terms = [{**common, "term": name, "forms": [name]} for name in ("job queue", "task queue")]
    result = run("Check the job queue. Check the task queue.", nlp,
                 glossary={"schema_version": 1, "terms": terms})
    assert any(f["rule"] == "1.11" for f in result["findings"])


def test_prepositional_verb_candidate_is_not_a_blanket_ban(nlp):
    result = run("Look into the failure.", nlp)
    assert any(f["rule"] == "9.3" and f["level"] == "review" for f in result["findings"])
    assert not any(f["rule"] == "9.3" and f["level"] == "violation" for f in result["findings"])


def test_possible_hazard_without_signal_word_is_reviewed(nlp):
    result = run("The blade can cause injury.", nlp)
    assert any(f["rule"] == "7.1" and "without a signal word" in f["message"] for f in result["findings"])


@pytest.mark.parametrize(("original", "candidate", "kind"), [
    ("Wait 10 seconds.", "Wait 5 seconds.", "quantities"),
    ("The task may fail.", "The task fails.", "modality"),
    ("Do not open it.", "Open it.", "negation"),
    ("If the lamp is green, open it.", "Open it.", "conditions"),
    ("Check A12.", "Check A13.", "identifiers"),
])
def test_rewrite_surface_risks_have_specific_review(original, candidate, kind, nlp):
    result = run(candidate, nlp, original=original)
    task = next(t for t in result["review_tasks"] if t["id"] == f"meaning:{kind}")
    assert task["state"] == "pending"
    assert task["original_terms"] != task["candidate_terms"]


def test_unchanged_surface_does_not_prove_semantics(nlp):
    text = "The task may fail."
    result = run(text, nlp, original=text)
    assert not any(t["id"].startswith("meaning:") for t in result["review_tasks"])
    assert any(t["id"] == "meaning-preservation" for t in result["review_tasks"])
