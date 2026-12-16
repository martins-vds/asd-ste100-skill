import codecs
import json
from argparse import Namespace
from pathlib import Path
from types import SimpleNamespace

import pytest

from ste100 import cli


@pytest.mark.parametrize(
    "argv,expected",
    [
        (
            ["--help"],
            """
usage: ste100 [-h] [--version] {check,doctor,rules,dictionary,glossary} ...
Local Issue 9 checks with explicit contextual review.
positional arguments: {check,doctor,rules,dictionary,glossary}
options: -h, --help show this help message and exit
--version show program's version number and exit
""",
        ),
        (
            ["check", "--help"],
            """
usage: ste100 check [-h] [--json] [--dictionary DICTIONARY] [--manifest MANIFEST]
--text-type {procedural,descriptive,mixed} [--format {text,markdown}]
[--glossary GLOSSARY] [--config CONFIG] [--original ORIGINAL] [--review REVIEW]
[--review-template REVIEW_TEMPLATE] [file]
positional arguments: file
options: -h, --help show this help message and exit --json
--dictionary DICTIONARY --manifest MANIFEST
--text-type {procedural,descriptive,mixed} --format {text,markdown}
--glossary GLOSSARY --config CONFIG
--original ORIGINAL Original text for meaning-preservation review binding
--review REVIEW --review-template REVIEW_TEMPLATE
""",
        ),
        (
            ["dictionary", "search", "--help"],
            """
usage: ste100 dictionary search [-h] [--json] [--dictionary DICTIONARY]
[--manifest MANIFEST] [--limit 1..100] query
positional arguments: query
options: -h, --help show this help message and exit --json
--dictionary DICTIONARY --manifest MANIFEST --limit 1..100
""",
        ),
        (
            ["dictionary", "validate", "--help"],
            """
usage: ste100 dictionary validate [-h] [--json] [--dictionary DICTIONARY]
[--manifest MANIFEST] [--for-distribution]
options: -h, --help show this help message and exit --json
--dictionary DICTIONARY --manifest MANIFEST
--for-distribution Require an authorized-distribution rights attestation
""",
        ),
    ],
)
def test_cli_help_complete_contract(monkeypatch, capsys, argv, expected):
    monkeypatch.setattr("sys.argv", ["ste100"])
    with pytest.raises(SystemExit) as exc:
        cli.main(argv)
    assert exc.value.code == 0
    assert " ".join(capsys.readouterr().out.split()) == " ".join(expected.split())


def test_version_and_glossary_required_action(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0
    assert capsys.readouterr().out == "1.0.0\n"
    with pytest.raises(SystemExit) as exc:
        cli.main(["glossary"])
    assert exc.value.code == 2
    assert (
        cli.build_parser()
        .parse_args(["check", "--text-type", "procedural", "--format", "markdown"])
        .format
        == "markdown"
    )


def test_reversed_adjacent_spans_are_not_overlapping():
    spans = [(4, 8)]
    cli.validate_span(
        {"start": 0, "end": 4, "text_type": "procedural"}, "sections", "Open it.", spans
    )
    assert spans == [(4, 8), (0, 4)]


def test_human_pending_count_is_not_count_of_resolved_reviews(capsys):
    cli.emit(
        {
            "file": "source.txt",
            "status": "review-required",
            "findings": [],
            "prerequisites": [],
            "coverage": {"unsupported": []},
            "review_tasks": [
                {"state": "pending"},
                {"state": "pending"},
                {"state": "satisfied"},
            ],
            "notice": "Not certification.",
        },
        False,
    )
    assert capsys.readouterr().out == (
        "source.txt: review-required\nPending contextual decisions: 2\nNot certification.\n"
    )
    cli.emit({"message": "2 µA"}, False)
    assert capsys.readouterr().out == '{\n  "message": "2 µA"\n}\n'


def test_search_limit_uses_multiple_matches(dictionary_path, capsys):
    assert (
        cli.main(
            [
                "dictionary",
                "search",
                "synthetic",
                "--limit",
                "2",
                "--dictionary",
                str(dictionary_path),
                "--json",
            ]
        )
        == 0
    )
    assert len(json.loads(capsys.readouterr().out)["results"]) == 2


@pytest.mark.parametrize("action", ["lookup", "search", "info"])
def test_dictionary_emit_mode_is_forwarded(monkeypatch, action):
    calls = []

    class Dictionary:
        hash = "a" * 64
        entries = ({"id": "entry"},)

        def __init__(self, path):
            assert path == "words.json"

        def lookup(self, word):
            return [{"id": "entry"}]

        def search(self, query, limit):
            assert (query, limit) == ("needle", 2)
            return [{"id": "entry"}]

        def official_status(self, path):
            assert path == "manifest.json"
            return {"distribution": "local-only"}

    monkeypatch.setattr(cli, "Dictionary", Dictionary)
    monkeypatch.setattr(cli, "emit", lambda value, mode: calls.append((value, mode)))
    assert (
        cli.dictionary_command(
            Namespace(
                dictionary="words.json",
                manifest="manifest.json",
                json=True,
                action=action,
                words=["needle"],
                query="needle",
                limit=2,
            )
        )
        == 0
    )
    assert len(calls) == 1
    assert calls[0][1] is True


def test_distribution_error_exact_output(simulated_verified_paths, capsys):
    dictionary, manifest = simulated_verified_paths
    assert (
        cli.main(
            [
                "dictionary",
                "validate",
                "--dictionary",
                str(dictionary),
                "--manifest",
                str(manifest),
                "--for-distribution",
                "--json",
            ]
        )
        == 3
    )
    assert json.loads(capsys.readouterr().out) == {
        "error": "Dictionary distribution is blocked: verified local use does not authorize publication.",
        "exit_code": 3,
    }


@pytest.mark.parametrize(
    "argv", [["rules", "--json"], ["glossary", "validate", "words", "--json"]]
)
def test_dispatch_emit_mode_is_forwarded(monkeypatch, argv):
    monkeypatch.setattr(cli, "inventory", list)
    monkeypatch.setattr(cli, "load_glossary", lambda path: {"terms": []})
    calls = []
    monkeypatch.setattr(cli, "emit", lambda value, mode: calls.append((value, mode)))
    assert cli.main(argv) == 0
    assert len(calls) == 1 and calls[0][1] is True


def test_main_error_emit_mode_and_unknown_dispatch(monkeypatch):
    calls = []

    def failure(args):
        raise cli.DataError("Setup failure.")

    assert cli.dispatch(Namespace(command="unsupported")) == 3
    monkeypatch.setattr(cli, "dispatch", failure)
    monkeypatch.setattr(cli, "emit", lambda value, mode: calls.append((value, mode)))
    assert cli.main(["rules", "--json"]) == 3
    assert calls == [({"error": "Setup failure.", "exit_code": 3}, True)]


def test_check_uses_explicit_utf8_for_source_original_and_review_template(
    monkeypatch, tmp_path, capsys
):
    reads = []
    opens = []
    original_open = Path.open
    template = tmp_path / "review.json"

    def read(path, *, encoding):
        assert encoding is not None and codecs.lookup(encoding).name == "utf-8"
        reads.append(path)
        return "Original µ text." if path.name == "original" else "Current µ text."

    def open_file(path, mode="r", **kwargs):
        assert kwargs.get("encoding") is not None
        assert codecs.lookup(kwargs["encoding"]).name == "utf-8"
        opens.append((path, mode))
        return original_open(path, mode, **kwargs)

    class Dictionary:
        def __init__(self, path):
            pass

        def official_status(self, path):
            return {"distribution": "local-only"}

    monkeypatch.setattr(cli, "Dictionary", Dictionary)
    monkeypatch.setattr(cli, "load_model", lambda: None)
    monkeypatch.setattr(cli, "load_glossary", lambda path: {})
    monkeypatch.setattr(cli, "analyze", lambda *args: {"exit_code": 2})
    monkeypatch.setattr(cli, "review_template", lambda report: {"evidence": "2 µA"})
    monkeypatch.setattr(Path, "read_text", read)
    monkeypatch.setattr(Path, "open", open_file)
    assert (
        cli.main(
            [
                "check",
                "source",
                "--original",
                "original",
                "--text-type",
                "procedural",
                "--review-template",
                str(template),
                "--json",
            ]
        )
        == 2
    )
    assert reads == [Path("source"), Path("original")]
    assert opens == [(template, "x")]
    with original_open(template, encoding="utf-8") as handle:
        assert handle.read() == '{\n  "evidence": "2 µA"\n}\n'
    assert capsys.readouterr().out == '{\n  "exit_code": 2\n}\n'


def test_doctor_preserves_requested_json_mode(monkeypatch):
    calls = []

    class Dictionary:
        def __init__(self, path):
            pass

        def official_status(self, path):
            return {"distribution": "local-only"}

    monkeypatch.setattr(cli, "Dictionary", Dictionary)
    monkeypatch.setattr(
        cli, "load_model", lambda: SimpleNamespace(meta={"version": "3.8.0"})
    )
    monkeypatch.setattr(cli, "emit", lambda value, mode: calls.append((value, mode)))
    assert cli.main(["doctor", "--json"]) == 0
    assert len(calls) == 1 and calls[0][1] is True
