"""Prepare source-linked drafts and assemble only explicitly reviewed local data."""

import math
import re

from .data import (
    DECLARED_INVENTORY,
    digest,
    inventory_discrepancy,
    inventory_totals,
    nonempty,
    require,
    validate_dictionary,
)

HEADWORD = re.compile(r"^(.+?)\s+\((n|v|adj|adv|pron|art|prep|conj|prefix)\)(?:[, ]|$)")


def prepare(extraction, columns, body_top, body_bottom, even_page_columns=None):
    """Read explicit PDF geometry; do not infer official data from font/case alone."""
    pages = validate_extraction_geometry(
        extraction, columns, body_top, body_bottom, even_page_columns
    )
    draft = {
        "schema_version": 1,
        "kind": "entry-review-candidate",
        "edition": 9,
        "extraction_sha256": digest(extraction),
        "source_sha256": extraction.get("source_sha256"),
        "geometry": {
            "columns": columns,
            "body_top": body_top,
            "body_bottom": body_bottom,
        },
        "pages": [],
        "entries": [],
        "unassigned": [],
    }
    if even_page_columns is not None:
        draft["geometry"]["even_page_columns"] = even_page_columns
    prepare_pages(draft, pages, columns, body_top, body_bottom, even_page_columns)
    require(
        bool(draft["entries"]),
        "No entry headers matched. Review geometry and wrapped entry headings.",
    )
    draft["candidate_sha256"] = digest(
        {key: value for key, value in draft.items() if key != "candidate_sha256"}
    )
    return draft


def validate_extraction_geometry(
    extraction, columns, body_top, body_bottom, even_page_columns
):
    require(
        isinstance(extraction, dict)
        and extraction.get("kind") == "extraction-candidate"
        and extraction.get("edition") == 9,
        "Expected an Issue 9 extraction candidate.",
    )
    validate_columns(columns, "Specify three increasing column boundaries.")
    if even_page_columns is not None:
        validate_columns(
            even_page_columns, "Specify three increasing even-page column boundaries."
        )
    require(
        math.isfinite(body_top)
        and math.isfinite(body_bottom)
        and 0 <= body_top < body_bottom,
        "Invalid body boundaries.",
    )
    pages = extraction.get("pages")
    require(isinstance(pages, list) and bool(pages), "Extraction needs pages.")
    return pages


def prepare_pages(draft, pages, columns, body_top, body_bottom, even_page_columns):
    current = None
    page_ids = set()
    for page in pages:
        validate_page(page, page_ids)
        page_columns = (
            even_page_columns
            if even_page_columns is not None and page["pdf_page"] % 2 == 0
            else columns
        )
        require(
            page_columns[-1] < page["width"] and body_bottom <= page["height"],
            "Geometry lies outside an extracted page.",
        )
        draft["pages"].append(
            {
                "pdf_page": page["pdf_page"],
                "extraction_page_sha256": digest(page),
                "printed_page": "",
                "decision": "",
                "evidence": "",
            }
        )
        rows = positioned_rows(page.get("words"), body_top, body_bottom)
        source_lines = [
            source_row(page["pdf_page"], top, words, page_columns)
            for top, words in rows
        ]
        current = attach_entries(draft, source_lines, page["pdf_page"], current)


def validate_columns(columns, message):
    require(
        len(columns) == 3
        and all(math.isfinite(c) for c in columns)
        and 0 < columns[0] < columns[1] < columns[2],
        message,
    )


def validate_page(page, page_ids):
    require(
        isinstance(page, dict)
        and type(page.get("pdf_page")) is int
        and page["pdf_page"] not in page_ids,
        "Extraction page IDs must be unique integers.",
    )
    page_ids.add(page["pdf_page"])
    require(
        all(
            isinstance(page.get(key), (int, float)) and math.isfinite(page[key])
            for key in ("width", "height")
        ),
        "Page dimensions must be finite numbers.",
    )


def validate_positioned_word(word):
    require(
        isinstance(word, dict)
        and nonempty(word.get("text"))
        and all(
            isinstance(word.get(key), (int, float)) and math.isfinite(word[key])
            for key in ("top", "bottom", "x0", "x1")
        ),
        "Malformed positioned word.",
    )


def positioned_rows(words, body_top, body_bottom):
    require(isinstance(words, list), "Page needs positioned words.")
    for word in words:
        validate_positioned_word(word)
    rows = []
    for word in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if not body_top <= word["top"] < body_bottom:
            continue
        if not rows or abs(rows[-1][0] - word["top"]) > 2:
            rows.append((word["top"], []))
        rows[-1][1].append(word)
    return rows


def source_row(page_number, top, words, columns):
    cells = [[] for _ in range(4)]
    for word in sorted(words, key=lambda w: w["x0"]):
        column = sum(word["x0"] >= edge for edge in columns)
        cells[column].append(word["text"])
    return {
        "pdf_page": page_number,
        "top": top,
        "columns": [" ".join(cell) for cell in cells],
        "words_sha256": digest(words),
    }


def entry_heading(source_lines, index):
    heading = source_lines[index]["columns"][0]
    head = HEADWORD.match(heading)
    end = index + 1
    if heading and not heading.startswith("(") and head is None:
        return wrapped_heading(source_lines, heading, index, end)
    return head, end


def wrapped_heading(source_lines, heading, index, end):
    head = None
    for following in source_lines[index + 1 : index + 3]:
        fragment = following["columns"][0]
        if not fragment or following["top"] - source_lines[end - 1]["top"] > 14:
            break
        heading += " " + fragment
        end += 1
        head = HEADWORD.match(heading)
        if head:
            break
    return head, end


def attach_entries(draft, source_lines, page_number, current):
    index = 0
    while index < len(source_lines):
        head, end = entry_heading(source_lines, index)
        if head:
            name, pos = head.groups()
            current = {
                "candidate_id": f"page-{page_number}-entry-{len(draft['entries']) + 1}",
                "suggested_headword": name,
                "suggested_pos": pos,
                "suggested_approved": name.split("(", 1)[0].strip().isupper(),
                "source_lines": [],
                "entry": None,
                "decision": "",
                "evidence": "",
            }
            draft["entries"].append(current)
            retained = source_lines[index:end]
            index = end
        else:
            retained = [source_lines[index]]
            index += 1
        if current is None:
            draft["unassigned"].extend(retained)
        else:
            current["source_lines"].extend(retained)
    return current


def assemble(
    reviewed, candidate, extraction, reviewer, rights_reference, distribution="local-only"
):
    """Recheck retained evidence; publication needs an explicit authorized attestation."""
    require(
        nonempty(reviewer) and nonempty(rights_reference),
        "Identify reviewer and applicable local-use rights.",
    )
    require(
        distribution in {"local-only", "authorized"},
        "Declare local-only or authorized distribution.",
    )
    source = validate_review_binding(reviewed, candidate, extraction)
    page_evidence = reviewed_pages(reviewed, candidate, extraction)
    canonical, groups, evidence = reviewed_entries(reviewed, candidate, page_evidence)
    discrepancy = validate_review_inventory(reviewed, candidate, groups)
    dictionary = validate_dictionary(
        {"schema_version": 1, "edition": 9, "entries": canonical}
    )
    numbers = sorted(page_evidence)
    require(
        numbers == list(range(numbers[0], numbers[-1] + 1)),
        "Dictionary page review has gaps.",
    )
    manifest = {
        "schema_version": 1,
        "edition": 9,
        "issue_date": "2025-01-15",
        "kind": "official",
        "verification": "reviewed",
        "reviewer": reviewer,
        "dictionary_sha256": digest(dictionary),
        "source_sha256": source,
        "verification_reference": f"review-packet-sha256:{digest(reviewed)}",
        "distribution": distribution,
        "rights_reference": rights_reference,
        "source_inventory": dict(DECLARED_INVENTORY),
        "inventory_reconciliation": reviewed["unassigned_evidence"],
        "inventory_groups": groups,
        "dictionary_page_range": [numbers[0], numbers[-1]],
        "verified_pages": numbers,
        "page_evidence": list(page_evidence.values()),
        "entry_evidence": evidence,
    }
    if discrepancy:
        manifest["inventory_discrepancy"] = discrepancy
    return dictionary, manifest


def validate_review_binding(reviewed, candidate, extraction):
    require(
        isinstance(reviewed, dict) and reviewed.get("kind") == "entry-review-candidate",
        "Expected reviewed candidate packet.",
    )
    require(
        reviewed.get("candidate_sha256") == candidate.get("candidate_sha256"),
        "Review and original candidate hashes differ.",
    )
    original = {
        key: value for key, value in candidate.items() if key != "candidate_sha256"
    }
    require(
        digest(original) == candidate.get("candidate_sha256"),
        "Original candidate was modified.",
    )
    require(
        candidate.get("extraction_sha256") == digest(extraction),
        "Extraction was modified.",
    )
    require(
        candidate.get("source_sha256") == extraction.get("source_sha256"),
        "Candidate source PDF hash differs from extraction.",
    )
    source = candidate.get("source_sha256")
    require(
        isinstance(source, str) and re.fullmatch(r"[0-9a-f]{64}", source),
        "Missing source PDF hash.",
    )
    require(
        reviewed.get("geometry") == candidate.get("geometry"),
        "Do not change geometry inside a review. Prepare a new candidate.",
    )
    validate_candidate_source(candidate, extraction)
    return source


def validate_candidate_source(candidate, extraction):
    geometry = candidate.get("geometry")
    require(
        isinstance(geometry, dict)
        and all(key in geometry for key in ("columns", "body_top", "body_bottom")),
        "Candidate geometry is missing or incomplete.",
    )
    require(
        candidate == prepare(
            extraction, geometry["columns"], geometry["body_top"], geometry["body_bottom"],
            even_page_columns=geometry.get("even_page_columns"),
        ),
        "Candidate source lines are not reproducible from PDF extraction.",
    )
    return geometry


def reviewed_pages(reviewed, candidate, extraction):
    pages = reviewed.get("pages")
    require(
        isinstance(pages, list) and len(pages) == len(candidate["pages"]),
        "Every original page needs a reviewed record.",
    )
    original_pages = {p["pdf_page"]: p for p in candidate["pages"]}
    extracted_pages = {p["pdf_page"]: p for p in extraction.get("pages", [])}
    require(
        set(original_pages) == set(extracted_pages),
        "Candidate page coverage differs from extraction.",
    )
    require(
        all(
            p["extraction_page_sha256"] == digest(extracted_pages[number])
            for number, p in original_pages.items()
        ),
        "Candidate page evidence differs from extraction.",
    )
    page_evidence = {}
    for page in pages:
        validate_review_page(page, original_pages, page_evidence)
        page_evidence[page["pdf_page"]] = page
    return page_evidence


def validate_review_page(page, original_pages, page_evidence):
    require(
        isinstance(page, dict)
        and type(page.get("pdf_page")) is int
        and page["pdf_page"] in original_pages,
        "Unknown review page.",
    )
    number = page["pdf_page"]
    require(number not in page_evidence, "Duplicate page review.")
    require(
        page.get("extraction_page_sha256")
        == original_pages[number]["extraction_page_sha256"],
        "Reviewed page evidence was changed.",
    )
    require(
        page.get("decision") == "verified"
        and nonempty(page.get("printed_page"))
        and nonempty(page.get("evidence")),
        f"PDF page {number} needs verification and printed-page correspondence.",
    )


def reviewed_entries(reviewed, candidate, page_evidence):
    entries = reviewed.get("entries")
    require(
        isinstance(entries, list) and len(entries) == len(candidate["entries"]),
        "Each original entry candidate needs an explicit reviewed record.",
    )
    originals = {e["candidate_id"]: e for e in candidate["entries"]}
    ids = set()
    canonical = []
    groups = []
    evidence = []
    for item in entries:
        identifier = validate_review_entry(item, originals, ids)
        evidence.append(
            {
                "candidate_id": identifier,
                "decision": item["decision"],
                "evidence": item["evidence"],
            }
        )
        if item["decision"] == "not-an-entry":
            require(
                item.get("entry") is None,
                "A rejected candidate must not supply an entry.",
            )
            continue
        records = reviewed_records(item, identifier, page_evidence)
        canonical.extend(records)
        groups.append(
            {
                "approved": records[0]["approved"],
                "entry_ids": [r["id"] for r in records],
                "explanation": item["evidence"],
            }
        )
    return canonical, groups, evidence


def validate_review_entry(item, originals, ids):
    require(
        isinstance(item, dict)
        and nonempty(item.get("candidate_id"))
        and item["candidate_id"] in originals
        and item["candidate_id"] not in ids,
        "Unknown or duplicate entry candidate.",
    )
    identifier = item["candidate_id"]
    ids.add(identifier)
    require(
        item.get("source_lines") == originals[identifier]["source_lines"],
        f"{identifier}: source lines must remain intact.",
    )
    require(
        nonempty(item.get("decision"))
        and item["decision"] in {"verified", "not-an-entry"}
        and nonempty(item.get("evidence")),
        f"{identifier}: explicit decision and evidence required.",
    )
    return identifier


def reviewed_records(item, identifier, page_evidence):
    entry = item.get("entry")
    records = entry if isinstance(entry, list) else [entry]
    validate_dictionary({"schema_version": 1, "edition": 9, "entries": records})
    source_pages = {line["pdf_page"] for line in item["source_lines"]}
    for record in records:
        page = record["source"]["pdf_page"]
        require(
            page in source_pages and page in page_evidence,
            f"{identifier}: entry must cite its retained source page.",
        )
        require(
            record["source"]["printed_page"] == page_evidence[page]["printed_page"],
            f"{identifier}: printed-page provenance differs from page review.",
        )
    require(
        len({r["approved"] for r in records}) == 1,
        "A source word group has mixed approval.",
    )
    return records


def validate_review_inventory(reviewed, candidate, groups):
    require(
        reviewed.get("unassigned") == candidate.get("unassigned"),
        "Unassigned source lines must remain intact.",
    )
    require(
        nonempty(reviewed.get("unassigned_evidence")),
        "Explain how unassigned/wrapped/header lines were reconciled, even when none exist.",
    )
    return inventory_discrepancy(
        inventory_totals(groups), reviewed.get("inventory_discrepancy_evidence")
    )
