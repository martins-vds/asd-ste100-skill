"""CLI with explicit setup failures, violations, and review-required outcomes."""

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .checker import analyze, apply_review, review_template
from .data import DataError, Dictionary, digest, load_glossary, read_json, require
from .nlp import load_model
from .rules import inventory

# The skill ships its dictionary beside src/; resolve it independently of the working directory.
DEFAULT_DICTIONARY = Path(__file__).resolve().parents[2] / "data" / "issue9" / "dictionary.json"


def emit(value, as_json):
    if as_json:
        print(json.dumps(value, indent=2, ensure_ascii=False))
    elif "status" in value and "findings" in value:
        print(f"{value['file']}: {value['status']}")
        for error in value["prerequisites"]:
            print(f"BLOCKED: {error}")
        for region in value["coverage"]["unsupported"]:
            print(
                f"UNCHECKED: {region['kind']} (offsets {region['start']}..{region['end']})"
            )
        for item in value["findings"]:
            pos = item.get("position")
            location = f"{pos['line']}:{pos['column']}" if pos else "review"
            print(f"{location} {item['level']} {item['rule']}: {item['message']}")
        pending = sum(t["state"] == "pending" for t in value["review_tasks"])
        print(f"Pending contextual decisions: {pending}")
        print(value["notice"])
    else:
        print(json.dumps(value, indent=2, ensure_ascii=False))


def paths(args):
    path = args.dictionary or os.environ.get("STE100_DICTIONARY", str(DEFAULT_DICTIONARY))
    manifest = args.manifest or str(Path(path).with_name("manifest.json"))
    return path, manifest


def validate_config(path, text):
    config = read_json(path) if path else {}
    require(isinstance(config, dict), "Check configuration must be an object.")
    require(
        set(config) <= {"sections", "counting_units", "directives"},
        "Unknown configuration keys; disabling rules is not supported.",
    )
    for key in ("sections", "counting_units"):
        items = config.get(key, [])
        require(isinstance(items, list), f"{key} must be a list.")
        spans = []
        for item in items:
            require(isinstance(item, dict), f"{key}: each span must be an object.")
            validate_span(item, key, text, spans)
    directives = config.get("directives", [])
    require(
        isinstance(directives, list)
        and all(isinstance(s, str) and s.strip() for s in directives),
        "Directives must be nonempty references; they never disable checks.",
    )
    return config


def validate_span(item, key, text, spans):
    start, end = item.get("start"), item.get("end")
    require(
        type(start) is int and type(end) is int and 0 <= start < end <= len(text),
        f"{key}: invalid source offsets.",
    )
    require(
        not any(start < b and end > a for a, b in spans), f"{key}: overlapping spans."
    )
    spans.append((start, end))
    if key == "sections":
        require(
            item.get("text_type") in {"procedural", "descriptive"},
            "Sections need procedural or descriptive text_type.",
        )
    else:
        validate_counting_unit(item)


def validate_counting_unit(item):
    require(
        item.get("kind")
        in {
            "proper-name",
            "title",
            "label",
            "abbreviation",
            "identifier",
            "number-unit",
        },
        "Unknown counting-unit kind.",
    )
    require(
        isinstance(item.get("evidence"), str) and item["evidence"].strip(),
        "Counting units require evidence.",
    )


def check(args):
    dictionary = None
    prerequisites = []
    path, manifest_path = paths(args)
    try:
        dictionary = Dictionary(path)
        dictionary.manifest = dictionary.official_status(manifest_path)
    except DataError as exc:
        prerequisites.append(str(exc))
    glossary = load_glossary(args.glossary)
    try:
        nlp = load_model()
    except DataError as exc:
        nlp = None
        prerequisites.append(str(exc))
    file = args.file
    text = sys.stdin.read() if file == "-" else Path(file).read_text(encoding="utf-8")
    config = validate_config(args.config, text)
    original = None
    if args.original:
        original = Path(args.original).read_text(encoding="utf-8")
        config["original_sha256"] = digest(original)
    fmt = args.format or (
        "markdown" if Path(file).suffix.lower() in {".md", ".markdown"} else "text"
    )
    report = analyze(
        text,
        file,
        args.text_type,
        fmt,
        dictionary,
        glossary,
        nlp,
        prerequisites,
        config,
        original,
    )
    if args.review:
        apply_review(report, read_json(args.review))
    if args.review_template:
        target = Path(args.review_template)
        # Never overwrite existing decisions or the source being checked.
        with target.open("x", encoding="utf-8") as handle:
            json.dump(review_template(report), handle, indent=2, ensure_ascii=False)
            handle.write("\n")
    emit(report, args.json)
    return report["exit_code"]


def dictionary_command(args):
    path, manifest_path = paths(args)
    dictionary = Dictionary(path)
    if args.action == "lookup":
        results = [
            {"query": word, "entries": dictionary.lookup(word)} for word in args.words
        ]
        emit(
            {"edition": 9, "dictionary_sha256": dictionary.hash, "results": results},
            args.json,
        )
        return 0 if all(item["entries"] for item in results) else 4
    if args.action == "search":
        results = dictionary.search(args.query, args.limit)
        emit({"results": results, "limit": args.limit}, args.json)
        return 0 if results else 4
    manifest = dictionary.official_status(manifest_path)
    if getattr(args, "for_distribution", False):
        require(
            manifest["distribution"] == "authorized",
            "Dictionary distribution is blocked: verified local use does not authorize publication.",
        )
    emit(
        {
            "edition": 9,
            "entries": len(dictionary.entries),
            "manifest": manifest,
            "dictionary_sha256": dictionary.hash,
        },
        args.json,
    )
    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        description="Local Issue 9 checks with explicit contextual review."
    )
    parser.add_argument("--version", action="version", version=__version__)
    subs = parser.add_subparsers(dest="command", required=True)

    def common(sub):
        sub.add_argument("--json", action="store_true")
        sub.add_argument("--dictionary")
        sub.add_argument("--manifest")

    command = subs.add_parser("check")
    common(command)
    command.add_argument("file", nargs="?", default="-")
    command.add_argument(
        "--text-type", choices=["procedural", "descriptive", "mixed"], required=True
    )
    command.add_argument("--format", choices=["text", "markdown"])
    command.add_argument("--glossary")
    command.add_argument("--config")
    command.add_argument(
        "--original", help="Original text for meaning-preservation review binding"
    )
    command.add_argument("--review")
    command.add_argument("--review-template")
    command = subs.add_parser("doctor")
    common(command)
    command = subs.add_parser("rules")
    command.add_argument("--json", action="store_true")
    command = subs.add_parser("dictionary")
    actions = command.add_subparsers(dest="action", required=True)
    for action in ("lookup", "search", "validate", "info"):
        sub = actions.add_parser(action)
        common(sub)
        if action == "lookup":
            sub.add_argument("words", nargs="+")
        if action == "search":
            sub.add_argument("query")
            sub.add_argument(
                "--limit", type=int, choices=range(1, 101), default=20, metavar="1..100"
            )
        if action == "validate":
            sub.add_argument(
                "--for-distribution",
                action="store_true",
                help="Require an authorized-distribution rights attestation",
            )
    command = subs.add_parser("glossary")
    actions = command.add_subparsers(dest="action", required=True)
    sub = actions.add_parser("validate")
    sub.add_argument("file")
    sub.add_argument("--json", action="store_true")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return dispatch(args)
    except (DataError, OSError, UnicodeError) as exc:
        emit({"error": str(exc), "exit_code": 3}, args.json)
        return 3


def dispatch(args):
    if args.command == "check":
        return check(args)
    if args.command == "dictionary":
        return dictionary_command(args)
    if args.command == "rules":
        emit({"standard": "Issue 9", "rules": inventory()}, args.json)
        return 0
    if args.command == "glossary":
        glossary = load_glossary(args.file)
        emit({"valid": True, "terms": len(glossary["terms"]), "sha256": digest(glossary)}, args.json)
        return 0
    if args.command == "doctor":
        return doctor(args)
    return 3


def doctor(args):
    errors = []
    model = None
    try:
        nlp = load_model()
        model = nlp.meta["version"]
    except DataError as exc:
        errors.append(str(exc))
    path, manifest_path = paths(args)
    try:
        Dictionary(path).official_status(manifest_path)
    except DataError as exc:
        errors.append(str(exc))
    emit(
        {
            "ready": not errors,
            "model": model,
            "errors": errors,
            "dictionary": path,
            "manifest": manifest_path,
        },
        args.json,
    )
    return 3 if errors else 0
