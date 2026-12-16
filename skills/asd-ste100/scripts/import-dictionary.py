#!/usr/bin/env python3
"""Extract, inspect and test private field drafts, or assemble reviewed dictionaries."""

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from ste100.data import DataError, Dictionary, read_json, require
from ste100.drafts import audit, enrich, lookup
from ste100.ingest import assemble, prepare


def private_output(path):
    target = Path(path).resolve()
    require(
        ".ste100" in target.parts,
        "Generated data must be inside an ignored .ste100 directory, not published data.",
    )
    return target


def write_new(path, value, created=None):
    with Path(path).open("x", encoding="utf-8") as handle:
        if created is not None:
            created.append(Path(path))
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def fields(candidate_path, extraction_path, output):
    """Generate a new private full-field packet and machine audit for human comparison."""
    target = private_output(output)
    require(
        not target.exists(),
        "Field output directory already exists; do not overwrite review artifacts.",
    )
    candidate = read_json(candidate_path)
    extraction = read_json(extraction_path)
    packet = enrich(candidate, extraction)
    report = audit(packet, candidate, extraction)
    target.mkdir()
    created = []
    try:
        for name, payload in (("field-drafts.json", packet), ("audit.json", report)):
            path = target / name
            write_new(path, payload, created)
        path = target / "review.csv"
        with path.open("x", encoding="utf-8", newline="") as handle:
            created.append(path)
            write_review_csv(handle, packet["entries"])
    except (OSError, UnicodeError):
        for path in created:
            path.unlink(missing_ok=True)
        if not any(target.iterdir()):
            target.rmdir()
        raise
    return {
        "output": str(target),
        "entries": len(packet["entries"]),
        "engineering_status": report["engineering_status"],
        "verification": "unreviewed",
        "manual_comparison": "separate-pending",
    }


def write_review_csv(handle, entries):
    columns = [
        "candidate_id",
        "headword_display",
        "headword",
        "pos",
        "approval_guess",
        "pdf_pages",
        "printed_pages",
        "forms",
        "forms_source",
        "senses",
        "restrictions",
        "notes",
        "alternatives",
        "alternatives_source",
        "approved_examples",
        "nonapproved_examples",
        "word_column",
        "meaning_column",
        "issues",
        "manual_decision",
        "manual_evidence",
        "manual_corrections",
    ]
    writer = csv.DictWriter(handle, fieldnames=columns)
    writer.writeheader()
    for entry in entries:
        writer.writerow(review_row(entry))


def review_row(entry):
    row = {
        key: entry[key]
        for key in (
            "headword_display",
            "headword",
            "pos",
            "approval_guess",
            "forms",
            "forms_source",
            "senses",
            "restrictions",
            "notes",
            "alternatives",
            "alternatives_source",
            "approved_examples",
            "nonapproved_examples",
            "issues",
        )
    }
    row.update(
        candidate_id=entry["id"],
        pdf_pages=entry["source"]["pdf_pages"],
        printed_pages=entry["source"]["printed_pages"],
        word_column=entry["raw_columns"][0],
        meaning_column=entry["raw_columns"][1],
        manual_decision="",
        manual_evidence="",
        manual_corrections="",
    )
    for key, value in row.items():
        if isinstance(value, list):
            row[key] = json.dumps(value, ensure_ascii=False)
    return row


def build(
    review_path,
    candidate_path,
    extraction_path,
    output,
    reviewer,
    rights_reference,
    distribution="local-only",
):
    target = private_output(output)
    require(
        not target.exists(),
        "Build output directory already exists; do not overwrite reviewed data.",
    )
    dictionary, manifest = assemble(
        read_json(review_path),
        read_json(candidate_path),
        read_json(extraction_path),
        reviewer,
        rights_reference,
        distribution,
    )
    # Run exactly the same prerequisite validator as the checker before publication.
    with TemporaryDirectory(prefix="ste100-reviewed-") as staging:
        dictionary_path = Path(staging) / "dictionary.json"
        manifest_path = Path(staging) / "manifest.json"
        write_new(dictionary_path, dictionary)
        write_new(manifest_path, manifest)
        Dictionary(dictionary_path).official_status(manifest_path)
    target.mkdir()
    created = []
    try:
        for name, payload in (
            ("dictionary.json", dictionary),
            ("manifest.json", manifest),
        ):
            path = target / name
            with path.open("x", encoding="utf-8") as handle:
                created.append(path)
                json.dump(payload, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
    except OSError:
        for path in created:
            path.unlink(missing_ok=True)
        if not any(target.iterdir()):
            target.rmdir()
        raise
    return {
        "dictionary": str(target / "dictionary.json"),
        "distribution": manifest["distribution"],
        "entries": len(dictionary["entries"]),
        "verification": "recorded-review-not-ASD-certification",
    }


def extract(pdf_path, output, first, last):
    import pdfplumber
    from pdfminer.pdfdocument import PDFPasswordIncorrect
    from pdfminer.pdfparser import PDFSyntaxError

    source = Path(pdf_path)
    # This is deliberately not a one-click "official dictionary" generator.
    # Four-column layouts and continuation notes need source review.
    pages = []
    try:
        pdf = pdfplumber.open(source)
    except (PDFSyntaxError, PDFPasswordIncorrect) as exc:
        raise DataError(f"Cannot extract this PDF: {exc}") from exc
    with pdf:
        require(1 <= first <= last <= len(pdf.pages), "Page range is outside the PDF.")
        for number in range(first, last + 1):
            page = pdf.pages[number - 1]
            words = page.extract_words(keep_blank_chars=False)
            pages.append(
                {
                    "pdf_page": number,
                    "width": page.width,
                    "height": page.height,
                    "words": words,
                    "tables": page.extract_tables(),
                    "text": page.extract_text(layout=True),
                    "state": "unreviewed",
                    "issues": []
                    if words
                    else [
                        "No extractable text: verify blank page or use reviewed OCR."
                    ],
                }
            )
    payload = {
        "schema_version": 1,
        "kind": "extraction-candidate",
        "edition": 9,
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "warning": "Not a dictionary. Reconcile columns, wrapped/continued entries, forms, and notes against the PDF.",
        "pages": pages,
    }
    with Path(output).open("x", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return {"candidate": str(output), "pages": len(pages), "verified": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    command = subs.add_parser("extract")
    command.add_argument("pdf")
    command.add_argument("--first-page", type=int, required=True)
    command.add_argument("--last-page", type=int, required=True)
    command.add_argument(
        "--output",
        required=True,
        help="Private untracked candidate JSON; never overwrite",
    )
    command = subs.add_parser("prepare")
    command.add_argument("extraction")
    command.add_argument(
        "--columns",
        type=float,
        nargs=3,
        required=True,
        help="Three x-coordinate boundaries between the four columns",
    )
    command.add_argument(
        "--even-page-columns",
        type=float,
        nargs=3,
        help="Optional alternate boundaries for even PDF pages with mirrored margins",
    )
    command.add_argument("--body-top", type=float, required=True)
    command.add_argument("--body-bottom", type=float, required=True)
    command.add_argument("--output", required=True)
    command = subs.add_parser(
        "fields",
        help="Extract all fields into private unverified drafts and review CSV",
    )
    command.add_argument("candidate")
    command.add_argument("--extraction", required=True)
    command.add_argument("--output", required=True, help="New private output directory")
    command = subs.add_parser(
        "inspect", help="Inspect unverified field drafts; never a compliance result"
    )
    command.add_argument("packet")
    command.add_argument("query")
    command = subs.add_parser(
        "audit", help="Test every field draft against retained extraction evidence"
    )
    command.add_argument("packet")
    command.add_argument("--candidate", required=True)
    command.add_argument("--extraction", required=True)
    command = subs.add_parser("build")
    command.add_argument("review")
    command.add_argument(
        "--candidate", required=True, help="Untouched original entry candidate"
    )
    command.add_argument("--extraction", required=True)
    command.add_argument(
        "--output",
        required=True,
        help="New private directory for dictionary and manifest",
    )
    command.add_argument("--reviewer", required=True)
    command.add_argument(
        "--rights-reference",
        required=True,
        help="Reference establishing applicable local use or distribution permission",
    )
    command.add_argument(
        "--distribution",
        choices=["local-only", "authorized"],
        default="local-only",
        help="Use authorized only with written redistribution permission",
    )
    command = subs.add_parser("validate")
    command.add_argument("dictionary")
    command.add_argument("--manifest", required=True)
    args = parser.parse_args(argv)
    try:
        result, exit_code = dispatch(args)
        print(
            json.dumps(
                result, indent=2, ensure_ascii=args.command not in {"inspect", "audit"}
            )
        )
        return exit_code
    except (DataError, OSError, UnicodeError, ImportError) as exc:
        print(json.dumps({"error": str(exc), "exit_code": 3}), file=sys.stderr)
        return 3


def dispatch(args):
    if args.command == "extract":
        target = private_output(args.output)
        result = extract(args.pdf, target, args.first_page, args.last_page)
    elif args.command == "prepare":
        target = private_output(args.output)
        candidate = prepare(
            read_json(args.extraction),
            args.columns,
            args.body_top,
            args.body_bottom,
            even_page_columns=args.even_page_columns,
        )
        write_new(target, candidate)
        result = {
            "candidate": str(target),
            "entries": len(candidate["entries"]),
            "verified": False,
            "unassigned_lines": len(candidate["unassigned"]),
        }
    elif args.command == "build":
        result = build(
            args.review,
            args.candidate,
            args.extraction,
            args.output,
            args.reviewer,
            args.rights_reference,
            args.distribution,
        )
    elif args.command == "fields":
        result = fields(args.candidate, args.extraction, args.output)
    elif args.command == "inspect":
        result = {
            "verification": "unreviewed",
            "notice": "Inspection only, not lexical compliance.",
            "results": lookup(read_json(args.packet), args.query),
        }
        return result, 0 if result["results"] else 4
    elif args.command == "audit":
        result = audit(
            read_json(args.packet),
            read_json(args.candidate),
            read_json(args.extraction),
        )
        return result, 0 if result["engineering_status"] == "passed" else 1
    else:
        dictionary = Dictionary(args.dictionary)
        manifest = dictionary.official_status(args.manifest)
        result = {
            "valid": True,
            "dictionary_sha256": dictionary.hash,
            "distribution": manifest["distribution"],
        }
    return result, 0


if __name__ == "__main__":
    raise SystemExit(main())
