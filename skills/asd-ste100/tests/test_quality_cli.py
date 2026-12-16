import json
from argparse import Namespace
from io import StringIO
from pathlib import Path

import pytest

from ste100 import cli
from ste100.cli import emit
from ste100.data import DataError, Dictionary, digest


def test_human_report_includes_all_failures_and_pending_decisions(capsys):
    report = {
        "file": "source.md",
        "status": "blocked",
        "prerequisites": ["Dictionary missing"],
        "coverage": {"unsupported": [{"kind": "html", "start": 4, "end": 9}]},
        "findings": [
            {
                "position": {"line": 2, "column": 3},
                "level": "violation",
                "rule": "8.1",
                "message": "Semicolon",
            },
            {
                "position": None,
                "level": "review",
                "rule": "GR-3",
                "message": "Referent",
            },
        ],
        "review_tasks": [{"state": "pending"}, {"state": "satisfied"}],
        "notice": "Not certification",
    }
    emit(report, False)
    assert capsys.readouterr().out == (
        "source.md: blocked\n"
        "BLOCKED: Dictionary missing\n"
        "UNCHECKED: html (offsets 4..9)\n"
        "2:3 violation 8.1: Semicolon\n"
        "review review GR-3: Referent\n"
        "Pending contextual decisions: 1\n"
        "Not certification\n"
    )


def test_human_nonreport_json_and_json_report_modes(capsys):
    for value in ({"status": "blocked"}, {"findings": []}, {"ready": False}):
        emit(value, False)
        assert (
            capsys.readouterr().out
            == json.dumps(value, indent=2, ensure_ascii=False) + "\n"
        )


def test_json_report_mode_preserves_unicode(capsys):
    value = {"file": "µ.md", "status": "blocked", "findings": []}
    emit(value, True)
    assert (
        capsys.readouterr().out
        == json.dumps(value, indent=2, ensure_ascii=False) + "\n"
    )


def test_configuration_preserves_valid_adjacent_sections_and_counting_units(tmp_path):
    config = {
        "sections": [
            {"start": 0, "end": 4, "text_type": "procedural"},
            {"start": 4, "end": 8, "text_type": "descriptive"},
        ],
        "counting_units": [
            {"start": 0, "end": 2, "kind": "label", "evidence": "Approved label"},
            {"start": 2, "end": 8, "kind": "proper-name", "evidence": "Approved name"},
        ],
        "directives": ["Project instruction"],
    }
    path = tmp_path / "config.json"
    path.write_text(json.dumps(config))
    assert cli.validate_config(path, "Open it.") == config
    assert cli.validate_config(None, "Open it.") == {}


@pytest.mark.parametrize(
    "config,message",
    [
        ([], "Check configuration must be an object."),
        (
            {"disable": []},
            "Unknown configuration keys; disabling rules is not supported.",
        ),
        ({"sections": {}}, "sections must be a list."),
        ({"counting_units": None}, "counting_units must be a list."),
        ({"sections": [None]}, "sections: each span must be an object."),
        ({"counting_units": ["label"]}, "counting_units: each span must be an object."),
        (
            {"directives": "instruction"},
            "Directives must be nonempty references; they never disable checks.",
        ),
        (
            {"directives": [None]},
            "Directives must be nonempty references; they never disable checks.",
        ),
        (
            {"directives": ["  "]},
            "Directives must be nonempty references; they never disable checks.",
        ),
    ],
)
def test_configuration_errors_are_specific(config, message, tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(config))
    with pytest.raises(DataError) as exc:
        cli.validate_config(path, "Open it.")
    assert str(exc.value) == message


@pytest.mark.parametrize(
    "start,end",
    [
        (None, 4),
        (0, None),
        (True, 4),
        (0, True),
        ("0", 4),
        (0, "4"),
        (-1, 4),
        (0, 0),
        (4, 3),
        (0, 9),
    ],
)
def test_span_rejects_invalid_offsets_before_recording(start, end):
    spans = []
    with pytest.raises(DataError) as exc:
        cli.validate_span(
            {"start": start, "end": end, "text_type": "procedural"},
            "sections",
            "Open it.",
            spans,
        )
    assert str(exc.value) == "sections: invalid source offsets."
    assert spans == []


@pytest.mark.parametrize("start,end", [(1, 3), (0, 5), (2, 6)])
def test_span_rejects_intersections_without_changing_existing_spans(start, end):
    spans = [(1, 4)]
    with pytest.raises(DataError) as exc:
        cli.validate_span(
            {"start": start, "end": end, "text_type": "procedural"},
            "sections",
            "Open it.",
            spans,
        )
    assert str(exc.value) == "sections: overlapping spans."
    assert spans == [(1, 4)]


@pytest.mark.parametrize("text_type", ["procedural", "descriptive"])
def test_span_accepts_entire_source_and_records_offsets(text_type):
    spans = []
    cli.validate_span(
        {"start": 0, "end": 8, "text_type": text_type}, "sections", "Open it.", spans
    )
    assert spans == [(0, 8)]


@pytest.mark.parametrize(
    "kind",
    [
        "proper-name",
        "title",
        "label",
        "abbreviation",
        "identifier",
        "number-unit",
    ],
)
def test_counting_unit_all_supported_kinds(kind):
    assert (
        cli.validate_counting_unit({"kind": kind, "evidence": "Source approval"})
        is None
    )


@pytest.mark.parametrize(
    "item,message",
    [
        ({}, "Unknown counting-unit kind."),
        ({"kind": "unknown", "evidence": "source"}, "Unknown counting-unit kind."),
        ({"kind": "label"}, "Counting units require evidence."),
        ({"kind": "label", "evidence": 1}, "Counting units require evidence."),
        ({"kind": "label", "evidence": ""}, "Counting units require evidence."),
        ({"kind": "label", "evidence": "  "}, "Counting units require evidence."),
    ],
)
def test_counting_unit_specific_errors(item, message):
    with pytest.raises(DataError) as exc:
        cli.validate_counting_unit(item)
    assert str(exc.value) == message


def test_section_kind_is_not_optional():
    with pytest.raises(DataError) as exc:
        cli.validate_span(
            {"start": 0, "end": 1, "text_type": "mixed"}, "sections", "Open it.", []
        )
    assert str(exc.value) == "Sections need procedural or descriptive text_type."


def test_paths_explicit_environment_and_default_precedence(monkeypatch):
    monkeypatch.delenv("STE100_DICTIONARY", raising=False)
    bundled = Path(cli.__file__).resolve().parents[2] / "data" / "issue9"
    assert cli.paths(Namespace(dictionary=None, manifest=None)) == (
        str(bundled / "dictionary.json"),
        str(bundled / "manifest.json"),
    )
    monkeypatch.setenv("STE100_DICTIONARY", "private/words.json")
    assert cli.paths(Namespace(dictionary=None, manifest=None)) == (
        "private/words.json",
        "private/manifest.json",
    )
    assert cli.paths(
        Namespace(dictionary="selected/words.json", manifest="approval.json")
    ) == ("selected/words.json", "approval.json")


@pytest.mark.parametrize("words,exit_code", [(["panel"], 0), (["panel", "absent"], 4)])
def test_dictionary_lookup_complete_output(dictionary_path, words, exit_code, capsys):
    dictionary = Dictionary(dictionary_path)
    assert (
        cli.main(
            [
                "dictionary",
                "lookup",
                *words,
                "--dictionary",
                str(dictionary_path),
                "--json",
            ]
        )
        == exit_code
    )
    assert json.loads(capsys.readouterr().out) == {
        "edition": 9,
        "dictionary_sha256": dictionary.hash,
        "results": [
            {"query": word, "entries": dictionary.lookup(word)} for word in words
        ],
    }


@pytest.mark.parametrize("query,exit_code", [("panel", 0), ("absent", 4)])
def test_dictionary_search_complete_output(dictionary_path, query, exit_code, capsys):
    dictionary = Dictionary(dictionary_path)
    assert (
        cli.main(
            [
                "dictionary",
                "search",
                query,
                "--limit",
                "1",
                "--dictionary",
                str(dictionary_path),
                "--json",
            ]
        )
        == exit_code
    )
    assert json.loads(capsys.readouterr().out) == {
        "results": dictionary.search(query, 1),
        "limit": 1,
    }


@pytest.mark.parametrize("action", ["info", "validate"])
def test_dictionary_metadata_complete_output(simulated_verified_paths, action, capsys):
    path, manifest_path = simulated_verified_paths
    dictionary = Dictionary(path)
    assert (
        cli.main(
            [
                "dictionary",
                action,
                "--dictionary",
                str(path),
                "--manifest",
                str(manifest_path),
                "--json",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out) == {
        "edition": 9,
        "entries": len(dictionary.entries),
        "manifest": dictionary.official_status(manifest_path),
        "dictionary_sha256": dictionary.hash,
    }


def test_check_wires_source_configuration_original_and_review(
    monkeypatch,
    tmp_path,
    capsys,
    simulated_verified_paths,
):
    path, manifest = simulated_verified_paths
    original_path = tmp_path / "original.txt"
    original_path.write_text("Original instruction.", encoding="utf-8")
    config_path = tmp_path / "config.json"
    config_path.write_text('{"directives": ["Project instruction"]}')
    glossary_path = tmp_path / "glossary.json"
    governed_glossary = {
        "schema_version": 1,
        "terms": [
            {
                "term": "task queue",
                "meaning": "A test-only queue.",
                "kind": "TN",
                "category": 19,
                "domain": "tests",
                "approval_source": "test fixture",
                "referent": "queue",
                "forms": ["task queue"],
                "short_forms": [],
            }
        ],
    }
    glossary_path.write_text(json.dumps(governed_glossary))
    review_path = tmp_path / "review.json"
    review_path.write_text('{"reviewer": "Named reviewer"}')
    template_path = tmp_path / "template.json"
    model = object()
    calls = []
    report = {"exit_code": 2, "marker": "report"}

    def analyze(*args):
        calls.append(args)
        return report

    def apply_review(actual_report, review):
        assert actual_report is report
        assert review == {"reviewer": "Named reviewer"}
        actual_report["review_applied"] = True

    monkeypatch.setattr(cli, "analyze", analyze)
    monkeypatch.setattr(cli, "apply_review", apply_review)
    monkeypatch.setattr(
        cli, "review_template", lambda actual: {"marker": actual["marker"]}
    )
    monkeypatch.setattr(cli, "load_model", lambda: model)
    monkeypatch.setattr(cli.sys, "stdin", StringIO("Open the panel."))
    assert (
        cli.main(
            [
                "check",
                "--text-type",
                "mixed",
                "--format",
                "text",
                "--dictionary",
                str(path),
                "--manifest",
                str(manifest),
                "--original",
                str(original_path),
                "--config",
                str(config_path),
                "--glossary",
                str(glossary_path),
                "--review",
                str(review_path),
                "--review-template",
                str(template_path),
                "--json",
            ]
        )
        == 2
    )
    assert json.loads(capsys.readouterr().out) == {
        "exit_code": 2,
        "marker": "report",
        "review_applied": True,
    }
    assert template_path.read_text(encoding="utf-8") == '{\n  "marker": "report"\n}\n'
    assert len(calls) == 1
    (
        text,
        filename,
        text_type,
        fmt,
        dictionary,
        glossary,
        actual_model,
        errors,
        config,
        original,
    ) = calls[0]
    assert (text, filename, text_type, fmt) == ("Open the panel.", "-", "mixed", "text")
    assert dictionary.hash == Dictionary(path).hash
    assert dictionary.manifest == dictionary.official_status(manifest)
    assert glossary == governed_glossary
    assert actual_model is model
    assert errors == []
    assert config == {
        "directives": ["Project instruction"],
        "original_sha256": digest("Original instruction."),
    }
    assert original == "Original instruction."


@pytest.mark.parametrize(
    "suffix,expected_format",
    [
        (".MD", "markdown"),
        (".markdown", "markdown"),
        (".txt", "text"),
    ],
)
def test_check_infers_format_and_preserves_setup_errors(
    monkeypatch, tmp_path, capsys, suffix, expected_format
):
    source = tmp_path / f"source{suffix}"
    source.write_text("Open it.", encoding="utf-8")
    calls = []

    def missing_model():
        raise DataError("Local model missing.")

    def analyze(*args):
        calls.append(args)
        return {"exit_code": 3}

    missing_dictionary = tmp_path / "missing.json"
    monkeypatch.setattr(cli, "load_model", missing_model)
    monkeypatch.setattr(cli, "analyze", analyze)
    assert (
        cli.main(
            [
                "check",
                str(source),
                "--dictionary",
                str(missing_dictionary),
                "--text-type",
                "procedural",
                "--json",
            ]
        )
        == 3
    )
    assert json.loads(capsys.readouterr().out) == {"exit_code": 3}
    assert len(calls) == 1
    assert calls[0][0:4] == ("Open it.", str(source), "procedural", expected_format)
    assert calls[0][4:7] == (None, {"schema_version": 1, "terms": []}, None)
    assert calls[0][7] == [
        f"Cannot read JSON {missing_dictionary}: [Errno 2] No such file or directory: '{missing_dictionary}'",
        "Local model missing.",
    ]
    assert calls[0][8:] == ({}, None)


@pytest.mark.parametrize("model_missing", [False, True])
@pytest.mark.parametrize("manifest_missing", [False, True])
def test_doctor_complete_status_and_error_order(
    monkeypatch, capsys, model_missing, manifest_missing
):
    calls = []

    def model():
        calls.append("model")
        if model_missing:
            raise DataError("Model unavailable.")
        return Namespace(meta={"version": "fixture-model"})

    class DoctorDictionary:
        def __init__(self, path):
            calls.append(("dictionary", path))

        def official_status(self, path):
            calls.append(("manifest", path))
            if manifest_missing:
                raise DataError("Manifest unavailable.")
            return {"distribution": "local-only"}

    monkeypatch.setattr(cli, "load_model", model)
    monkeypatch.setattr(cli, "Dictionary", DoctorDictionary)
    expected_errors = (["Model unavailable."] if model_missing else []) + (
        ["Manifest unavailable."] if manifest_missing else []
    )
    assert cli.main(
        [
            "doctor",
            "--dictionary",
            "private/words.json",
            "--manifest",
            "private/approval.json",
            "--json",
        ]
    ) == (3 if expected_errors else 0)
    assert json.loads(capsys.readouterr().out) == {
        "ready": not expected_errors,
        "model": None if model_missing else "fixture-model",
        "errors": expected_errors,
        "dictionary": "private/words.json",
        "manifest": "private/approval.json",
    }
    assert calls == [
        "model",
        ("dictionary", "private/words.json"),
        ("manifest", "private/approval.json"),
    ]


@pytest.mark.parametrize(
    "argv,expected",
    [
        (
            ["check", "--text-type", "procedural"],
            {
                "command": "check",
                "json": False,
                "dictionary": None,
                "manifest": None,
                "file": "-",
                "text_type": "procedural",
                "format": None,
                "glossary": None,
                "config": None,
                "original": None,
                "review": None,
                "review_template": None,
            },
        ),
        (
            ["doctor"],
            {"command": "doctor", "json": False, "dictionary": None, "manifest": None},
        ),
        (["rules"], {"command": "rules", "json": False}),
        (
            ["dictionary", "lookup", "panel", "open"],
            {
                "command": "dictionary",
                "action": "lookup",
                "json": False,
                "dictionary": None,
                "manifest": None,
                "words": ["panel", "open"],
            },
        ),
        (
            ["dictionary", "search", "panel"],
            {
                "command": "dictionary",
                "action": "search",
                "json": False,
                "dictionary": None,
                "manifest": None,
                "query": "panel",
                "limit": 20,
            },
        ),
        (
            ["dictionary", "validate"],
            {
                "command": "dictionary",
                "action": "validate",
                "json": False,
                "dictionary": None,
                "manifest": None,
                "for_distribution": False,
            },
        ),
        (
            ["dictionary", "info"],
            {
                "command": "dictionary",
                "action": "info",
                "json": False,
                "dictionary": None,
                "manifest": None,
            },
        ),
        (
            ["glossary", "validate", "terms.json"],
            {
                "command": "glossary",
                "action": "validate",
                "file": "terms.json",
                "json": False,
            },
        ),
    ],
)
def test_all_parser_defaults_and_positional_contracts(argv, expected):
    assert vars(cli.build_parser().parse_args(argv)) == expected


@pytest.mark.parametrize(
    "argv",
    [
        [],
        ["check"],
        ["check", "--text-type", "unknown"],
        ["dictionary"],
        ["dictionary", "lookup"],
        ["dictionary", "search", "panel", "--limit", "0"],
        ["dictionary", "search", "panel", "--limit", "101"],
        ["dictionary", "search", "panel", "--limit", "1.5"],
        ["check", "--text-type", "procedural", "--format", "html"],
    ],
)
def test_parser_rejects_missing_required_values_and_invalid_choices(argv):
    with pytest.raises(SystemExit) as exc:
        cli.build_parser().parse_args(argv)
    assert exc.value.code == 2


def test_glossary_dispatch_preserves_count_and_fingerprint(
    monkeypatch, tmp_path, capsys
):
    calls = []
    glossary = {"schema_version": 1, "terms": [{"term": "one"}, {"term": "two"}]}
    monkeypatch.setattr(
        cli, "load_glossary", lambda path: calls.append(path) or glossary
    )
    assert cli.main(["glossary", "validate", "terms.json", "--json"]) == 0
    assert calls == ["terms.json"]
    assert json.loads(capsys.readouterr().out) == {
        "valid": True,
        "terms": 2,
        "sha256": digest(glossary),
    }


def test_rules_dispatch_retains_standard_and_complete_inventory(monkeypatch, capsys):
    rules = [
        {"id": "1.1", "text": "Synthetic rule"},
        {"id": "8.1", "text": "Another rule"},
    ]
    calls = []
    monkeypatch.setattr(cli, "inventory", lambda: calls.append("inventory") or rules)
    assert cli.main(["rules", "--json"]) == 0
    assert calls == ["inventory"]
    assert json.loads(capsys.readouterr().out) == {
        "standard": "Issue 9",
        "rules": rules,
    }


@pytest.mark.parametrize(
    "error",
    [
        DataError("Invalid source evidence."),
        OSError("Unreadable source."),
        UnicodeError("Invalid source encoding."),
    ],
)
def test_main_reports_supported_failures_with_exact_status(monkeypatch, capsys, error):
    def failing_dispatch(args):
        raise error

    monkeypatch.setattr(cli, "dispatch", failing_dispatch)
    assert cli.main(["rules", "--json"]) == 3
    assert json.loads(capsys.readouterr().out) == {"error": str(error), "exit_code": 3}
