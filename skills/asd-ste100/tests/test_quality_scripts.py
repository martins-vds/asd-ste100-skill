import hashlib
import importlib.util
import json

import pytest


@pytest.fixture
def importer():
    spec = importlib.util.spec_from_file_location(
        "scripts.import-dictionary", "scripts/import-dictionary.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_extract_and_prepare_dispatch_arguments_and_outputs(
    importer, tmp_path, monkeypatch, capsys
):
    private = tmp_path / ".ste100"
    private.mkdir()
    calls = []
    monkeypatch.setattr(
        importer,
        "extract",
        lambda *args: calls.append(args) or {"pages": 2, "verified": False},
    )
    output = private / "extract.json"
    assert (
        importer.main(
            [
                "extract",
                "source.pdf",
                "--first-page",
                "2",
                "--last-page",
                "3",
                "--output",
                str(output),
            ]
        )
        == 0
    )
    assert calls == [("source.pdf", output.resolve(), 2, 3)]
    assert json.loads(capsys.readouterr().out) == {"pages": 2, "verified": False}
    source = private / "source.json"
    source.write_text('{"synthetic": "evidence"}')
    candidate = {"entries": ["draft"], "unassigned": ["retained"]}

    def fake_prepare(*args, **kwargs):
        calls.append((args, kwargs))
        return candidate

    monkeypatch.setattr(importer, "prepare", fake_prepare)
    output = private / "prepare.json"
    assert (
        importer.main(
            [
                "prepare",
                str(source),
                "--columns",
                "100",
                "200",
                "300",
                "--even-page-columns",
                "90",
                "190",
                "290",
                "--body-top",
                "60",
                "--body-bottom",
                "700",
                "--output",
                str(output),
            ]
        )
        == 0
    )
    assert calls[-1] == (
        ({"synthetic": "evidence"}, [100.0, 200.0, 300.0], 60.0, 700.0),
        {"even_page_columns": [90.0, 190.0, 290.0]},
    )
    assert json.loads(output.read_text()) == candidate
    assert json.loads(capsys.readouterr().out) == {
        "candidate": str(output.resolve()),
        "entries": 1,
        "verified": False,
        "unassigned_lines": 1,
    }


@pytest.mark.parametrize(
    "option,distribution",
    [([], "local-only"), (["--distribution", "authorized"], "authorized")],
)
def test_build_dispatch_passes_all_review_and_rights_arguments(
    importer, monkeypatch, capsys, option, distribution
):
    calls = []
    monkeypatch.setattr(
        importer,
        "build",
        lambda *args: calls.append(args) or {"distribution": "local-only"},
    )
    assert (
        importer.main(
            [
                "build",
                "review.json",
                "--candidate",
                "candidate.json",
                "--extraction",
                "extract.json",
                "--output",
                ".ste100/verified",
                "--reviewer",
                "Reviewer",
                "--rights-reference",
                "local permission",
                *option,
            ]
        )
        == 0
    )
    assert calls == [
        (
            "review.json",
            "candidate.json",
            "extract.json",
            ".ste100/verified",
            "Reviewer",
            "local permission",
            distribution,
        )
    ]
    assert json.loads(capsys.readouterr().out) == {"distribution": "local-only"}


def test_validate_dispatch_checks_manifest_and_returns_checksum(
    importer, monkeypatch, capsys
):
    calls = []

    class FakeDictionary:
        hash = "a" * 64

        def __init__(self, path):
            calls.append(path)

        def official_status(self, path):
            calls.append(path)
            return {"distribution": "local-only"}

    monkeypatch.setattr(importer, "Dictionary", FakeDictionary)
    assert (
        importer.main(["validate", "dictionary.json", "--manifest", "manifest.json"])
        == 0
    )
    assert calls == ["dictionary.json", "manifest.json"]
    assert json.loads(capsys.readouterr().out) == {
        "valid": True,
        "dictionary_sha256": "a" * 64,
        "distribution": "local-only",
    }


@pytest.mark.parametrize("status,expected", [("passed", 0), ("needs-correction", 1)])
def test_audit_command_retains_failure_exit_and_unicode(
    importer, monkeypatch, tmp_path, capsys, status, expected
):
    packet = tmp_path / "packet.json"
    packet.write_text('{"text": "µ"}')
    calls = []

    def fake_audit(*args):
        calls.append(args)
        return {"engineering_status": status, "text": "µ"}

    monkeypatch.setattr(importer, "audit", fake_audit)
    assert (
        importer.main(
            [
                "audit",
                str(packet),
                "--candidate",
                str(packet),
                "--extraction",
                str(packet),
            ]
        )
        == expected
    )
    assert calls == [({"text": "µ"},) * 3]
    output = capsys.readouterr().out
    assert "µ" in output
    assert json.loads(output) == {"engineering_status": status, "text": "µ"}


@pytest.mark.parametrize(
    "command,expected",
    [
        ("extract", "01aedae45051f3a8d59688944e97c5fc2f7d3843a8392618052699e7f8afe338"),
        ("prepare", "2630fe9d8730ee925dac59de12ec3ebeacc27868002325fc6cfff1b7b7b82f36"),
        ("fields", "f86ec2e1aa135bfe630affe4bd560afa5911082fc07a7b5c1bafed9c550789fa"),
        ("inspect", "ef02ec532a8d17b4b5265db86848ab5adf91d5ae22b3af9947be6a648fcf7fc3"),
        ("audit", "b213680488df6f96be8caa1a6898f0f06ace0c6df784bc284009222486cb8d8f"),
        ("build", "22c03023b0ece717b89bb2adbbed04657e05ea222e984d07d8a1a47072e026c2"),
        (
            "validate",
            "e16d4a9f9c7aec45c787eeda1241cb64db68228a93f4d774205b89438e26d22c",
        ),
    ],
)
def test_all_importer_help_options_are_documented(
    importer, monkeypatch, capsys, command, expected
):
    monkeypatch.setattr("sys.argv", ["import-dictionary.py"])
    with pytest.raises(SystemExit) as exc:
        importer.main([command, "--help"])
    assert exc.value.code == 0
    text = capsys.readouterr().out
    assert f"usage: import-dictionary.py {command}" in text
    assert "-h, --help" in text
    # argparse wraps usage lines differently on supported Python versions.
    assert hashlib.sha256(" ".join(text.split()).encode()).hexdigest() == expected


def test_extraction_preserves_exact_page_evidence_and_options(
    importer, tmp_path, monkeypatch
):
    calls = []

    class Page:
        width, height = 612, 792

        def extract_words(self, **kwargs):
            calls.append(("words", kwargs))
            return [
                {
                    "text": "original synthetic row",
                    "x0": 20,
                    "x1": 40,
                    "top": 60,
                    "bottom": 70,
                }
            ]

        def extract_tables(self):
            calls.append(("tables",))
            return [["original", "synthetic", "table"]]

        def extract_text(self, **kwargs):
            calls.append(("text", kwargs))
            return "Positioned synthetic µ content"

    class PDF:
        pages = (Page(), Page())

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr("pdfplumber.open", lambda path: PDF())
    source = tmp_path / "synthetic.pdf"
    source.write_bytes(b"synthetic PDF bytes")
    output = tmp_path / "output.json"
    result = importer.extract(source, output, 2, 2)
    assert result == {"candidate": str(output), "pages": 1, "verified": False}
    assert calls == [
        ("words", {"keep_blank_chars": False}),
        ("tables",),
        ("text", {"layout": True}),
    ]
    assert json.loads(output.read_text()) == {
        "schema_version": 1,
        "kind": "extraction-candidate",
        "edition": 9,
        "source_sha256": hashlib.sha256(b"synthetic PDF bytes").hexdigest(),
        "warning": "Not a dictionary. Reconcile columns, wrapped/continued entries, forms, and notes against the PDF.",
        "pages": [
            {
                "pdf_page": 2,
                "width": 612,
                "height": 792,
                "words": [
                    {
                        "text": "original synthetic row",
                        "x0": 20,
                        "x1": 40,
                        "top": 60,
                        "bottom": 70,
                    }
                ],
                "tables": [["original", "synthetic", "table"]],
                "text": "Positioned synthetic µ content",
                "state": "unreviewed",
                "issues": [],
            }
        ],
    }
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert output.read_text(encoding="utf-8") == (
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    )


def test_no_text_page_is_reported_for_review(importer, tmp_path, monkeypatch):
    class Page:
        width, height = 612, 792

        def extract_words(self, **kwargs):
            return []

        def extract_tables(self):
            return []

        def extract_text(self, **kwargs):
            return None

    class PDF:
        pages = (Page(),)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr("pdfplumber.open", lambda path: PDF())
    source = tmp_path / "empty.pdf"
    source.write_bytes(b"empty synthetic")
    output = tmp_path / "empty.json"
    importer.extract(source, output, 1, 1)
    page = json.loads(output.read_text())["pages"][0]
    assert page["text"] is None and page["words"] == []
    assert page["issues"] == [
        "No extractable text: verify blank page or use reviewed OCR."
    ]
    assert page["state"] == "unreviewed"


def test_build_preserves_distinct_evidence_rights_and_complete_outputs(
    importer,
    monkeypatch,
    tmp_path,
    simulated_verified_paths,
):
    from ste100.data import digest

    dictionary_path, manifest_path = simulated_verified_paths
    dictionary = json.loads(dictionary_path.read_text())
    dictionary["entries"][0]["senses"] = ["A synthetic µ meaning."]
    manifest = json.loads(manifest_path.read_text())
    manifest["dictionary_sha256"] = digest(dictionary)
    calls = []

    def assemble(*args):
        calls.append(args)
        return dictionary, manifest

    monkeypatch.setattr(importer, "assemble", assemble)
    inputs = []
    for name in ("review", "candidate", "extraction"):
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps({"kind": name}))
        inputs.append(path)
    private = tmp_path / ".ste100"
    private.mkdir()
    target = private / "verified"
    assert importer.build(*inputs, target, "Named reviewer", "Local rights record") == {
        "dictionary": str(target / "dictionary.json"),
        "distribution": "local-only",
        "entries": 2149,
        "verification": "recorded-review-not-ASD-certification",
    }
    assert calls == [
        (
            {"kind": "review"},
            {"kind": "candidate"},
            {"kind": "extraction"},
            "Named reviewer",
            "Local rights record",
            "local-only",
        )
    ]
    assert (target / "dictionary.json").read_text(encoding="utf-8") == (
        json.dumps(dictionary, ensure_ascii=False, indent=2) + "\n"
    )
    assert (target / "manifest.json").read_text(encoding="utf-8") == (
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    )
    assert sorted(path.name for path in target.iterdir()) == [
        "dictionary.json",
        "manifest.json",
    ]


@pytest.mark.parametrize("external_file", [False, True])
@pytest.mark.parametrize("already_removed", [False, True])
def test_build_cleanup_removes_only_created_files_and_preserves_original_error(
    importer,
    monkeypatch,
    tmp_path,
    simulated_verified_paths,
    external_file,
    already_removed,
):
    from pathlib import Path

    dictionary_path, manifest_path = simulated_verified_paths
    dictionary = json.loads(dictionary_path.read_text())
    manifest = json.loads(manifest_path.read_text())
    monkeypatch.setattr(importer, "assemble", lambda *args: (dictionary, manifest))
    packet = tmp_path / "packet.json"
    packet.write_text("{}")
    private = tmp_path / ".ste100"
    private.mkdir()
    target = private / "verified"
    original_open = Path.open

    def failing_open(path, *args, **kwargs):
        if path == target / "manifest.json":
            if already_removed:
                (target / "dictionary.json").unlink()
            if external_file:
                (target / "other-worker.txt").write_text("Keep this artifact.")
            raise OSError("Synthetic output failure.")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", failing_open)
    with pytest.raises(OSError) as exc:
        importer.build(packet, packet, packet, target, "Reviewer", "Local rights")
    assert str(exc.value) == "Synthetic output failure."
    if external_file:
        assert sorted(path.name for path in target.iterdir()) == ["other-worker.txt"]
        assert (target / "other-worker.txt").read_text() == "Keep this artifact."
    else:
        assert not target.exists()


def test_review_row_keeps_every_source_field_and_blank_manual_decisions(importer):
    row = importer.review_row(
        {
            "id": "candidate-1",
            "headword_display": "SYNTHETIC",
            "headword": "synthetic",
            "pos": "n",
            "approval_guess": True,
            "forms": ["synthetic", "synthetics"],
            "forms_source": ["SYNTHETIC (n)"],
            "senses": ["A synthetic meaning."],
            "restrictions": ["Plural permitted."],
            "notes": ["A synthetic note."],
            "alternatives": ["OTHER"],
            "alternatives_source": ["OTHER (n)"],
            "approved_examples": ["Use 2 µA."],
            "nonapproved_examples": ["Original example."],
            "issues": ["Review source."],
            "source": {"pdf_pages": [1, 2], "printed_pages": ["9-1", "9-2"]},
            "raw_columns": [
                "Original word column",
                "Original meaning column",
                "Other",
                "Examples",
            ],
            "manual_decision": "Must not copy unverified input decisions.",
        }
    )
    assert row == {
        "candidate_id": "candidate-1",
        "headword_display": "SYNTHETIC",
        "headword": "synthetic",
        "pos": "n",
        "approval_guess": True,
        "forms": '["synthetic", "synthetics"]',
        "forms_source": '["SYNTHETIC (n)"]',
        "senses": '["A synthetic meaning."]',
        "restrictions": '["Plural permitted."]',
        "notes": '["A synthetic note."]',
        "alternatives": '["OTHER"]',
        "alternatives_source": '["OTHER (n)"]',
        "approved_examples": '["Use 2 µA."]',
        "nonapproved_examples": '["Original example."]',
        "issues": '["Review source."]',
        "pdf_pages": "[1, 2]",
        "printed_pages": '["9-1", "9-2"]',
        "word_column": "Original word column",
        "meaning_column": "Original meaning column",
        "manual_decision": "",
        "manual_evidence": "",
        "manual_corrections": "",
    }
