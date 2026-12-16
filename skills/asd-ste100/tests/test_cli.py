import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from ste100.cli import main
from ste100.data import DataError


@pytest.fixture(autouse=True)
def local_model(monkeypatch, nlp):
    monkeypatch.setattr("ste100.cli.load_model", lambda: nlp)


def test_missing_dictionary_blocks_check(tmp_path, capsys):
    text = tmp_path / "input.txt"
    text.write_text("Open the panel.")
    code = main(["check", str(text), "--text-type", "procedural",
                 "--dictionary", str(tmp_path / "missing.json"), "--json"])
    result = json.loads(capsys.readouterr().out)
    assert code == 3 and result["status"] == "blocked"
    assert result["rule_outcomes"]
    assert result["review_tasks"]


def test_synthetic_dictionary_cannot_produce_cli_pass(dictionary_path, tmp_path, capsys):
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}")
    text = tmp_path / "input.txt"
    text.write_text("Open the panel.")
    assert main(["check", str(text), "--text-type", "procedural",
                 "--dictionary", str(dictionary_path), "--manifest", str(manifest), "--json"]) == 3
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "blocked"


def test_dictionary_batch_lookup_and_no_match(dictionary_path, capsys):
    args = ["dictionary", "lookup", "panel", "MISSING", "--dictionary", str(dictionary_path), "--json"]
    assert main(args) == 4
    result = json.loads(capsys.readouterr().out)
    assert result["results"][0]["entries"]
    assert not result["results"][1]["entries"]


def test_glossary_validation_is_explicit(tmp_path, capsys):
    path = tmp_path / "glossary.json"
    path.write_text('{"schema_version": 1, "terms": ["not a term"]}')
    assert main(["glossary", "validate", str(path), "--json"]) == 3
    assert "error" in json.loads(capsys.readouterr().out)


def test_doctor_reports_missing_model(tmp_path, capsys, monkeypatch):
    def missing():
        raise DataError("Local model missing.")
    monkeypatch.setattr("ste100.cli.load_model", missing)
    assert main(["doctor", "--dictionary", str(tmp_path / "missing"), "--json"]) == 3
    result = json.loads(capsys.readouterr().out)
    assert any("model missing" in error for error in result["errors"])


def test_invalid_config_cannot_disable_rules(tmp_path, capsys):
    config = tmp_path / "config.json"
    config.write_text('{"disable": ["8.1"]}')
    text = tmp_path / "input.txt"
    text.write_text("Open it.")
    assert main(["check", str(text), "--text-type", "descriptive", "--config", str(config), "--json"]) == 3
    assert "Unknown configuration" in capsys.readouterr().out


@pytest.mark.parametrize("config", [
    {"sections": [{"start": 10, "end": 99, "text_type": "procedural"}]},
    {"counting_units": [{"start": 0, "end": 4, "kind": "label", "evidence": ""}]},
    {"sections": [{"start": 0, "end": 5, "text_type": "procedural"},
                  {"start": 2, "end": 8, "text_type": "descriptive"}]},
])
def test_malformed_ranges_are_errors(config, tmp_path, capsys):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(config))
    text = tmp_path / "input.txt"
    text.write_text("Open it.")
    assert main(["check", str(text), "--text-type", "mixed", "--config", str(path), "--json"]) == 3
    assert "error" in json.loads(capsys.readouterr().out)


def test_review_template_never_overwrites(tmp_path, capsys):
    text = tmp_path / "input.txt"
    text.write_text("Open it.")
    template = tmp_path / "review.json"
    args = ["check", str(text), "--text-type", "descriptive",
            "--review-template", str(template), "--json"]
    main(args)
    capsys.readouterr()
    before = template.read_text()
    assert main(args) == 3
    assert template.read_text() == before


def test_original_change_invalidates_review_binding(tmp_path, capsys):
    text = tmp_path / "input.txt"
    text.write_text("Open it.")
    original = tmp_path / "original.txt"
    original.write_text("First source.")
    args = ["check", str(text), "--text-type", "descriptive", "--original", str(original), "--json"]
    main(args)
    first = json.loads(capsys.readouterr().out)["binding"]
    original.write_text("Second source.")
    main(args)
    assert first != json.loads(capsys.readouterr().out)["binding"]


@pytest.mark.parametrize("argument", ["--baseline", "--disable", "--selftest"])
def test_legacy_bypass_rejected(argument):
    result = subprocess.run([sys.executable, "scripts/ste-lint.py", argument],
                            capture_output=True, text=True)
    assert result.returncode != 0
    assert "removed" in result.stderr


def test_installed_module_and_legacy_entry_point(tmp_path):
    result = subprocess.run([sys.executable, "-m", "ste100", "--version"],
                            capture_output=True, text=True)
    assert result.returncode == 0 and result.stdout.strip() == "1.0.0"
    script = str(Path("scripts/ste-lint.py").resolve())
    command = [sys.executable, script, "--text-type", "procedural", "--json"]
    bundled = {k: v for k, v in os.environ.items() if k != "STE100_DICTIONARY"}
    result = subprocess.run(command, input="Open the panel.", capture_output=True, text=True,
                            cwd=tmp_path, env=bundled)
    report = json.loads(result.stdout)
    assert report["prerequisites"] == []
    assert [f["excerpt"] for f in report["findings"] if f["rule"] == "1.1"] == ["panel"]
    missing = {**os.environ, "STE100_DICTIONARY": str(tmp_path / "missing.json")}
    result = subprocess.run(command, input="Open the panel.", capture_output=True, text=True, env=missing)
    assert result.returncode == 3
    assert json.loads(result.stdout)["status"] == "blocked"


def test_offline_analysis_and_lookup(monkeypatch, nlp, dictionary, glossary):
    import socket

    from ste100.checker import analyze
    def forbidden(*args, **kwargs):
        pytest.fail("Analysis attempted a network connection.")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    assert dictionary.lookup("panel")
    result = analyze("Open the panel.", "x.txt", "procedural", "text", dictionary, glossary, nlp)
    assert result["exit_code"] == 3  # Synthetic dictionary remains an explicit prerequisite blocker.


def test_full_cli_review_protocol_with_simulated_attestation(simulated_verified_paths, tmp_path, capsys):
    dictionary, manifest = simulated_verified_paths
    text = tmp_path / "procedure.txt"
    text.write_text("Open the panel.")
    review_path = tmp_path / "review.json"
    args = ["check", str(text), "--text-type", "procedural", "--dictionary", str(dictionary),
            "--manifest", str(manifest), "--json"]
    assert main(args + ["--review-template", str(review_path)]) == 2
    first = json.loads(capsys.readouterr().out)
    assert first["status"] == "review-required"
    assert not first["prerequisites"]
    review = json.loads(review_path.read_text())
    review.update(reviewer="SIMULATED test reviewer", reviewer_type="agent")
    for decision in review["decisions"]:
        decision.update(decision="satisfied", evidence="SIMULATED fixture decision, not a real compliance review.")
    review_path.write_text(json.dumps(review))
    assert main(args + ["--review", str(review_path)]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["status"] == "checks-and-recorded-review-complete"
    assert result["reviewer"]["type"] == "agent"
    assert "not independent certification" in result["notice"]


def test_distribution_validation_rejects_local_use(simulated_verified_paths, capsys):
    dictionary, manifest = simulated_verified_paths
    args = ["dictionary", "validate", "--dictionary", str(dictionary), "--manifest", str(manifest), "--json"]
    assert main(args) == 0
    capsys.readouterr()
    assert main(args + ["--for-distribution"]) == 3
    assert "does not authorize" in json.loads(capsys.readouterr().out)["error"]


def test_distribution_validation_accepts_explicit_attestation(simulated_verified_paths, capsys):
    dictionary, manifest = simulated_verified_paths
    content = json.loads(manifest.read_text())
    content.update(distribution="authorized", rights_reference="SIMULATED permission, test only")
    manifest.write_text(json.dumps(content))
    assert main(["dictionary", "validate", "--dictionary", str(dictionary),
                 "--manifest", str(manifest), "--for-distribution", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["manifest"]["distribution"] == "authorized"
