"""Strict outcomes: automatic findings plus explicit, content-bound review."""

import platform
import re
from collections import Counter
from importlib.metadata import PackageNotFoundError, version
from importlib.resources import files

from . import __version__
from .data import digest
from .document import count_words, parse_document, sentence_spans
from .rules import BY_ID, RULES, fingerprint

POS_MAP = {
    "NOUN": "n", "PROPN": "n", "VERB": "v", "AUX": "v", "ADJ": "adj",
    "ADV": "adv", "PRON": "pron", "DET": "art", "ADP": "prep",
    "CCONJ": "conj", "SCONJ": "conj",
}
CONTRACTION = re.compile(r"\b\w+(?:n['’]t|['’](?:re|ve|ll|d|m))\b", re.IGNORECASE)
LATIN = re.compile(r"\b(?:e\.g\.|i\.e\.|etc\.)(?=\s|$)", re.IGNORECASE)


def pos_candidates(token):
    if token.pos_ == "DET":
        return {"art"} if token.lower_ in {"a", "an", "the"} else {"adj", "pron"}
    if token.pos_ == "PART":
        return {"prep"} if token.lower_ == "to" else {"adv", "prep"}
    value = POS_MAP.get(token.pos_)
    return {value} if value else set()


def outcome(report):
    if report["prerequisites"]:
        return "blocked", 3
    if any(f["level"] == "violation" for f in report["findings"]):
        return "violations", 1
    if report["coverage"]["unsupported"] or any(
        task["state"] == "pending" for task in report["review_tasks"]
    ):
        return "review-required", 2
    return "checks-and-recorded-review-complete", 0


def add_finding(report, doc, rule, start, end, message, level="review", evidence=None):
    refs = []
    for value in evidence or []:
        if "headword" in value and "id" in value:
            report["dictionary_evidence"][value["id"]] = value
            refs.append({"dictionary_entry": value["id"]})
        else:
            refs.append(value)
    item = {
        "rule": rule, "level": level, "message": message,
        "source": BY_ID[rule].source, "position": doc.position(start, end),
        "excerpt": doc.text[start:end], "evidence": refs,
    }
    item["id"] = digest(item)[:20]
    if not any(f["id"] == item["id"] for f in report["findings"]):
        report["findings"].append(item)


def _phrases(dictionary, glossary):
    phrases = {}
    if dictionary:
        for form in dictionary.index:
            if not form.isalpha():
                phrases.setdefault(form, []).append(("dictionary", dictionary.lookup(form)))
    for term in glossary["terms"]:
        for form in term["forms"] + term.get("short_forms", []):
            phrases.setdefault(form.casefold(), []).append(("glossary", term))
    return phrases


def _phrase_matches(text, phrases):
    occupied = []
    matches = []
    for phrase in sorted(phrases, key=len, reverse=True):
        pattern = r"(?<!\w)" + r"\s+".join(re.escape(p) for p in phrase.split()) + r"(?!\w)"
        for match in re.finditer(pattern, text, re.IGNORECASE):
            if any(match.start() < end and match.end() > start for start, end in occupied):
                continue
            occupied.append(match.span())
            matches.append((match.start(), match.end(), phrases[phrase]))
    return matches


def _check_glossary_phrase(report, doc, begin, finish, term, head):
    expected = "n" if term["kind"] == "TN" else "v"
    actual = POS_MAP.get(head.pos_)
    if actual != expected and not term.get("verbatim"):
        add_finding(report, doc, "1.7" if expected == "n" else "1.13",
                    begin, finish, f"Possible {term['kind']} role mismatch ({head.pos_}).",
                    evidence=[term])
    add_finding(report, doc, "1.5" if expected == "n" else "1.12", begin, finish,
                "Verify category, domain approval, and intended meaning.", evidence=[term])
    if expected == "n" and len(term["term"].split()) > 3:
        add_finding(report, doc, "2.2", begin, finish,
                    "Verify full first occurrence and any shortened form or hyphenation.",
                    evidence=[term])


def _check_dictionary_phrase(report, doc, begin, finish, sources):
    entries = [entry for _, group in sources for entry in group]
    approved = [entry for entry in entries if entry["approved"]]
    add_finding(report, doc, "1.3" if approved else "1.1", begin, finish,
                "Check this phrase's listed sense and grammatical role." if approved else
                "This phrase is not approved; consult its alternatives or an eligible glossary term.",
                "review" if approved else "violation", entries)


def _check_phrase_matches(report, doc, region, parsed, matches):
    for start, end, sources in matches:
        head = parsed.char_span(start, end, alignment_mode="expand").root
        begin, finish = region.start + start, region.start + end
        terms = [value for kind, value in sources if kind == "glossary"]
        if terms:
            _check_glossary_phrase(report, doc, begin, finish, terms[0], head)
        else:
            _check_dictionary_phrase(report, doc, begin, finish, sources)


def _check_identifier_token(report, doc, start, end, token):
    if any(char.isalpha() for char in token.text) and not token.like_num:
        add_finding(report, doc, "1.5", start, end,
                    "Verify this identifier/abbreviation is an eligible, approved technical noun; do not assume approval from its shape.")


def _approved_word_entries(dictionary, token):
    entries = dictionary.lookup(token.text)
    approved = [entry for entry in entries if entry["approved"]]
    # A permitted count-noun plural need not have an explicit extra headword.
    lemma = [entry for entry in dictionary.lookup(token.lemma_) if entry["approved"]]
    plural = token.tag_ in {"NNS", "NNPS"}
    approved += [entry for entry in lemma
                 if entry["pos"] == "n" and entry["plural_allowed"] and plural]
    return entries, approved, lemma


def _check_dictionary_word(report, doc, start, end, token, dictionary):
    entries, approved, lemma = _approved_word_entries(dictionary, token)
    if not approved:
        if lemma:
            add_finding(report, doc, "3.1" if token.pos_ in {"AUX", "VERB"} else "1.4",
                        start, end, "Possible unlisted form; verify the grammatical analysis.",
                        evidence=lemma)
        else:
            add_finding(report, doc, "1.1", start, end,
                        "No approved entry or governed technical term matches this word.",
                        "violation", entries)
        return
    actual = pos_candidates(token)
    if not any(entry["pos"] in actual for entry in approved):
        add_finding(report, doc, "1.2", start, end,
                    f"Possible part-of-speech mismatch: parser predicts {token.pos_}.",
                    evidence=approved)
    # A dictionary sense is not automatically established by a tagger.
    add_finding(report, doc, "1.3", start, end,
                "Verify the listed sense in this technical context.", evidence=approved)


def _check_dictionary_tokens(report, doc, region, parsed, dictionary, matches):
    for token in parsed:
        if any(start <= token.idx < end for start, end, _ in matches):
            continue
        start = region.start + token.idx
        end = start + len(token.text)
        if not token.is_alpha:
            _check_identifier_token(report, doc, start, end, token)
            continue
        _check_dictionary_word(report, doc, start, end, token, dictionary)


def lexical_checks(report, doc, region, parsed, dictionary, glossary):
    if not dictionary:
        return
    matches = _phrase_matches(region.text, _phrases(dictionary, glossary))
    _check_phrase_matches(report, doc, region, parsed, matches)
    _check_dictionary_tokens(report, doc, region, parsed, dictionary, matches)


def _check_verb_forms(report, doc, token, children, auxiliaries, start, end):
    passive = any(child.dep_ in {"auxpass", "nsubjpass"} for child in children)
    if passive:
        add_finding(report, doc, "3.6", start, end,
                    "Possible passive: procedures require active voice; descriptive use requires an unknown agent.")
    if token.tag_ == "VBN" and any(child.lemma_ == "have" for child in auxiliaries):
        add_finding(report, doc, "3.4", start, end,
                    "Possible perfect construction, including modal perfect. Preserve uncertainty when rewriting.")
    if token.tag_ == "VBG":
        add_finding(report, doc, "3.5", start, end,
                    "Verify an eligible technical noun/modifier or separately approved entry; not a verbal -ing use.")
    if token.tag_ == "VBN":
        add_finding(report, doc, "3.3", start, end,
                    "Verify adjectival use and the listed participle form; distinguish passive constructions.")
    if len(auxiliaries) > 1:
        add_finding(report, doc, "3.2", start, end,
                    "Possible complex verb construction; inspect all auxiliaries.")


def _check_verb_particles(report, doc, region, token, children):
    particles = [child for child in children if child.dep_ == "prt"]
    if particles:
        phrase_start = region.start + min(token.idx, *(child.idx for child in particles))
        phrase_end = region.start + max(token.idx + len(token),
                                        *(child.idx + len(child) for child in particles))
        add_finding(report, doc, "9.3", phrase_start, phrase_end,
                    "Possible phrasal verb: verify that this exact phrase and sense are approved.")


def _check_verb_prepositions(report, doc, region, token, children):
    if token.pos_ != "VERB":
        return
    for preposition in (child for child in children if child.dep_ == "prep"):
        begin = region.start + min(token.idx, preposition.idx)
        finish = region.start + max(token.idx + len(token),
                                    preposition.idx + len(preposition))
        add_finding(report, doc, "9.3", begin, finish,
                    "Review verb/preposition usage: literal relationships may be valid, but an idiomatic combined sense requires approval.")


def _check_verb_usage(report, doc, region, token, children):
    particles = [child for child in children if child.dep_ == "prt"]
    if particles:
        _check_verb_particles(report, doc, region, token, children)
    else:
        _check_verb_prepositions(report, doc, region, token, children)


def _check_noun_article(report, doc, token, children, start, end):
    if token.pos_ != "NOUN" or token.tag_ in {"NNS", "NNPS"}:
        return
    determiners = [child for child in children if child.dep_ in {"det", "poss", "nummod"}]
    if not determiners and token.dep_ != "compound":
        add_finding(report, doc, "4.5", start, end,
                    "Check whether this noun needs an article or demonstrative.")


def _check_noun_modifiers(report, doc, region, token):
    if token.pos_ not in {"NOUN", "PROPN"}:
        return
    modifiers = [child for child in token.subtree
                 if child.dep_ in {"compound", "amod"} and child.head in {token, *token.children}]
    if len(modifiers) >= 3:
        begin = region.start + min(token.idx, *(child.idx for child in modifiers))
        finish = region.start + max(token.idx + len(token),
                                    *(child.idx + len(child) for child in modifiers))
        add_finding(report, doc, "2.1", begin, finish,
                    "Possible multi-word noun over three words; check modifiers and the official-term exception.")


def _check_nominalization(report, doc, token, start, end):
    if (token.pos_ == "NOUN"
            and re.search(r"(?:tion|sion|ment|ance|ence|ysis)$", token.text)
            and token.head.lemma_ in {"do", "make", "perform", "conduct"}):
        add_finding(report, doc, "3.7", start, end,
                    "Possible nominalized action; consult the appropriate approved verb.")


def _check_noun_structure(report, doc, region, token, children, start, end):
    _check_noun_article(report, doc, token, children, start, end)
    _check_noun_modifiers(report, doc, region, token)
    _check_nominalization(report, doc, token, start, end)


def _check_explicit_that(report, doc, token, children, start, end):
    if (token.dep_ == "ccomp"
            and token.head.lemma_ in {"show", "recommend", "ensure", "know", "confirm"}
            and not any(child.lower_ == "that" and child.dep_ == "mark" for child in children)):
        add_finding(report, doc, "GR-1", start, end,
                    "Consider an explicit 'that' to show the boundary of this subordinate clause.")


def _check_discourse_token(report, doc, token, children, start, end):
    if token.lower_ == "with":
        add_finding(report, doc, "GR-2", start, end,
                    "Check whether 'with' identifies an instrument, association, or condition unambiguously.")
    if token.pos_ == "PRON" and token.lower_ not in {"you", "we"}:
        add_finding(report, doc, "GR-3", start, end,
                    "Verify this pronoun's approved role and a single clear antecedent.")
    if token.lower_ == "this":
        add_finding(report, doc, "GR-4", start, end,
                    "Check what 'this' refers to; restate the referent if more than one interpretation is possible.")
    if token.lower_ in {"he", "she", "him", "her", "his", "hers", "man", "woman"}:
        add_finding(report, doc, "GR-7", start, end,
                    "Review neutral wording, dictionary eligibility, and any necessary specialized context.")
    if token.tag_ == "POS":
        add_finding(report, doc, "GR-8", start, end,
                    "Verify this possessive's relationship and publication-style requirements.")
    _check_explicit_that(report, doc, token, children, start, end)


def _check_token_grammar(report, doc, region, token):
    start = region.start + token.idx
    end = start + len(token.text)
    children = list(token.children)
    auxiliaries = [child for child in children if child.dep_ in {"aux", "auxpass"}]
    _check_verb_forms(report, doc, token, children, auxiliaries, start, end)
    _check_verb_usage(report, doc, region, token, children)
    _check_noun_structure(report, doc, region, token, children, start, end)
    _check_discourse_token(report, doc, token, children, start, end)


def _check_safety_sentence(report, doc, sentence, start, end):
    if re.match(r"\s*(?:warning|caution|danger|notice|attention)\s*:", sentence.text, re.IGNORECASE):
        prompts = (
            ("7.1", "Verify the signal word matches the actual hazard analysis and applicable domain directive."),
            ("7.2", "Verify this safety instruction leads with a preventive command or prerequisite condition."),
            ("7.3", "Verify the safety passage states the hazard or consequence using established information."),
        )
        for rule, message in prompts:
            add_finding(report, doc, rule, start, end, message)
    elif re.search(r"\b(?:injury|death|explosion|corrosion|damage)\b", sentence.text, re.IGNORECASE):
        add_finding(report, doc, "7.1", start, end,
                    "Possible hazard description without a signal word: establish safety applicability and risk level; do not infer a hazard classification automatically.")


def _check_list_sentence(report, doc, sentence, root, region, start, end):
    if region.kind != "item":
        return
    likely_sentence = root.pos_ == "VERB" or any(child.dep_ == "nsubj" for child in root.children)
    if likely_sentence and not sentence.text.rstrip().endswith("."):
        add_finding(report, doc, "4.3", start, end,
                    "Possible full-sentence list item without a final period; inspect its grammatical structure.")


def _check_procedural_action_sequence(report, doc, sentence, root, start, end):
    if root.tag_ != "VB" or any(child.dep_ == "nsubj" for child in root.children):
        add_finding(report, doc, "5.3", start, end,
                    "Review whether this is an instruction requiring imperative form or an informational statement.")
    if any(token.pos_ == "VERB" and token.dep_ == "conj" for token in sentence):
        add_finding(report, doc, "5.2", start, end,
                    "Possible multiple actions: separate them unless they occur simultaneously.")


def _check_procedural_conditions(report, doc, sentence, start, end):
    if re.search(r"\b(?:if|when|before|after|unless|while)\b", sentence.text, re.IGNORECASE):
        add_finding(report, doc, "5.4", start, end,
                    "Verify prerequisite conditions precede the command and use the necessary separator.")
    if re.match(r"\s*note\b", sentence.text, re.IGNORECASE):
        add_finding(report, doc, "5.5", start, end,
                    "Verify this note provides information, not an instruction.")


def _check_procedural_sentence(report, doc, sentence, root, start, end):
    _check_procedural_action_sequence(report, doc, sentence, root, start, end)
    _check_procedural_conditions(report, doc, sentence, start, end)


def _check_named_entities(report, doc, sentence, region):
    for entity in sentence.ents:
        if entity.label_ in {"PERSON", "ORG", "GPE"} and len(entity) > 1:
            add_finding(report, doc, "8.6", region.start + entity.start_char,
                        region.start + entity.end_char,
                        "Possible multiword proper name: confirm a counting annotation for this span.")


def _check_sentence_grammar(report, doc, region, sentence):
    start = region.start + sentence.start_char
    end = region.start + sentence.end_char
    root = sentence.root
    _check_safety_sentence(report, doc, sentence, start, end)
    _check_list_sentence(report, doc, sentence, root, region, start, end)
    if region.text_type == "procedural" and region.kind not in {"heading", "cell"}:
        _check_procedural_sentence(report, doc, sentence, root, start, end)
    _check_named_entities(report, doc, sentence, region)


def grammar_checks(report, doc, region, parsed):
    for token in parsed:
        _check_token_grammar(report, doc, region, token)
    for sentence in parsed.sents:
        _check_sentence_grammar(report, doc, region, sentence)


def _term_occurrences(doc, term):
    variants = {form.casefold(): [("glossary", term)]
                for form in term["forms"] + term.get("short_forms", [])}
    occurrences = []
    for region in doc.regions:
        occurrences.extend((region.start + start, region.start + end)
                           for start, end, _ in _phrase_matches(region.text, variants))
    return sorted(occurrences)


def _check_term_first_use(report, doc, term, first_occurrence):
    if term["kind"] != "TN" or len(term["term"].split()) <= 3:
        return
    start, end = first_occurrence
    actual = doc.text[start:end].casefold()
    short_forms = {form.casefold() for form in term.get("short_forms", [])}
    if actual in short_forms:
        add_finding(report, doc, "2.2", start, end,
                    "The first detected use is a short form, not the full official name; verify introduction.",
                    evidence=[term])


def _check_referent_names(report, doc, members):
    for term, (start, end) in members[1:]:
        add_finding(report, doc, "1.11", start, end,
                    "Several preferred glossary names identify this referent; establish one consistent name.",
                    evidence=[item[0] for item in members])


def terminology_checks(report, doc, glossary):
    by_referent = {}
    for term in glossary["terms"]:
        occurrences = _term_occurrences(doc, term)
        if not occurrences:
            continue
        by_referent.setdefault(term["referent"], []).append((term, occurrences[0]))
        _check_term_first_use(report, doc, term, occurrences[0])
    for members in by_referent.values():
        _check_referent_names(report, doc, members)


def meaning_checks(report, original, candidate):
    """Detect surface changes for review, never claim semantic equivalence."""
    patterns = {
        "quantities": (
            r"(?<!\w)[+-]?\d+(?:[.,]\d+)*(?:/\d+)?(?!\w)",
            "Numeric values changed. Check quantities, units, ranges, identifiers, and document numbering.",
        ),
        "modality": (
            r"\b(?:may|might|could|can|must|shall|should|will|would|possibly|probably|likely)\b",
            "Modality wording changed. Verify uncertainty, permission, prediction, and obligation were not strengthened or weakened.",
        ),
        "negation": (
            r"\b(?:not|never|no|without|cannot)\b|\b\w+n['’]t\b",
            "Negative wording changed. Verify every prohibition, exclusion, and negative condition.",
        ),
        "conditions": (
            r"\b(?:if|unless|before|after|until|while|when|only|except)\b",
            "Conditional or scope wording changed. Verify timing, prerequisites, exceptions, and limits.",
        ),
        "identifiers": (
            r"\b(?=[A-Za-z0-9_-]*[A-Za-z])(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*\b",
            "Alphanumeric references changed. Verify item IDs, technical names, and source references.",
        ),
    }
    for kind, (pattern, prompt) in patterns.items():
        before = Counter(m.group().casefold() for m in re.finditer(pattern, original, re.IGNORECASE))
        after = Counter(m.group().casefold() for m in re.finditer(pattern, candidate, re.IGNORECASE))
        if before == after:
            continue
        report["review_tasks"].append({
            "id": f"meaning:{kind}", "rule": None, "state": "pending",
            "prompt": prompt, "original_terms": dict(before), "candidate_terms": dict(after),
            "notice": "Surface difference only. Reordering, equivalent wording, and list renumbering need contextual interpretation.",
        })


def counting_spans(text, start, units, nlp):
    masked = list(text)
    for unit in units:
        if start <= unit["start"] and unit["end"] <= start + len(text):
            for index in range(unit["start"] - start, unit["end"] - start):
                if masked[index] in ".!?":
                    masked[index] = "x"
    return sentence_spans("".join(masked), nlp)


def _count_annotations(begin, text, units):
    annotations = [{"start": unit["start"] - begin, "end": unit["end"] - begin}
                   for unit in units
                   if begin <= unit["start"] and unit["end"] <= begin + len(text)]
    return count_words(text, annotations)


def _report_count_findings(report, doc, count, begin, end, kind, text_type):
    for explanation in count.ambiguous:
        add_finding(report, doc, "8.5", begin, end, explanation)
    cap = 20 if text_type == "procedural" else 25
    rule = "5.1" if cap == 20 else "6.3"
    if count.words > cap and text_type != "unclassified":
        label = "Parenthetical sentence" if kind == "parenthetical" else "Sentence"
        add_finding(report, doc, rule, begin, end,
                    f"{label} has {count.words} words; limit {cap}.",
                    "review" if count.ambiguous else "violation")


def _nested_count_items(count, begin, units, nlp):
    nested = []
    for inner_start, _, content in reversed(count.inner):
        offset = begin + inner_start
        for start, end in reversed(counting_spans(content, offset, units, nlp)):
            nested.append((content[start:end], offset + start, "parenthetical"))
    return nested


def _record_one_count(report, doc, text, begin, kind, text_type, units, nlp, counts):
    count = _count_annotations(begin, text, units)
    end = begin + len(text)
    counts.append({"start": begin, "end": end, "words": count.words, "kind": kind})
    _report_count_findings(report, doc, count, begin, end, kind, text_type)
    return _nested_count_items(count, begin, units, nlp)


def record_counts(report, doc, sentence, start, text_type, units, nlp, counts):
    pending = [(sentence, start, "outer")]
    while pending:
        text, begin, kind = pending.pop()
        pending.extend(_record_one_count(report, doc, text, begin, kind,
                                         text_type, units, nlp, counts))


def _dependency_versions():
    dependencies = {}
    missing = []
    for name in ("markdown-it-py", "spacy", "thinc", "numpy"):
        try:
            dependencies[name] = version(name)
        except PackageNotFoundError:
            dependencies[name] = None
            missing.append(f"Required analysis dependency {name} is missing; restore the lockfile.")
    return dependencies, missing


def _base_report(filename, text_type, fmt, dictionary, glossary, nlp, prerequisites):
    dependencies, missing = _dependency_versions()
    report = {
        "schema_version": 1, "engine_version": __version__, "standard": "ASD-STE100 Issue 9",
        "file": filename, "prerequisites": list(prerequisites or []) + missing, "findings": [],
        "review_tasks": [], "rule_outcomes": [], "dictionary_evidence": {},
        "coverage": {"format": fmt, "text_type": text_type, "regions": [], "verbatim": [],
                     "excluded": [], "unsupported": []},
        "versions": {"dictionary": dictionary.hash if dictionary else None,
                     "glossary": digest(glossary), "rules": fingerprint(),
                     "python": platform.python_version(),
                     "dependencies": dependencies,
                     "manifest": digest(dictionary.manifest) if dictionary and hasattr(dictionary, "manifest") else None,
                     "model": {"version": nlp.meta.get("version"), "name": nlp.meta.get("name"),
                               "spacy": nlp.meta.get("spacy_version"),
                               "sha256": getattr(nlp, "_ste100_fingerprint", None)} if nlp else None,
                     "implementation": digest({
                         item.name: item.read_text(encoding="utf-8")
                         for item in files("ste100").iterdir() if item.name.endswith(".py")
                     })},
    }
    return report


def _add_prerequisites(report, doc, dictionary, nlp, config):
    if dictionary is None:
        report["prerequisites"].append("Strict analysis requires the official dictionary.")
    elif not hasattr(dictionary, "manifest"):
        report["prerequisites"].append("The dictionary has not passed official provenance verification.")
    if nlp is None:
        report["prerequisites"].append("Strict analysis requires the pinned local English model.")
    if not doc.regions:
        report["prerequisites"].append("No analyzable prose; an empty or excluded-only document cannot pass.")
    for unit in config.get("counting_units", []):
        if not any(region.start <= unit["start"] and
                   unit["end"] <= region.start + len(region.text) for region in doc.regions):
            report["prerequisites"].append(
                f"Counting unit at offset {unit['start']} is outside a mapped prose region.")


def _literal_matches(region, glossary):
    matches = _phrase_matches(region.text, _phrases(None, glossary))
    return [(start, end, values) for start, end, values in matches
            if any(kind == "glossary" and value.get("verbatim")
                   for kind, value in values)]


def _mask_verbatim(report, region, literal_matches):
    grammar_text = list(region.text)
    for start, end, values in literal_matches:
        grammar_text[start:end] = "X" + " " * (end - start - 1)
        report["coverage"]["verbatim"].append({
            "start": region.start + start, "end": region.start + end,
            "approval_source": next(value["approval_source"]
                                    for kind, value in values if kind == "glossary"),
        })
    return "".join(grammar_text)


def _check_region_patterns(report, doc, region, grammar_text):
    for match in re.finditer(";", grammar_text):
        add_finding(report, doc, "8.1", region.start + match.start(),
                    region.start + match.end(), "Semicolon in prose.", "violation")
    for match in CONTRACTION.finditer(grammar_text):
        add_finding(report, doc, "4.2", region.start + match.start(),
                    region.start + match.end(), "Expand this contraction.", "violation")
    # 's may be possessive or a contracted verb. Never silently choose.
    for match in re.finditer(r"\b\w+['’]s\b", grammar_text):
        add_finding(report, doc, "4.2", region.start + match.start(),
                    region.start + match.end(), "Distinguish a possessive from a contraction.")
    for match in LATIN.finditer(grammar_text):
        add_finding(report, doc, "GR-6", region.start + match.start(),
                    region.start + match.end(), "Prefer clear English to a Latin abbreviation.",
                    "recommendation")


def _region_is_eligible(report, doc, region, nlp):
    if nlp is not None and len(region.text) >= nlp.max_length:
        report["coverage"]["unsupported"].append({
            "start": region.start, "end": region.start + len(region.text),
            "kind": "region-exceeds-local-model-limit",
        })
        report["prerequisites"].append(f"Region at offset {region.start} exceeds the local model limit.")
        return False
    if region.text_type == "unclassified":
        report["prerequisites"].append(f"Unclassified mixed region at offset {region.start}.")
    return True


def _check_list_region(report, doc, region):
    if region.kind != "item":
        return
    start, end = region.start, region.start + len(region.text)
    stripped = region.text.strip()
    if stripped and stripped[0].isalpha() and not stripped[0].isupper():
        add_finding(report, doc, "4.3", start, end,
                    "Vertical-list item begins with a lowercase letter.", "violation")
    if stripped.endswith((",", ";")):
        add_finding(report, doc, "4.3", start, end,
                    "Vertical-list items must not end with a comma or semicolon.", "violation")
    if re.search(r"\b(?:and|or)\s*$", stripped, re.IGNORECASE):
        add_finding(report, doc, "4.3", start, end, "Check this incomplete list item.")


def _record_region_counts(report, doc, region, grammar_text, units, nlp, counts):
    sentences = counting_spans(grammar_text, region.start, units, nlp)
    for begin, end in sentences:
        record_counts(report, doc, region.text[begin:end], region.start + begin,
                      region.text_type, units, nlp, counts)
    paragraph_sentences = len(sentences)
    if region.text_type == "descriptive" and region.kind == "paragraph" and paragraph_sentences > 6:
        add_finding(report, doc, "6.6", region.start, region.start + len(region.text),
                    f"Paragraph has {paragraph_sentences} counting sentences; limit six.", "violation")


def _analyze_region_text(report, doc, region, dictionary, glossary, nlp, config, counts):
    literal_matches = _literal_matches(region, glossary)
    grammar_text = _mask_verbatim(report, region, literal_matches)
    _check_region_patterns(report, doc, region, grammar_text)
    parsed = nlp(region.text) if nlp else None
    if parsed is not None:
        lexical_checks(report, doc, region, parsed, dictionary, glossary)
        grammar_checks(report, doc, region, nlp(grammar_text) if literal_matches else parsed)
    units = list(config.get("counting_units", []))
    units.extend({"start": region.start + start, "end": region.start + end}
                 for start, end, _ in literal_matches)
    _record_region_counts(report, doc, region, grammar_text, units, nlp, counts)
    _check_list_region(report, doc, region)


def _analyze_region(report, doc, region, dictionary, glossary, nlp, config, counts):
    report["coverage"]["regions"].append({
        "start": region.start, "end": region.start + len(region.text),
        "kind": region.kind, "text_type": region.text_type,
    })
    if _region_is_eligible(report, doc, region, nlp):
        _analyze_region_text(report, doc, region, dictionary, glossary, nlp, config, counts)


def _check_list_groups(report, doc):
    lists = {}
    for index, region in enumerate(doc.regions):
        if region.list_id is not None:
            lists.setdefault(region.list_id, []).append((index, region))
    for items in lists.values():
        first_index, first = items[0]
        previous = doc.regions[first_index - 1] if first_index else None
        if previous is None or not previous.text.rstrip().endswith(":"):
            add_finding(report, doc, "4.3", first.start, first.start + len(first.text),
                        "Verify a list introduction ending in a colon; a list without mapped introductory prose needs review.")
        last = items[-1][1]
        if not last.text.rstrip().endswith("."):
            add_finding(report, doc, "4.3", last.start, last.start + len(last.text),
                        "Last vertical-list item must end with a period.", "violation")


def _add_rule_outcomes(report, scopes):
    for rule in RULES:
        applicable = rule.scope in {"all", "safety"} or rule.scope in scopes
        rule_findings = [finding for finding in report["findings"]
                         if finding["rule"] == rule.id]
        state = ("not-applicable" if not applicable else
                 "violation" if any(finding["level"] == "violation" for finding in rule_findings)
                 else "review-required")
        report["rule_outcomes"].append({"rule": rule.id, "state": state, "method": rule.method,
                                        "source": rule.source})
        if applicable:
            report["review_tasks"].append({
                "id": f"rule:{rule.id}", "rule": rule.id, "state": "pending",
                "prompt": f"{rule.title}. Establish applicability, technical meaning, and exceptions.",
                "exception": rule.exception,
            })


def _add_review_tasks(report, doc, config, original, text):
    for finding in report["findings"]:
        if finding["level"] != "violation":
            report["review_tasks"].append({
                "id": finding["id"], "rule": finding["rule"], "state": "pending",
                "prompt": finding["message"], "position": finding["position"],
            })
    if doc.exclusions:
        report["review_tasks"].append({
            "id": "coverage:exclusions", "rule": None, "state": "pending",
            "prompt": "Confirm all excluded code/layout spans are nonprose and contain no instructions to check.",
        })
    if config.get("counting_units"):
        report["review_tasks"].append({
            "id": "coverage:counting-units", "rule": "8.6", "state": "pending",
            "prompt": "Confirm every explicit counting span is an eligible title, label, name, or other Rule 8.6 unit.",
        })
    if report["coverage"]["verbatim"]:
        report["review_tasks"].append({
            "id": "coverage:verbatim", "rule": "1.5", "state": "pending",
            "prompt": "Verify each verbatim span is an immutable reference/quotation with actual authority and eligible TN use, not authored prose hidden from checks.",
        })
    report["review_tasks"].append({
        "id": "meaning-preservation", "rule": None, "state": "pending",
        "prompt": "Compare source and rewrite: facts, modality, obligations, negation, timing, quantities, units, and conditions. Identify any added content. If no rewrite, document that scope.",
    })
    if original is not None:
        meaning_checks(report, original, text)
        report["original_sha256"] = digest(original)


def _finalize_report(report, text, filename, config, fmt, text_type, original):
    report["binding"] = digest({
        "text": text, "file": filename, "config": config, "format": fmt,
        "text_type": text_type, "versions": report["versions"], "engine": __version__,
        "original": digest(original) if original is not None else None,
        "prerequisites": report["prerequisites"], "findings": report["findings"],
        "tasks": report["review_tasks"], "coverage": report["coverage"],
    })
    report["status"], report["exit_code"] = outcome(report)
    report["notice"] = "Automatic checks and recorded contextual review are not independent certification."


def analyze(text, filename, text_type, fmt, dictionary, glossary, nlp,
            prerequisites=None, config=None, original=None):
    config = config or {}
    doc = parse_document(text, text_type, fmt, config.get("sections"))
    report = _base_report(filename, text_type, fmt, dictionary, glossary, nlp, prerequisites)
    report["coverage"].update(excluded=doc.exclusions, unsupported=doc.unsupported)
    _add_prerequisites(report, doc, dictionary, nlp, config)
    counts = []
    for region in doc.regions:
        _analyze_region(report, doc, region, dictionary, glossary, nlp, config, counts)
    _check_list_groups(report, doc)
    terminology_checks(report, doc, glossary)
    report["counts"] = counts
    scopes = {r.text_type for r in doc.regions}
    _add_rule_outcomes(report, scopes)
    _add_review_tasks(report, doc, config, original, text)
    _finalize_report(report, text, filename, config, fmt, text_type, original)
    return report


def review_template(report):
    return {
        "schema_version": 1, "binding": report["binding"],
        "reviewer": "", "reviewer_type": "",
        "decisions": [{"id": t["id"], "decision": "", "evidence": ""}
                      for t in report["review_tasks"]],
    }


def _validate_review_header(report, review):
    from .data import nonempty, require
    require(isinstance(review, dict) and review.get("schema_version") == 1, "Expected review schema 1.")
    require(review.get("binding") == report["binding"], "Review is stale or belongs to different input/configuration.")
    require(nonempty(review.get("reviewer")) and nonempty(review.get("reviewer_type"))
            and review["reviewer_type"] in {"human", "agent"},
            "Review needs an identified human or agent reviewer.")
    decisions = review.get("decisions")
    require(isinstance(decisions, list), "Review decisions must be a list.")
    return decisions


def _apply_review_decisions(report, decisions):
    tasks = {task["id"]: task for task in report["review_tasks"]}
    seen = set()
    for item in decisions:
        identifier, choice = _validate_review_decision(item, tasks, seen)
        if choice == "violation":
            report["findings"].append({
                "id": f"review:{identifier}", "rule": tasks[identifier]["rule"],
                "level": "violation", "message": item["evidence"],
                "position": tasks[identifier].get("position"), "excerpt": "", "evidence": [],
                "source": "Recorded contextual review",
            })
    return tasks


def _validate_review_decision(item, tasks, seen):
    from .data import nonempty, require
    require(isinstance(item, dict), "Review decision must be an object.")
    identifier = item.get("id")
    require(nonempty(identifier) and identifier in tasks and identifier not in seen,
            "Unknown or duplicate review task.")
    choice = item.get("decision")
    require(nonempty(choice) and choice in {"satisfied", "exception", "not-applicable", "violation", "not-adopted"},
            f"Invalid review decision for {identifier}.")
    require(nonempty(item.get("evidence")), f"Review evidence required for {identifier}.")
    require(choice != "not-adopted" or (tasks[identifier]["rule"] or "").startswith("GR-"),
            "Only a recommendation can be marked not-adopted.")
    seen.add(identifier)
    tasks[identifier].update(state=choice, evidence=item["evidence"])
    return identifier, choice


def _update_review_rule_states(report, tasks):
    # Missing decisions remain pending, never implicitly accepted.
    for rule in report["rule_outcomes"]:
        task = tasks.get(f"rule:{rule['rule']}")
        if task and task["state"] != "pending" and rule["state"] != "violation":
            rule["state"] = task["state"]
        if any(f["rule"] == rule["rule"] and f["level"] == "violation" for f in report["findings"]):
            rule["state"] = "violation"


def apply_review(report, review):
    decisions = _validate_review_header(report, review)
    tasks = _apply_review_decisions(report, decisions)
    _update_review_rule_states(report, tasks)
    report["reviewer"] = {"name": review["reviewer"], "type": review["reviewer_type"]}
    report["status"], report["exit_code"] = outcome(report)
    return report
