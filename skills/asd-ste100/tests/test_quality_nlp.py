import builtins
import hashlib
from types import SimpleNamespace

import pytest
import spacy

from ste100.data import DataError
from ste100.nlp import load_model


@pytest.mark.parametrize("missing", ["parser", "tagger", "lemmatizer", "ner"])
def test_missing_pipeline_component_is_explicit(monkeypatch, missing):
    model = SimpleNamespace(
        meta={"version": "3.8.0"},
        pipe_names=[
            n for n in ("parser", "tagger", "lemmatizer", "ner") if n != missing
        ],
    )
    monkeypatch.setattr(spacy, "load", lambda name: model)
    with pytest.raises(DataError) as exc:
        load_model()
    assert str(exc.value) == "The English pipeline lacks required local components."


def test_model_bytes_fingerprint_and_local_name_are_exact(monkeypatch):
    calls = []
    model = SimpleNamespace(
        meta={"version": "3.8.0"},
        pipe_names=["parser", "tagger", "lemmatizer", "ner"],
        to_bytes=lambda: b"independent synthetic pipeline",
    )
    monkeypatch.setattr(spacy, "load", lambda name: calls.append(name) or model)
    assert load_model() is model
    assert calls == ["en_core_web_sm"]
    assert (
        model._ste100_fingerprint
        == hashlib.sha256(b"independent synthetic pipeline").hexdigest()
    )
    model.to_bytes = lambda: b"different bytes"
    load_model()
    assert model._ste100_fingerprint == hashlib.sha256(b"different bytes").hexdigest()


def test_spacy_version_and_model_version_error_details(monkeypatch):
    monkeypatch.setattr(spacy, "__version__", "0.1.0")
    with pytest.raises(DataError) as exc:
        load_model()
    assert str(exc.value) == "Expected spaCy 3.8.11, found 0.1.0; use the lockfile."
    monkeypatch.setattr(spacy, "__version__", "3.8.11")
    monkeypatch.setattr(
        spacy, "load", lambda name: SimpleNamespace(meta={"version": "1.2.3"})
    )
    with pytest.raises(DataError) as exc:
        load_model()
    assert str(exc.value) == "Expected en_core_web_sm 3.8.0; found 1.2.3."


def test_missing_local_model_has_specific_setup_error(monkeypatch):
    def missing(name):
        raise OSError("Not installed")

    monkeypatch.setattr(spacy, "load", missing)
    with pytest.raises(DataError) as exc:
        load_model()
    assert (
        str(exc.value)
        == "Local en_core_web_sm 3.8.0 is missing. Install the documented model extra."
    )


def test_missing_spacy_preserves_dependency_setup_reason(monkeypatch):
    original_import = builtins.__import__
    error = ImportError("Synthetic spaCy dependency unavailable")

    def missing(name, *args, **kwargs):
        if name == "spacy":
            raise error
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", missing)
    with pytest.raises(DataError) as exc:
        load_model()
    assert str(exc.value) == (
        "Local NLP dependencies are incomplete: Synthetic spaCy dependency unavailable. "
        "Restore the locked environment."
    )
    assert exc.value.__cause__ is error
