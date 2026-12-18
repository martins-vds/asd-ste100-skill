import importlib.util
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.fixture
def gate():
    script = Path(__file__).resolve().parents[1] / "scripts" / "agent-gate.py"
    spec = importlib.util.spec_from_file_location("agent_gate", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def configure(root, files):
    (root / ".ste100.json").write_text(json.dumps({"files": files}))


def test_missing_configuration_is_opt_in_but_ci_requires_it(gate, tmp_path):
    assert gate.check_workspace(tmp_path, require_config=False) == []
    with pytest.raises(gate.GateError, match="Missing"):
        gate.check_workspace(tmp_path, require_config=True)


def test_runs_all_configured_checks_and_reports_every_nonpassing_result(
    gate, tmp_path, monkeypatch
):
    (tmp_path / "one.md").write_text("one")
    (tmp_path / "two.md").write_text("two")
    (tmp_path / "review.json").write_text("{}")
    configure(
        tmp_path,
        [
            {"path": "one.md", "text_type": "procedural", "review": "review.json"},
            {"path": "two.md", "text_type": "descriptive"},
        ],
    )
    calls = []

    def run(args, **kwargs):
        calls.append((args, kwargs))
        return subprocess.CompletedProcess(
            args, 2 if len(calls) == 1 else 3, "pending", ""
        )

    monkeypatch.setattr(gate.subprocess, "run", run)
    failures = gate.check_workspace(tmp_path, require_config=True)
    assert len(failures) == 2
    assert "checker exit 2" in failures[0]
    assert "checker exit 3" in failures[1]
    assert calls[0][0][:3] == ["uv", "run", "--no-sync"]
    assert calls[0][0][-2:] == ["--review", str(tmp_path / "review.json")]
    assert calls[0][1]["cwd"] == tmp_path


def test_passing_document_does_not_block(gate, tmp_path, monkeypatch):
    (tmp_path / "one.md").write_text("one")
    configure(tmp_path, [{"path": "one.md", "text_type": "procedural"}])
    monkeypatch.setattr(
        gate.subprocess,
        "run",
        lambda args, **kwargs: subprocess.CompletedProcess(args, 0, "{}", ""),
    )
    assert gate.check_workspace(tmp_path, require_config=True) == []


def test_glob_expands_nested_files_and_per_file_options(gate, tmp_path, monkeypatch):
    (tmp_path / "docs" / "nested").mkdir(parents=True)
    (tmp_path / "docs" / "a.md").write_text("a")
    (tmp_path / "docs" / "nested" / "b.md").write_text("b")
    (tmp_path / "docs" / "ignored.txt").write_text("ignored")
    (tmp_path / "reviews" / "docs" / "nested").mkdir(parents=True)
    (tmp_path / "reviews" / "docs" / "a.md.json").write_text("{}")
    (tmp_path / "reviews" / "docs" / "nested" / "b.md.json").write_text("{}")
    configure(
        tmp_path,
        [
            {
                "glob": "docs/**/*.md",
                "text_type": "descriptive",
                "review": "reviews/{path}.json",
            }
        ],
    )
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, "{}", "")

    monkeypatch.setattr(gate.subprocess, "run", run)
    assert gate.check_workspace(tmp_path, require_config=True) == []
    assert len(calls) == 2
    for call, name in zip(calls, ["docs/a.md", "docs/nested/b.md"]):
        assert call[call.index("check") + 1] == str(tmp_path / name)
        assert call[call.index("--review") + 1] == str(
            tmp_path / "reviews" / f"{name}.json"
        )


@pytest.mark.parametrize(
    "files,error",
    [
        ([{"glob": "missing/**/*.md", "text_type": "descriptive"}], "matched no files"),
        ([{"glob": "../*.md", "text_type": "descriptive"}], "relative"),
        ([{"glob": "/tmp/*.md", "text_type": "descriptive"}], "relative"),
        ([{"glob": "a/**bad/*.md", "text_type": "descriptive"}], "Invalid glob"),
        (
            [{"glob": "*.md", "path": "one.md", "text_type": "descriptive"}],
            "exactly one",
        ),
        (
            [
                {"path": "one.md", "text_type": "descriptive"},
                {"glob": "*.md", "text_type": "descriptive"},
            ],
            "Duplicate",
        ),
        (
            [
                {
                    "glob": "*.md",
                    "text_type": "descriptive",
                    "review": "reviews/{path}.json",
                }
            ],
            "review is not a file",
        ),
    ],
)
def test_glob_configuration_errors_block(gate, tmp_path, files, error):
    (tmp_path / "one.md").write_text("one")
    configure(tmp_path, files)
    with pytest.raises(gate.GateError, match=error):
        gate.check_workspace(tmp_path, require_config=True)


def test_glob_rejects_file_symlink_outside_workspace(gate, tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (tmp_path / "outside.md").write_text("outside")
    (root / "link.md").symlink_to(tmp_path / "outside.md")
    configure(root, [{"glob": "*.md", "text_type": "descriptive"}])
    with pytest.raises(gate.GateError, match="inside the workspace"):
        gate.check_workspace(root, require_config=True)


@pytest.mark.parametrize(
    "files, error",
    [
        ([], "nonempty"),
        ([{"path": "../outside.md", "text_type": "procedural"}], "inside"),
        ([{"path": "one.md", "text_type": "unknown"}], "text_type"),
        (
            [{"path": "one.md", "text_type": "procedural", "disable": "x"}],
            "supported options",
        ),
        (
            [
                {"path": "one.md", "text_type": "procedural"},
                {"path": "one.md", "text_type": "descriptive"},
            ],
            "Duplicate",
        ),
    ],
)
def test_invalid_configuration_blocks_before_checking(gate, tmp_path, files, error):
    (tmp_path / "one.md").write_text("one")
    configure(tmp_path, files)
    with pytest.raises(gate.GateError, match=error):
        gate.check_workspace(tmp_path, require_config=True)


def test_hook_blocks_once_and_avoids_stop_loop(gate, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(gate, "workspace_root", lambda cwd: cwd)
    monkeypatch.setattr(
        gate, "check_workspace", lambda *args, **kwargs: ["review required"]
    )
    monkeypatch.setattr(
        gate.sys, "stdin", io.StringIO(json.dumps({"cwd": str(tmp_path)}))
    )
    assert gate.main(["--hook"]) == 0
    response = json.loads(capsys.readouterr().out)
    assert response["decision"] == "block"
    assert "review required" in response["reason"]
    monkeypatch.setattr(
        gate.sys,
        "stdin",
        io.StringIO(json.dumps({"cwd": str(tmp_path), "stop_hook_active": True})),
    )
    assert gate.main(["--hook"]) == 0
    assert json.loads(capsys.readouterr().out) == {}


def test_ci_returns_failure_for_missing_configuration(gate, tmp_path, capsys):
    assert gate.main(["--ci", "--root", str(tmp_path)]) == 1
    assert "Missing" in capsys.readouterr().err


def test_real_hook_and_ci_reject_unreviewed_document(gate, tmp_path):
    (tmp_path / "procedure.md").write_text("Open the door.\n")
    configure(tmp_path, [{"glob": "*.md", "text_type": "procedural"}])
    script = str(Path(gate.__file__).resolve())
    hook = subprocess.run(
        [sys.executable, script, "--hook"],
        input=json.dumps({"cwd": str(tmp_path)}),
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(hook.stdout)["decision"] == "block"
    ci = subprocess.run(
        [sys.executable, script, "--ci", "--root", str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ci.returncode == 1
    assert "checker exit" in ci.stderr
