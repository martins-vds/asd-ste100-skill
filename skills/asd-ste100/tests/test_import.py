import importlib.util
from pathlib import Path

import pytest

from ste100.data import DataError


@pytest.fixture
def importer():
    spec = importlib.util.spec_from_file_location("scripts.import-dictionary", "scripts/import-dictionary.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_extract_candidates_preserves_evidence_not_approval(importer, tmp_path, monkeypatch):
    class Page:
        width, height = 612, 792
        def extract_words(self, **kwargs):
            return [{"text": "synthetic", "x0": 20, "top": 30, "x1": 60, "bottom": 40}]
        def extract_tables(self):
            return [["synthetic", "four", "column", "candidate"]]
        def extract_text(self, **kwargs):
            return "Synthetic candidate only."
    class PDF:
        pages = [Page()]
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
    monkeypatch.setattr("pdfplumber.open", lambda path: PDF())
    source = tmp_path / "synthetic.pdf"
    source.write_bytes(b"synthetic test source, not a real standard")
    target = tmp_path / "candidate.json"
    result = importer.extract(source, target, 1, 1)
    assert not result["verified"]
    import json
    payload = json.loads(target.read_text())
    assert payload["kind"] == "extraction-candidate"
    assert payload["pages"][0]["words"][0]["x0"] == 20
    assert payload["pages"][0]["state"] == "unreviewed"
    assert "entries" not in payload
    with pytest.raises(FileExistsError):
        importer.extract(source, target, 1, 1)


def test_extract_rejects_bad_page_range(importer, tmp_path, monkeypatch):
    class PDF:
        pages = []
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
    source = tmp_path / "synthetic.pdf"
    source.write_bytes(b"synthetic")
    monkeypatch.setattr("pdfplumber.open", lambda path: PDF())
    with pytest.raises(DataError, match="range"):
        importer.extract(source, tmp_path / "candidate.json", 1, 2)


def test_extract_command_rejects_public_output(importer, tmp_path):
    assert importer.main(["extract", str(tmp_path / "source.pdf"),
                          "--first-page", "1", "--last-page", "1",
                          "--output", str(tmp_path / "public.json")]) == 3


def test_build_runs_provenance_validator_and_never_overwrites(
    importer, tmp_path, monkeypatch, simulated_verified_paths,
):
    import json
    dictionary_path, manifest_path = simulated_verified_paths
    dictionary = json.loads(dictionary_path.read_text())
    manifest = json.loads(manifest_path.read_text())
    monkeypatch.setattr(importer, "assemble", lambda *args: (dictionary, manifest))
    packet = tmp_path / "empty-packet.json"
    packet.write_text("{}")
    parent = tmp_path / ".ste100"
    parent.mkdir()
    output = parent / "verified"
    result = importer.build(packet, packet, packet, output, "Test", "Synthetic local rights")
    assert result["distribution"] == "local-only"
    assert json.loads((output / "dictionary.json").read_text()) == dictionary
    with pytest.raises(DataError, match="already exists"):
        importer.build(packet, packet, packet, output, "Test", "Synthetic local rights")


def test_failed_build_never_leaves_verified_output(
    importer, tmp_path, monkeypatch, simulated_verified_paths,
):
    import json
    dictionary_path, manifest_path = simulated_verified_paths
    dictionary = json.loads(dictionary_path.read_text())
    manifest = json.loads(manifest_path.read_text())
    manifest["dictionary_sha256"] = "wrong"
    monkeypatch.setattr(importer, "assemble", lambda *args: (dictionary, manifest))
    packet = tmp_path / "empty-packet.json"
    packet.write_text("{}")
    parent = tmp_path / ".ste100"
    parent.mkdir()
    output = parent / "verified"
    with pytest.raises(DataError, match="checksum"):
        importer.build(packet, packet, packet, output, "Test", "Synthetic local rights")
    assert not output.exists()
