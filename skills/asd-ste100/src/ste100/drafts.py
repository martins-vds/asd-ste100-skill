"""Lossless, queryable field drafts, deliberately separate from reviewed dictionaries."""

import re
from collections import Counter, defaultdict

from .data import POS, digest, nonempty, require, string_list
from .ingest import HEADWORD, validate_candidate_source

NOTE = re.compile(
    r"^(?:do not\b|never\b|use only\b|only use\b|you can\b|for other\b|"
    r"refer to\b|note:|help:|use this\b|do not use\b)", re.IGNORECASE,
)
ALTERNATIVE = re.compile(r"([A-Z][A-Z0-9 '/-]*?)\s*\((n|v|adj|adv|pron|art|prep|conj|TN|TV)\)")


def column_lines(lines, column):
    return [line["columns"][column] for line in lines if line["columns"][column]]


def ordered_unique(values):
    return list(dict.fromkeys(values))


def blocks(lines):
    """Preserve numbered definitions as blocks; do not infer senses from examples."""
    result = []
    for line in lines:
        if re.match(r"^\d+\.\s", line) or not result:
            result.append(line)
        else:
            result[-1] += " " + line
    return result


def _validate_sources(candidate, extraction):
    require(isinstance(candidate, dict) and candidate.get("kind") == "entry-review-candidate",
            "Expected source-linked entry candidate.")
    require(candidate.get("candidate_sha256") == digest({
        key: value for key, value in candidate.items() if key != "candidate_sha256"
    }), "Candidate checksum mismatch.")
    require(candidate.get("extraction_sha256") == digest(extraction), "Extraction checksum mismatch.")
    require(candidate.get("source_sha256") == extraction.get("source_sha256"),
            "Source PDF checksums differ.")
    return validate_candidate_source(candidate, extraction)


def _page_records(extraction, candidate):
    pages = {}
    for page in extraction["pages"]:
        require(page["pdf_page"] not in pages, "Duplicate extracted page.")
        label = re.search(r"\bPage\s+(2-1-[A-Z]\d+)\b", page.get("text") or "")
        pages[page["pdf_page"]] = {
            "pdf_page": page["pdf_page"],
            "printed_page": label.group(1) if label else None,
            "extraction_page_sha256": digest(page),
            "review_state": "unreviewed",
        }
    require(set(pages) == {p["pdf_page"] for p in candidate["pages"]},
            "Candidate and extraction page coverage differ.")
    return pages


def _entry_columns(item, pages):
    lines = item["source_lines"]
    require(bool(lines) and all(
        line["pdf_page"] in pages and len(line["columns"]) == 4
        and all(isinstance(value, str) for value in line["columns"])
        for line in lines
    ), "Malformed candidate source lines.")
    columns = [column_lines(lines, index) for index in range(4)]
    heading = HEADWORD.match(" ".join(columns[0]))
    require(heading is not None and heading.groups() == (
        item["suggested_headword"], item["suggested_pos"]
    ), f"{item['candidate_id']}: source heading differs from candidate.")
    return lines, columns, heading


def _headword_fields(display, columns):
    primary = re.sub(r"\s*\([^)]*\)", "", display).strip()
    issues = []
    if "- " in primary:
        compact = primary.replace("- ", "")
        hyphenated = primary.replace("- ", "-")
        example_text = " ".join(columns[2] + columns[3])
        supported = [
            spelling for spelling in (compact, hyphenated)
            if re.search(r"(?<!\w)" + re.escape(spelling) + r"(?!\w)", example_text, re.IGNORECASE)
        ]
        primary = supported[0] if len(supported) == 1 else hyphenated
        message = (
            "Wrapped headword normalized using an example spelling; verify source hyphenation."
            if len(supported) == 1 else
            "Wrapped headword hyphenation is ambiguous; retained hyphen, verify source spelling."
        )
        issues.append(message)
    forms = [primary]
    if "(" in display:
        issues.append("Parenthetical headword qualifier/variant requires interpretation.")
        qualifier = re.search(r"\(([^)]+)\)", display)
        if qualifier:
            alternative = re.fullmatch(r"or\s+([A-Z][A-Z '-]*)", qualifier.group(1))
            if alternative:
                forms.append(alternative.group(1))
    return primary, forms, issues


def _form_fields(columns, heading, approved):
    # The heading was matched on space-joined lines; newline joining keeps the same offsets.
    tail = "\n".join(columns[0])[heading.end():]
    tail_lines = [text.strip() for text in tail.split("\n") if text.strip()]
    form_lines = []
    forms = []
    if approved:
        for text in tail_lines:
            if not re.fullmatch(r"[A-Z ,()'-]+|[A-Z ,()'-]*also [A-Z ,()'-]+", text):
                break
            form_lines.append(text)
            for token in re.split(r"[,()]", text):
                token = re.sub(r"^\s*also\s+", "", token).strip()
                if re.fullmatch(r"[A-Z][A-Z '-]*", token):
                    forms.append(token)
    return form_lines, forms, tail_lines[len(form_lines):]


def _meaning_parts(meanings):
    note_start = next((index for index, text in enumerate(meanings) if NOTE.match(text)),
                      len(meanings))
    meaning_lines = meanings[:note_start]
    note_lines = meanings[note_start:]
    return meaning_lines, note_lines


def _alternative_fields(meanings, approved):
    alternatives = []
    if not approved:
        for match in ALTERNATIVE.finditer(" ".join(meanings)):
            alternatives.append({"text": match.group(1).strip(), "role": match.group(2)})
    return alternatives


def _meaning_issues(meanings, note_lines, word_notes, alternatives, approved, issues):
    if word_notes.strip() and not re.match(
        r"^(?:No other\b|Use\b|Do not\b|Never\b)", word_notes, re.IGNORECASE
    ):
        issues.append("Unlabelled first-column text may be a supplementary phrase; verify boundary.")
    if not meanings:
        issues.append("Meaning/alternatives column is empty.")
    if note_lines:
        issues.append("Definition/alternative versus help-note split is heuristic; consult raw column.")
    if not approved and not alternatives:
        issues.append("No POS-labelled alternative parsed; consult complete alternatives source.")


def _meaning_fields(columns, approved, word_notes, issues):
    meanings = columns[1]
    meaning_lines, note_lines = _meaning_parts(meanings)
    alternatives = _alternative_fields(meanings, approved)
    restrictions = []
    if note_lines:
        restrictions.append(" ".join(note_lines))
    if word_notes.strip():
        restrictions.append(word_notes.strip())
    _meaning_issues(meanings, note_lines, word_notes, alternatives, approved, issues)
    return meanings, meaning_lines, note_lines, alternatives, restrictions


def _source_entry_issues(item, lines, pages):
    source_pages = ordered_unique(line["pdf_page"] for line in lines)
    issues = []
    if len(source_pages) > 1:
        issues.append("Cross-page entry continuation; verify every cited page.")
    if item["suggested_pos"] == "n":
        issues.append("Noun plural eligibility requires the standard and entry restrictions, not inference.")
    for page in source_pages:
        if pages[page]["printed_page"] is None:
            issues.append(f"Printed page label not recognized on PDF page {page}.")
    return source_pages, issues


def _entry_draft(item, pages):
    lines, columns, heading = _entry_columns(item, pages)
    display = item["suggested_headword"]
    primary, forms, issues = _headword_fields(display, columns)
    approved = item["suggested_approved"]
    form_lines, extracted_forms, note_tail = _form_fields(columns, heading, approved)
    forms.extend(extracted_forms)
    word_notes = " ".join(note_tail).strip()
    meanings, meaning_lines, note_lines, alternatives, restrictions = _meaning_fields(
        columns, approved, word_notes, issues
    )
    source_pages, source_issues = _source_entry_issues(item, lines, pages)
    issues.extend(source_issues)
    return {
        "id": item["candidate_id"],
        "headword_display": display, "headword": primary,
        "pos": item["suggested_pos"], "approval_guess": approved,
        "forms": ordered_unique(forms), "forms_source": form_lines,
        "senses": blocks(meaning_lines) if approved else [],
        "restrictions": restrictions,
        "notes": ([word_notes.strip()] if word_notes.strip() else []) + blocks(note_lines),
        "alternatives": ordered_unique(
            f"{alternative['text']} ({alternative['role']})" for alternative in alternatives
        ),
        "alternatives_source": " ".join(meanings) if not approved else "",
        "approved_examples": "\n".join(columns[2]),
        "nonapproved_examples": "\n".join(columns[3]),
        "raw_columns": ["\n".join(column) for column in columns],
        "source_lines": lines,
        "source": {
            "pdf_page": source_pages[0],
            "printed_page": pages[source_pages[0]]["printed_page"],
            "pdf_pages": source_pages,
            "printed_pages": [pages[page]["printed_page"] for page in source_pages],
        },
        "field_state": "extracted-unverified",
        "plural_policy": "requires-standard-and-entry-review",
        "issues": issues, "review": {"decision": "", "evidence": "", "entry": None},
    }


def enrich(candidate, extraction):
    """Extract every column into field drafts without granting source approval."""
    _validate_sources(candidate, extraction)
    pages = _page_records(extraction, candidate)
    entries = [_entry_draft(item, pages) for item in candidate["entries"]]
    packet = {
        "schema_version": 1, "edition": 9, "kind": "dictionary-field-drafts",
        "verification": "unreviewed", "distribution": "local-only",
        "notice": "Complete field extraction for inspection; not an approved dictionary or compliance result.",
        "source_sha256": candidate["source_sha256"],
        "candidate_sha256": candidate["candidate_sha256"],
        "extraction_sha256": candidate["extraction_sha256"],
        "pages": list(pages.values()), "entries": entries,
        "unassigned": candidate["unassigned"],
    }
    packet["draft_sha256"] = digest(packet)
    return packet


def _validate_packet_header(packet):
    require(isinstance(packet, dict) and packet.get("kind") == "dictionary-field-drafts"
            and packet.get("schema_version") == 1 and packet.get("edition") == 9,
            "Expected Issue 9 field drafts.")
    require(packet.get("draft_sha256") == digest({
        key: value for key, value in packet.items() if key != "draft_sha256"
    }), "Field-draft checksum mismatch.")
    require(packet.get("verification") == "unreviewed" and packet.get("distribution") == "local-only",
            "Field drafts must remain unreviewed and local-only.")
    entries = packet.get("entries")
    require(isinstance(entries, list) and bool(entries), "Field drafts need entries.")
    require(len({entry["id"] for entry in entries}) == len(entries), "Duplicate field-draft IDs.")
    return entries


def _validate_entry_identity(entry):
    require(nonempty(entry.get("headword")) and entry.get("field_state") == "extracted-unverified",
            "Draft headword or field state missing.")
    require(type(entry.get("approval_guess")) is bool, "Approval guess must be boolean.")
    require(entry.get("pos") in POS, "Field draft has invalid POS.")
    require(string_list(entry.get("forms")) and bool(entry["forms"]),
            "Draft requires explicit source form candidates.")


def _validate_entry_fields(entry):
    for key in ("senses", "restrictions", "notes", "alternatives", "forms_source", "issues"):
        require(string_list(entry.get(key)), f"Draft {key} must be a string list.")
    for key in ("alternatives_source", "approved_examples", "nonapproved_examples"):
        require(isinstance(entry.get(key), str), f"Draft {key} must be text.")


def _validate_entry_source(entry):
    require(entry.get("review") == {"decision": "", "evidence": "", "entry": None},
            "Do not put manual decisions in untouched field drafts; use a separate review packet.")
    require(entry["raw_columns"] == [
        "\n".join(column_lines(entry["source_lines"], column)) for column in range(4)
    ], f"{entry['id']}: raw columns lost source content.")


def _validate_entry(entry):
    _validate_entry_identity(entry)
    _validate_entry_fields(entry)
    _validate_entry_source(entry)


def validate_packet(packet):
    entries = _validate_packet_header(packet)
    for entry in entries:
        _validate_entry(entry)
    return packet


class DraftIndex:
    """Inspect draft terms efficiently without representing them as approved data."""

    def __init__(self, packet):
        self.packet = validate_packet(packet)
        self.index = {}
        for entry in packet["entries"]:
            for name in ordered_unique([
                entry["headword"].casefold(), entry["headword_display"].casefold(),
                *(form.casefold() for form in entry["forms"]),
            ]):
                self.index.setdefault(name, []).append(entry)

    def lookup(self, query):
        require(nonempty(query), "Lookup needs a nonempty query.")
        return self.index.get(query.casefold(), [])


def lookup(packet, query):
    return DraftIndex(packet).lookup(query)


def _entry_totals(entries):
    approved = Counter(entry["approval_guess"] for entry in entries)
    by_name = defaultdict(list)
    by_page = Counter()
    for entry in entries:
        by_name[(entry["approval_guess"], entry["headword_display"].casefold())].append(entry["id"])
        by_page[entry["source"]["pdf_page"]] += 1
    return approved, by_name, by_page


def _source_metrics(extraction, geometry, entry_count):
    pos_markers = 0
    body_words = 0
    for page in extraction["pages"]:
        columns = (geometry.get("even_page_columns", geometry["columns"])
                   if page["pdf_page"] % 2 == 0 else geometry["columns"])
        for word in page["words"]:
            if geometry["body_top"] <= word["top"] < geometry["body_bottom"]:
                body_words += 1
                if word["x0"] < columns[0] and re.search(
                    r"(?:^|\s)\((?:n|v|adj|adv|pron|art|prep|conj|prefix)\),?(?:$|\s)", word["text"]
                ):
                    pos_markers += 1
    return pos_markers, body_words, [] if pos_markers == entry_count else [
        {"markers": pos_markers, "entries": entry_count}
    ]


def _missing_fields(entries, pages, pos_marker_mismatches):
    missing = {
        "empty_meanings": [entry["id"] for entry in entries
                           if entry["approval_guess"] and not entry["senses"]],
        "empty_alternatives_source": [entry["id"] for entry in entries
                                     if not entry["approval_guess"] and not entry["alternatives_source"]],
        "unrecognized_printed_pages": [
            page["pdf_page"] for page in pages if page["printed_page"] is None
        ],
        "unmatched_pos_markers": pos_marker_mismatches,
    }
    return missing


def _lookup_audit(entries, index):
    lookup_checks = 0
    lookup_failures = []
    for entry in entries:
        for query in ordered_unique([entry["headword"], entry["headword_display"], *entry["forms"]]):
            lookup_checks += 1
            if entry["id"] not in {match["id"] for match in index.lookup(query)}:
                lookup_failures.append({"id": entry["id"], "query": query})
    return lookup_checks, lookup_failures


def _field_counts(entries):
    return {
        "forms": sum(bool(entry["forms"]) for entry in entries),
        "senses": sum(bool(entry["senses"]) for entry in entries),
        "restrictions_or_notes": sum(bool(entry["restrictions"] or entry["notes"]) for entry in entries),
        "alternatives_source": sum(bool(entry["alternatives_source"]) for entry in entries),
        "approved_examples": sum(bool(entry["approved_examples"]) for entry in entries),
        "nonapproved_examples": sum(bool(entry["nonapproved_examples"]) for entry in entries),
    }


def audit(packet, candidate, extraction):
    validate_packet(packet)
    rebuilt = enrich(candidate, extraction)
    require(packet == rebuilt, "Field extraction is not reproducible from retained source evidence.")
    entries = packet["entries"]
    pages = packet["pages"]
    approved, by_name, by_page = _entry_totals(entries)
    geometry = candidate["geometry"]
    pos_markers, body_words, mismatches = _source_metrics(extraction, geometry, len(entries))
    missing = _missing_fields(entries, pages, mismatches)
    index = DraftIndex(packet)
    lookup_checks, lookup_failures = _lookup_audit(entries, index)
    missing["lookup_failures"] = lookup_failures
    expected = {"approved": 875, "nonapproved": 1274}
    observed = {"approved": approved[True], "nonapproved": approved[False]}
    return {
        "schema_version": 1, "scope": "All-entry field extraction engineering audit; not source approval",
        "engineering_status": "needs-correction" if any(missing.values()) else "passed",
        "compliance_status": "manual-source-validation-pending",
        "draft_sha256": packet["draft_sha256"], "entries": len(packet["entries"]),
        "pages": len(packet["pages"]), "raw_column_cells_checked": len(packet["entries"]) * 4,
        "reproducible": True, "missing_fields": missing,
        "body_words_retained_by_reproducible_mapping": body_words,
        "independent_first_column_pos_markers": pos_markers,
        "pos_marker_to_entry_delta": pos_markers - len(packet["entries"]),
        "headword_and_form_lookups_tested": lookup_checks,
        "source_declared_inventory": expected, "observed_pos_rows": observed,
        "inventory_delta": {key: observed[key] - expected[key] for key in expected},
        "distinct_display_headwords": {
            "approved": sum(approved for approved, _ in by_name),
            "nonapproved": sum(not approved for approved, _ in by_name),
        },
        "multi_pos_groups": [
            {"approval_guess": approved, "headword": name, "entry_ids": ids}
            for (approved, name), ids in by_name.items() if len(ids) > 1
        ],
        "page_entry_counts": [{"pdf_page": page, "entries_starting": by_page[page]}
                              for page in sorted(p["pdf_page"] for p in packet["pages"])],
        "fields_extracted": _field_counts(entries),
        "limitations": [
            "Full raw columns are retained; normalized field splits and capitalization are provisional.",
            "No generated inflections or invented meanings; explicit forms may need interpretation.",
            "No review attestation, dictionary permission, or compliance certification is created.",
            "Inventory discrepancy is measured, not padded or silently deduplicated.",
        ],
    }
