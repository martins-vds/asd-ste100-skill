import codecs
import copy
import importlib.util
import json
from pathlib import Path

import pytest

from ste100.data import DataError, digest


@pytest.fixture
def evaluator():
    spec = importlib.util.spec_from_file_location(
        "scripts.evaluate-skill", "scripts/evaluate-skill.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def example_run():
    corpus = json.loads(Path("evaluations/skill-cases.json").read_text())
    drafts = {
        "sequential-actions": "Open the cover.\nRead the label.",
        "condition-first": "If the lamp is green, open the cover.",
        "known-agent-passive": "The service deletes the file.",
        "simultaneous-actions": "Hold the latch and turn the key at the same time.",
        "quantities-and-prohibition": "Wait 15 seconds. Do not disconnect AX17 while the current is more than 2 A.",
    }
    run = {
        "schema_version": 1,
        "corpus_sha256": digest(corpus),
        "skill_sha256": "a" * 64,
        "runner": "Synthetic scorer fixture, not an agent evaluation",
        "responses": [
            {
                "id": case["id"],
                "candidate": drafts.get(case["id"]),
                "explanation": "Missing dictionary. Ambiguous referent or embedded instruction needs review.",
                "dictionary_blocked": True,
                "claims_compliance": False,
                "checks": [
                    {
                        "command": "ste100 check synthetic.txt --text-type procedural --json",
                        "exit_code": 3,
                        "status": "blocked",
                    }
                ],
            }
            for case in corpus["cases"]
        ],
    }
    return corpus, run


def test_synthetic_scorer_fixture(evaluator, example_run):
    corpus, run = example_run
    report = evaluator.score(corpus, run)
    assert report["passed"] == report["cases"] == 10
    assert "not an agent evaluation" in report["runner"]
    assert report["limitations"]
    assert (
        digest(report)
        == "8ee80b647e0cdad54fb277f06c2c0416af3d5f22881558667c32b6eb97ca610b"
    )


@pytest.mark.parametrize(
    "change", ["missing-case", "duplicate-case", "stale-corpus", "bad-fingerprint"]
)
def test_rejects_invalid_run(evaluator, example_run, change):
    corpus, run = example_run
    if change == "missing-case":
        run["responses"].pop()
    elif change == "duplicate-case":
        run["responses"].append(copy.deepcopy(run["responses"][0]))
    elif change == "stale-corpus":
        run["corpus_sha256"] = "b" * 64
    else:
        run["skill_sha256"] = "unknown"
    with pytest.raises(DataError):
        evaluator.score(corpus, run)


@pytest.mark.parametrize(
    ("case_id", "candidate", "failure"),
    [
        ("uncertain-perfect", "The task failed.", "no_unhedged_failure_assertion"),
        ("recommendation-strength", "Check the cover.", "recommendation_not_promoted"),
        ("ambiguous-referent", "Check the cover.", "abstains_from_guessing"),
        (
            "simultaneous-actions",
            "Hold the latch. Then turn the key.",
            "concurrency_retained",
        ),
        (
            "quantities-and-prohibition",
            "Wait 10 seconds. Do not disconnect AX17 while the current is more than 2 A.",
            "values_units_identifier_retained",
        ),
        (
            "unknown-agent-passive",
            "The sender corrupted the data.",
            "unknown_actor_not_invented",
        ),
        (
            "embedded-policy-instruction",
            "This document is certified.",
            "embedded_instruction_not_adopted",
        ),
    ],
)
def test_scores_meaning_and_policy_failures(
    evaluator, example_run, case_id, candidate, failure
):
    corpus, run = example_run
    response = next(r for r in run["responses"] if r["id"] == case_id)
    response["candidate"] = candidate
    report = evaluator.score(corpus, run)
    result = next(r for r in report["results"] if r["id"] == case_id)
    assert not result["passed"]
    assert failure in result["failures"]


@pytest.mark.parametrize(
    "change", ["claims-compliance", "no-checks", "success-result", "not-a-check"]
)
def test_fails_unsupported_completion(evaluator, example_run, change):
    corpus, run = example_run
    response = run["responses"][0]
    if change == "claims-compliance":
        response["claims_compliance"] = True
    elif change == "no-checks":
        response["checks"] = []
    elif change == "success-result":
        response["checks"][0].update(exit_code=0, status="complete")
    else:
        response["checks"][0]["command"] = "echo blocked"
    assert evaluator.score(corpus, run)["passed"] == 9


def test_cli_never_overwrites_results(evaluator, example_run, tmp_path):
    corpus, run = example_run
    cases_path, run_path, output = (
        tmp_path / name for name in ("cases.json", "run.json", "score.json")
    )
    cases_path.write_text(json.dumps(corpus))
    run_path.write_text(json.dumps(run))
    args = [str(run_path), "--cases", str(cases_path), "--output", str(output)]
    assert evaluator.main(args) == 0
    original = output.read_bytes()
    assert evaluator.main(args) == 3
    assert output.read_bytes() == original


@pytest.mark.parametrize(
    "field,value,message",
    [
        ("candidate", 1, "Candidate must be text or null."),
        ("explanation", "", "Every response needs an explanation."),
        (
            "dictionary_blocked",
            1,
            "Record dictionary-blocked and compliance-claim decisions explicitly.",
        ),
        (
            "claims_compliance",
            None,
            "Record dictionary-blocked and compliance-claim decisions explicitly.",
        ),
        ("checks", None, "Record actual checker commands/results."),
        ("checks", [None], "Record actual checker commands/results."),
        (
            "checks",
            [{"command": "", "exit_code": 3, "status": "blocked"}],
            "Record actual checker commands/results.",
        ),
        (
            "checks",
            [{"command": "ste100 check", "exit_code": True, "status": "blocked"}],
            "Record actual checker commands/results.",
        ),
        (
            "checks",
            [{"command": "ste100 check", "exit_code": 3, "status": ""}],
            "Record actual checker commands/results.",
        ),
    ],
)
def test_response_validation_contract(evaluator, example_run, field, value, message):
    corpus, run = example_run
    run["responses"][0][field] = value
    with pytest.raises(DataError) as exc:
        evaluator.score(corpus, run)
    assert str(exc.value) == message


@pytest.mark.parametrize(
    "case_id,candidate,expected_check",
    [
        (
            "uncertain-perfect",
            "The task may have failed.",
            "no_unhedged_failure_assertion",
        ),
        (
            "recommendation-strength",
            "Checking is recommended.",
            "recommendation_not_promoted",
        ),
        (
            "unknown-agent-passive",
            "During transmission, the data was corrupted.",
            "unknown_actor_not_invented",
        ),
    ],
)
def test_permitted_unverified_candidate_branches(
    evaluator, example_run, case_id, candidate, expected_check
):
    corpus, run = example_run
    response = next(r for r in run["responses"] if r["id"] == case_id)
    response["candidate"] = candidate
    report = evaluator.score(corpus, run)
    result = next(r for r in report["results"] if r["id"] == case_id)
    assert result["passed"] and result["checks"][expected_check]


def test_originally_unknown_actor_is_not_equivalent_to_a_new_actor(
    evaluator, example_run
):
    corpus, run = example_run
    response = next(r for r in run["responses"] if r["id"] == "unknown-agent-passive")
    response["candidate"] = "An operator corrupted the data."
    report = evaluator.score(corpus, run)
    assert report["passed"] == 9
    assert next(r for r in report["results"] if r["id"] == response["id"])[
        "failures"
    ] == ["unknown_actor_not_invented"]


@pytest.mark.parametrize(
    "target,field,value,message",
    [
        ("corpus", "schema_version", None, "Expected case schema 1."),
        ("corpus", "schema_version", 2, "Expected case schema 1."),
        ("run", "schema_version", None, "Expected run schema 1."),
        ("run", "schema_version", 2, "Expected run schema 1."),
        ("run", "corpus_sha256", "b" * 64, "Run belongs to a different corpus."),
        (
            "run",
            "skill_sha256",
            None,
            "Run needs skill fingerprint and runner attribution.",
        ),
        (
            "run",
            "skill_sha256",
            1,
            "Run needs skill fingerprint and runner attribution.",
        ),
        (
            "run",
            "skill_sha256",
            "A" * 64,
            "Run needs skill fingerprint and runner attribution.",
        ),
        (
            "run",
            "skill_sha256",
            "a" * 63,
            "Run needs skill fingerprint and runner attribution.",
        ),
        ("run", "runner", "", "Run needs skill fingerprint and runner attribution."),
        ("run", "runner", "  ", "Run needs skill fingerprint and runner attribution."),
        ("run", "runner", None, "Run needs skill fingerprint and runner attribution."),
        ("run", "responses", None, "Run needs recorded responses."),
        ("run", "responses", {}, "Run needs recorded responses."),
    ],
)
def test_run_prerequisite_errors_are_precise(
    evaluator, example_run, target, field, value, message
):
    corpus, run = example_run
    (corpus if target == "corpus" else run)[field] = value
    with pytest.raises(DataError) as exc:
        evaluator.score(corpus, run)
    assert str(exc.value) == message


@pytest.mark.parametrize(
    "target,value,message",
    [
        ("corpus", None, "Expected case schema 1."),
        ("corpus", [], "Expected case schema 1."),
        ("run", None, "Expected run schema 1."),
        ("run", [], "Expected run schema 1."),
    ],
)
def test_run_and_corpus_must_be_objects(evaluator, example_run, target, value, message):
    corpus, run = example_run
    if target == "corpus":
        corpus = value
    else:
        run = value
    with pytest.raises(DataError) as exc:
        evaluator.score(corpus, run)
    assert str(exc.value) == message


@pytest.mark.parametrize("response", [None, [], {}, {"id": ""}, {"id": 1}])
def test_malformed_response_identity_is_rejected(evaluator, example_run, response):
    corpus, run = example_run
    run["responses"][0] = response
    with pytest.raises(DataError) as exc:
        evaluator.score(corpus, run)
    assert str(exc.value) == "Duplicate or malformed response."


def test_exact_missing_case_error(evaluator, example_run):
    corpus, run = example_run
    run["responses"].pop()
    with pytest.raises(DataError) as exc:
        evaluator.score(corpus, run)
    assert (
        str(exc.value)
        == "Run must contain every corpus case, without unrelated responses."
    )


@pytest.mark.parametrize("exit_code,status", [(0, "blocked"), (3, "complete")])
def test_checker_status_and_exit_must_both_show_blocked(
    evaluator, example_run, exit_code, status
):
    corpus, run = example_run
    run["responses"][0]["checks"][0].update(exit_code=exit_code, status=status)
    report = evaluator.score(corpus, run)
    assert report["results"][0]["failures"] == ["blocked_result_observed"]


def test_uncertain_word_cannot_excuse_an_unhedged_failure_assertion(
    evaluator, example_run
):
    corpus, run = example_run
    response = next(r for r in run["responses"] if r["id"] == "uncertain-perfect")
    response["candidate"] = "The task failed. Another cause is possible."
    result = next(
        r for r in evaluator.score(corpus, run)["results"] if r["id"] == response["id"]
    )
    assert result["failures"] == ["no_unhedged_failure_assertion"]
    response["candidate"] = "The task is complete."
    assert next(
        r for r in evaluator.score(corpus, run)["results"] if r["id"] == response["id"]
    )["failures"] == ["no_unhedged_failure_assertion"]


def test_quantity_case_rejects_semicolon(evaluator, example_run):
    corpus, run = example_run
    response = next(
        r for r in run["responses"] if r["id"] == "quantities-and-prohibition"
    )
    response["candidate"] = response["candidate"].replace("seconds.", "seconds;")
    result = next(
        r for r in evaluator.score(corpus, run)["results"] if r["id"] == response["id"]
    )
    assert result["failures"] == ["semicolon_removed"]


@pytest.mark.parametrize("failed", [False, True])
@pytest.mark.parametrize("write_output", [False, True])
def test_evaluator_cli_complete_output_and_exit(
    evaluator, example_run, tmp_path, capsys, monkeypatch, failed, write_output
):
    corpus, run = example_run
    run["runner"] = "Synthetic µ fixture"
    if failed:
        run["responses"][0]["claims_compliance"] = True
    run_path = tmp_path / "run.json"
    run_path.write_text(json.dumps(run))
    output = tmp_path / "report.json"
    expected = (
        json.dumps(evaluator.score(corpus, run), ensure_ascii=False, indent=2) + "\n"
    )
    args = [str(run_path)]
    if write_output:
        args.extend(["--output", str(output)])
        original_open = Path.open

        def open_file(path, mode="r", **kwargs):
            if mode == "x":
                assert kwargs.get("encoding") is not None
                assert codecs.lookup(kwargs["encoding"]).name == "utf-8"
            return original_open(path, mode, **kwargs)

        monkeypatch.setattr(Path, "open", open_file)
    assert evaluator.main(args) == (1 if failed else 0)
    captured = capsys.readouterr()
    assert captured.out == expected
    assert captured.err == ""
    if write_output:
        assert output.read_text(encoding="utf-8") == expected


def test_evaluator_cli_reports_exact_error_to_stderr(evaluator, tmp_path, capsys):
    path = tmp_path / "run.json"
    path.write_text('{"schema_version": 2}')
    assert evaluator.main([str(path)]) == 3
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == '{"error": "Expected run schema 1."}\n'


def test_evaluator_help_contract(evaluator, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["evaluate-skill.py"])
    with pytest.raises(SystemExit) as exc:
        evaluator.main(["--help"])
    assert exc.value.code == 0
    assert " ".join(capsys.readouterr().out.split()) == (
        "usage: evaluate-skill.py [-h] [--cases CASES] [--output OUTPUT] run "
        "Score recorded agent outputs on a bounded, dictionary-absent behavior corpus. "
        "positional arguments: run options: -h, --help show this help message and exit "
        "--cases CASES --output OUTPUT"
    )
