"""Validated dictionary and governed terminology access."""

import hashlib
import json
from pathlib import Path


class DataError(ValueError):
    """Malformed or unavailable input, never a successful empty dictionary."""


POS = {"n", "v", "adj", "adv", "pron", "art", "prep", "conj", "prefix"}
TN_CATEGORIES = {
    1: "official parts",
    2: "vehicles and locations",
    3: "tools and support",
    4: "materials",
    5: "facilities and logistics",
    6: "systems and components",
    7: "science and mathematics",
    8: "navigation and geography",
    9: "numbers and measurements",
    10: "quoted text",
    11: "people and organizations",
    12: "anatomy",
    13: "personal items and food",
    14: "medicine",
    15: "documentation",
    16: "environment and operations",
    17: "colors",
    18: "damage",
    19: "computing and communications",
    20: "civil and military operations",
    21: "law",
    22: "life forms",
}
DECLARED_INVENTORY = {"approved": 875, "nonapproved": 1274}
TV_CATEGORIES = {
    1: "manufacturing",
    2: "computing",
    3: "subject-field processes",
    4: "law",
}


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise DataError(f"Cannot read JSON {path}: {exc}") from exc


def require(condition, message):
    if not condition:
        raise DataError(message)


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def string_list(value):
    return isinstance(value, list) and all(nonempty(item) for item in value)


def validate_dictionary(raw):
    require(isinstance(raw, dict), "Dictionary must be an object.")
    require(
        raw.get("schema_version") == 1 and raw.get("edition") == 9,
        "Expected dictionary schema 1, Issue 9.",
    )
    entries = raw.get("entries")
    require(
        isinstance(entries, list) and bool(entries),
        "Dictionary entries must not be empty.",
    )
    ids = set()
    for entry in entries:
        validate_entry(entry, ids)
    return raw


def validate_entry(entry, ids):
    require(isinstance(entry, dict), "Each dictionary entry must be an object.")
    name = entry.get("id")
    require(nonempty(name) and name not in ids, "Dictionary entry IDs must be unique.")
    ids.add(name)
    require(nonempty(entry.get("headword")), f"{name}: missing headword.")
    require(
        isinstance(entry.get("pos"), str) and entry["pos"] in POS,
        f"{name}: invalid part of speech.",
    )
    require(type(entry.get("approved")) is bool, f"{name}: approved must be boolean.")
    require(
        entry["pos"] != "prefix" or not entry["approved"],
        f"{name}: prefix records are nonapproved dictionary guidance, not approved words.",
    )
    require(
        string_list(entry.get("forms")) and bool(entry["forms"]),
        f"{name}: list every permitted form; do not infer missing forms.",
    )
    require(
        entry["headword"].casefold() in {f.casefold() for f in entry["forms"]},
        f"{name}: forms must include headword.",
    )
    validate_entry_meanings(entry, name)
    validate_entry_source(entry, name)


def validate_entry_meanings(entry, name):
    for field in ("senses", "notes", "alternatives"):
        require(
            string_list(entry.get(field)), f"{name}: {field} must be a string list."
        )
    require(
        not entry["approved"] or bool(entry["senses"]),
        f"{name}: approved entry needs senses.",
    )
    require(
        entry["approved"] or bool(entry["alternatives"]),
        f"{name}: nonapproved entry needs alternatives.",
    )
    require(
        type(entry.get("plural_allowed")) is bool,
        f"{name}: plural_allowed must be boolean.",
    )


def validate_entry_source(entry, name):
    source = entry.get("source")
    require(
        isinstance(source, dict)
        and nonempty(source.get("printed_page"))
        and type(source.get("pdf_page")) is int
        and source["pdf_page"] > 0,
        f"{name}: missing printed and PDF page provenance.",
    )


class Dictionary:
    def __init__(self, path):
        self.path = Path(path)
        self.raw = validate_dictionary(read_json(path))
        self.hash = digest(self.raw)
        self.entries = self.raw["entries"]
        self.index = {}
        for entry in self.entries:
            for form in entry["forms"]:
                self.index.setdefault(form.casefold(), []).append(entry)

    def lookup(self, word):
        return self.index.get(word.casefold(), [])

    def search(self, query, limit=20):
        needle = query.casefold()
        return [
            e
            for e in self.entries
            if needle in e["headword"].casefold()
            or any(needle in s.casefold() for s in e["senses"])
        ][:limit]

    def official_status(self, manifest_path):
        manifest = read_json(manifest_path)
        validate_manifest_identity(manifest, self.hash)
        validate_manifest_rights(manifest)
        pages = validate_manifest_pages(manifest, self.entries)
        by_id = {entry["id"]: entry for entry in self.entries}
        validate_inventory(manifest, by_id)
        validate_page_range(manifest, pages)
        validate_alternative_refs(self.entries, by_id)
        self.manifest = manifest
        return manifest


def validate_manifest_identity(manifest, dictionary_hash):
    require(isinstance(manifest, dict), "Manifest must be an object.")
    require(
        manifest.get("schema_version") == 1
        and manifest.get("edition") == 9
        and manifest.get("issue_date") == "2025-01-15",
        "Manifest edition/date mismatch.",
    )
    require(
        manifest.get("dictionary_sha256") == dictionary_hash,
        "Dictionary checksum mismatch.",
    )
    require(
        manifest.get("kind") == "official",
        "Synthetic or candidate data cannot satisfy strict checks.",
    )
    require(
        manifest.get("verification") == "reviewed",
        "Dictionary requires page-by-page verification, not only extraction.",
    )
    require(
        nonempty(manifest.get("reviewer"))
        and nonempty(manifest.get("verification_reference")),
        "Dictionary requires an identified reviewer and verification evidence.",
    )
    require(
        manifest.get("source_inventory") == DECLARED_INVENTORY,
        "Source inventory has not been reconciled.",
    )


def validate_manifest_rights(manifest):
    require(
        isinstance(manifest.get("source_sha256"), str)
        and len(manifest["source_sha256"]) == 64
        and all(c in "0123456789abcdef" for c in manifest["source_sha256"]),
        "Missing source PDF SHA-256.",
    )
    require(
        isinstance(manifest.get("distribution"), str)
        and manifest["distribution"] in {"local-only", "authorized"},
        "Declare local-only or authorized distribution.",
    )
    require(
        nonempty(manifest.get("rights_reference")), "Missing rights/usage reference."
    )


def validate_manifest_pages(manifest, entries):
    pages = manifest.get("verified_pages")
    require(
        isinstance(pages, list)
        and bool(pages)
        and all(type(p) is int and p > 0 for p in pages),
        "Missing verified dictionary pages.",
    )
    require(
        all(e["source"]["pdf_page"] in pages for e in entries),
        "Some entry pages were not verified.",
    )
    return pages


def validate_inventory(manifest, by_id):
    require(
        nonempty(manifest.get("inventory_reconciliation")),
        "Explain how source word counts reconcile to entries, senses, and forms.",
    )
    groups = manifest.get("inventory_groups")
    require(isinstance(groups, list), "Missing word-to-entry inventory reconciliation.")
    reconciled = []
    for group in groups:
        reconciled.extend(validate_inventory_group(group, by_id))
    require(
        len(reconciled) == len(set(reconciled)) and set(reconciled) == set(by_id),
        "Inventory groups must cover every entry exactly once.",
    )
    observed = inventory_totals(groups)
    recorded = manifest.get("inventory_discrepancy")
    if observed == DECLARED_INVENTORY:
        require(recorded is None, "Remove the inventory discrepancy: totals reconcile.")
        return
    require(
        isinstance(recorded, dict)
        and recorded == inventory_discrepancy(observed, recorded.get("explanation")),
        "Reconciled inventory differs from Issue 9 totals.",
    )


def inventory_totals(groups):
    approved = sum(group["approved"] for group in groups)
    return {"approved": approved, "nonapproved": len(groups) - approved}


def inventory_discrepancy(observed, explanation):
    """Record, never hide, a difference from the totals Issue 9 declares."""
    if observed == DECLARED_INVENTORY:
        require(
            explanation is None,
            "Remove the inventory discrepancy evidence: totals reconcile.",
        )
        return None
    require(
        nonempty(explanation),
        "Reviewed word inventory does not reconcile to Issue 9; correct candidates "
        "or document the observed source discrepancy.",
    )
    return {
        "declared": dict(DECLARED_INVENTORY),
        "observed": observed,
        "explanation": explanation,
    }


def validate_inventory_group(group, by_id):
    require(
        isinstance(group, dict) and type(group.get("approved")) is bool,
        "Malformed inventory group.",
    )
    entry_ids = group.get("entry_ids")
    require(
        string_list(entry_ids) and bool(entry_ids), "Inventory groups need entry IDs."
    )
    require(
        all(identifier in by_id for identifier in entry_ids),
        "Inventory references unknown entries.",
    )
    require(
        all(
            by_id[identifier]["approved"] == group["approved"]
            for identifier in entry_ids
        ),
        "Inventory approval conflicts with entries.",
    )
    if len(entry_ids) > 1:
        require(
            nonempty(group.get("explanation")),
            "Explain grouping of multiple entries as one source word.",
        )
    return entry_ids


def validate_page_range(manifest, pages):
    page_range = manifest.get("dictionary_page_range")
    require(
        isinstance(page_range, list)
        and len(page_range) == 2
        and all(type(p) is int and p > 0 for p in page_range)
        and page_range[0] <= page_range[1],
        "Specify the complete dictionary PDF page range.",
    )
    require(
        set(pages) == set(range(page_range[0], page_range[1] + 1)),
        "Page verification has gaps or includes out-of-range pages.",
    )


def validate_alternative_refs(entries, by_id):
    for entry in entries:
        refs = entry.get("alternative_refs", [])
        require(
            string_list(refs)
            and all(ref in by_id and by_id[ref]["approved"] for ref in refs),
            f"{entry['id']}: invalid alternative entry references.",
        )


def load_glossary(path):
    raw = read_json(path) if path else {"schema_version": 1, "terms": []}
    require(
        isinstance(raw, dict)
        and raw.get("schema_version") == 1
        and isinstance(raw.get("terms"), list),
        "Expected glossary schema 1 with terms.",
    )
    seen = set()
    for term in raw["terms"]:
        validate_glossary_term(term)
        for form in term["forms"] + term.get("short_forms", []):
            require(
                form.casefold() not in seen,
                f"Ambiguous duplicate glossary form: {form}",
            )
            seen.add(form.casefold())
    return raw


def validate_glossary_term(term):
    require(isinstance(term, dict), "Glossary terms must be objects.")
    for field in ("term", "meaning", "domain", "approval_source", "referent"):
        require(nonempty(term.get(field)), f"Glossary term needs {field}.")
    require(
        isinstance(term.get("kind"), str) and term["kind"] in {"TN", "TV"},
        "Glossary kind must be TN or TV.",
    )
    validate_term_category(term)
    validate_term_forms(term)


def validate_term_category(term):
    categories = TN_CATEGORIES if term["kind"] == "TN" else TV_CATEGORIES
    require(
        type(term.get("category")) is int and term["category"] in categories,
        f"Invalid {term['kind']} category.",
    )
    require(type(term.get("verbatim", False)) is bool, "verbatim must be boolean.")
    require(
        not term.get("verbatim")
        or term["kind"] == "TN"
        and term["category"] in {10, 15},
        "Verbatim text requires quoted-material or documentation TN eligibility.",
    )


def validate_term_forms(term):
    require(
        string_list(term.get("forms")) and bool(term["forms"]),
        "Glossary needs explicit forms.",
    )
    require(
        term["term"].casefold() in {f.casefold() for f in term["forms"]},
        "Glossary forms must include the preferred term.",
    )
    require(
        string_list(term.get("short_forms", [])), "short_forms must be a string list."
    )
