import codecs
import json
from pathlib import Path

import pytest
from test_drafts import source as source  # noqa: PLC0414
from test_quality_scripts import importer as importer  # noqa: PLC0414

from ste100.data import DataError
from ste100.drafts import audit, enrich


@pytest.fixture
def utf8_outputs(monkeypatch):
    original_open = Path.open

    def open_file(path, mode="r", **kwargs):
        if mode == "x":
            assert kwargs.get("encoding") is not None
            assert codecs.lookup(kwargs["encoding"]).name == "utf-8"
            if path.suffix == ".csv":
                assert kwargs.get("newline") == ""
        return original_open(path, mode, **kwargs)

    monkeypatch.setattr(Path, "open", open_file)


def test_private_output_error_exact(importer, tmp_path):
    with pytest.raises(DataError) as exc:
        importer.private_output(tmp_path / "public.json")
    assert str(exc.value) == (
        "Generated data must be inside an ignored .ste100 directory, not published data."
    )


def test_write_new_output_and_created_list(importer, tmp_path, utf8_outputs):
    target = tmp_path / "data.json"
    created = []
    importer.write_new(target, {"message": "2 µA", "entries": [1, 2]}, created)
    assert created == [target]
    assert target.read_text(encoding="utf-8") == (
        '{\n  "message": "2 µA",\n  "entries": [\n    1,\n    2\n  ]\n}\n'
    )


def test_fields_complete_return_and_payloads(importer, source, tmp_path, utf8_outputs):
    candidate, extraction = source
    inputs = []
    for name, payload in (("candidate", candidate), ("extraction", extraction)):
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(payload))
        inputs.append(path)
    private = tmp_path / ".ste100"
    private.mkdir()
    target = private / "fields"
    assert importer.fields(*inputs, target) == {
        "output": str(target),
        "entries": len(candidate["entries"]),
        "engineering_status": "passed",
        "verification": "unreviewed",
        "manual_comparison": "separate-pending",
    }
    packet = enrich(candidate, extraction)
    assert (target / "field-drafts.json").read_text(encoding="utf-8") == (
        json.dumps(packet, ensure_ascii=False, indent=2) + "\n"
    )
    assert (target / "audit.json").read_text(encoding="utf-8") == (
        json.dumps(audit(packet, candidate, extraction), ensure_ascii=False, indent=2)
        + "\n"
    )
    with pytest.raises(DataError) as exc:
        importer.fields(*inputs, target)
    assert str(exc.value) == (
        "Field output directory already exists; do not overwrite review artifacts."
    )


def test_fields_cleanup_tolerates_already_removed_created_file(
    importer, source, monkeypatch, tmp_path
):
    candidate, extraction = source
    inputs = []
    for name, payload in (("candidate", candidate), ("extraction", extraction)):
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(payload))
        inputs.append(path)
    private = tmp_path / ".ste100"
    private.mkdir()
    target = private / "fields"
    original_open = Path.open

    def failing_open(path, *args, **kwargs):
        if path == target / "review.csv":
            (target / "field-drafts.json").unlink()
            raise UnicodeError("Synthetic encoding failure.")
        return original_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", failing_open)
    with pytest.raises(UnicodeError) as exc:
        importer.fields(*inputs, target)
    assert str(exc.value) == "Synthetic encoding failure."
    assert not target.exists()


def test_importer_top_level_help_and_required_command(importer, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["import-dictionary.py"])
    with pytest.raises(SystemExit) as exc:
        importer.main([])
    assert exc.value.code == 2
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        importer.main(["--help"])
    assert exc.value.code == 0
    assert " ".join(capsys.readouterr().out.split()) == (
        "usage: import-dictionary.py [-h] {extract,prepare,fields,inspect,audit,build,validate} ... "
        "Extract, inspect and test private field drafts, or assemble reviewed dictionaries. "
        "positional arguments: {extract,prepare,fields,inspect,audit,build,validate} "
        "fields Extract all fields into private unverified drafts and review CSV "
        "inspect Inspect unverified field drafts; never a compliance result "
        "audit Test every field draft against retained extraction evidence "
        "options: -h, --help show this help message and exit"
    )


@pytest.mark.parametrize("command", ["extract", "inspect", "audit"])
def test_importer_printed_output_format(importer, monkeypatch, capsys, command):
    result = {"message": "2 µA", "items": [1, 2]}
    monkeypatch.setattr(importer, "dispatch", lambda args: (result, 4))
    args = {
        "extract": [
            "extract",
            "source.pdf",
            "--first-page",
            "1",
            "--last-page",
            "2",
            "--output",
            ".ste100/words",
        ],
        "inspect": ["inspect", "packet", "query"],
        "audit": [
            "audit",
            "packet",
            "--candidate",
            "candidate",
            "--extraction",
            "extraction",
        ],
    }[command]
    assert importer.main(args) == 4
    captured = capsys.readouterr()
    assert (
        captured.out
        == json.dumps(result, indent=2, ensure_ascii=command == "extract") + "\n"
    )
    assert captured.err == ""


@pytest.mark.parametrize(
    "error",
    [
        DataError("Invalid packet."),
        OSError("Unreadable packet."),
        UnicodeError("Invalid encoding."),
        ImportError("PDF dependency unavailable."),
    ],
)
def test_importer_errors_are_reported_on_stderr(importer, monkeypatch, capsys, error):
    def failure(args):
        raise error

    monkeypatch.setattr(importer, "dispatch", failure)
    assert importer.main(["inspect", "packet", "query"]) == 3
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == json.dumps({"error": str(error), "exit_code": 3}) + "\n"


def test_fields_dispatch_preserves_all_arguments(importer, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(
        importer, "fields", lambda *args: calls.append(args) or {"entries": 2}
    )
    assert (
        importer.main(
            ["fields", "candidate", "--extraction", "extraction", "--output", "output"]
        )
        == 0
    )
    assert calls == [("candidate", "extraction", "output")]
    assert json.loads(capsys.readouterr().out) == {"entries": 2}


@pytest.mark.parametrize("matches,expected_code", [([], 4), ([{"headword": "µ"}], 0)])
def test_inspect_dispatch_preserves_packet_query_and_result(
    importer, monkeypatch, tmp_path, capsys, matches, expected_code
):
    path = tmp_path / "packet.json"
    path.write_text('{"packet": "synthetic"}')
    calls = []
    monkeypatch.setattr(importer, "lookup", lambda *args: calls.append(args) or matches)
    assert importer.main(["inspect", str(path), "query"]) == expected_code
    assert calls == [({"packet": "synthetic"}, "query")]
    assert (
        capsys.readouterr().out
        == json.dumps(
            {
                "verification": "unreviewed",
                "notice": "Inspection only, not lexical compliance.",
                "results": matches,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    )


@pytest.mark.parametrize("exception_type", ["syntax", "password"])
def test_pdf_errors_preserve_exact_reason(
    importer, monkeypatch, tmp_path, exception_type
):
    from pdfminer.pdfdocument import PDFPasswordIncorrect
    from pdfminer.pdfparser import PDFSyntaxError

    error = (PDFSyntaxError if exception_type == "syntax" else PDFPasswordIncorrect)(
        "Synthetic PDF error."
    )

    def fail(path):
        raise error

    monkeypatch.setattr("pdfplumber.open", fail)
    with pytest.raises(DataError) as exc:
        importer.extract(tmp_path / "source.pdf", tmp_path / "output.json", 1, 1)
    assert str(exc.value) == "Cannot extract this PDF: Synthetic PDF error."
    assert exc.value.__cause__ is error


def test_build_utf8_and_existing_output_error(
    importer, monkeypatch, simulated_verified_paths, tmp_path, utf8_outputs
):
    dictionary_path, manifest_path = simulated_verified_paths
    dictionary = json.loads(dictionary_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    monkeypatch.setattr(importer, "assemble", lambda *args: (dictionary, manifest))
    packet = tmp_path / "packet.json"
    packet.write_text("{}")
    private = tmp_path / ".ste100"
    private.mkdir()
    output = private / "verified"
    assert importer.build(
        packet, packet, packet, output, "Synthetic", "Local rights"
    ) == {
        "dictionary": str(output / "dictionary.json"),
        "entries": 2149,
        "distribution": "local-only",
        "verification": "recorded-review-not-ASD-certification",
    }
    with pytest.raises(DataError) as exc:
        importer.build(packet, packet, packet, output, "Synthetic", "Local rights")
    assert str(exc.value) == (
        "Build output directory already exists; do not overwrite reviewed data."
    )


def test_extract_selected_page_is_not_previous_page(
    importer, monkeypatch, tmp_path, utf8_outputs
):
    class Page:
        width, height = 612, 792

        def __init__(self, text):
            self.text = text

        def extract_words(self, **kwargs):
            return [{"text": self.text, "x0": 20, "x1": 40, "top": 60, "bottom": 70}]

        def extract_tables(self):
            return []

        def extract_text(self, **kwargs):
            return self.text

    class PDF:
        pages = (Page("first µ"), Page("second µ"))

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    source = tmp_path / "source.pdf"
    source.write_bytes(b"Synthetic PDF")
    calls = []
    monkeypatch.setattr("pdfplumber.open", lambda path: calls.append(path) or PDF())
    target = tmp_path / "extraction.json"
    assert importer.extract(source, target, 2, 2) == {
        "candidate": str(target),
        "pages": 1,
        "verified": False,
    }
    assert calls == [source]
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert payload["pages"][0]["pdf_page"] == 2
    assert payload["pages"][0]["text"] == "second µ"
    assert payload["pages"][0]["words"][0]["text"] == "second µ"
    assert (
        target.read_text(encoding="utf-8")
        == json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    )
    for first, last in ((0, 1), (2, 1), (1, 3)):
        with pytest.raises(DataError) as exc:
            importer.extract(source, target, first, last)
        assert str(exc.value) == "Page range is outside the PDF."
