import copy

import pytest

from ste100.data import DataError
from ste100.nlp import load_model


def test_model_fingerprint_is_reproducible(nlp):
    another = load_model()
    assert nlp._ste100_fingerprint == another._ste100_fingerprint


def test_missing_model_has_setup_error(monkeypatch):
    def missing(*args, **kwargs):
        raise OSError("No model.")
    monkeypatch.setattr("spacy.load", missing)
    with pytest.raises(DataError, match="missing"):
        load_model()


def test_wrong_model_version_is_rejected(monkeypatch, nlp):
    original = copy.deepcopy(nlp.meta)
    nlp.meta["version"] = "0.0.0"
    monkeypatch.setattr("spacy.load", lambda name: nlp)
    try:
        with pytest.raises(DataError, match="Expected"):
            load_model()
    finally:
        nlp.meta = original


def test_wrong_spacy_version_is_rejected(monkeypatch):
    monkeypatch.setattr("spacy.__version__", "0.0.0")
    with pytest.raises(DataError, match="Expected"):
        load_model()
