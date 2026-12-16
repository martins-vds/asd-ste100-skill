"""Explicit local model loading. Never download a model during analysis."""

import hashlib

from .data import DataError

MODEL = "en_core_web_sm"
MODEL_VERSION = "3.8.0"
SPACY_VERSION = "3.8.11"


def load_model():
    try:
        import spacy
    except ImportError as exc:
        raise DataError(f"Local NLP dependencies are incomplete: {exc}. Restore the locked environment.") from exc
    if spacy.__version__ != SPACY_VERSION:
        raise DataError(f"Expected spaCy {SPACY_VERSION}, found {spacy.__version__}; use the lockfile.")
    try:
        nlp = spacy.load(MODEL)
    except OSError as exc:
        raise DataError(f"Local {MODEL} {MODEL_VERSION} is missing. Install the documented model extra.") from exc
    if nlp.meta.get("version") != MODEL_VERSION:
        raise DataError(f"Expected {MODEL} {MODEL_VERSION}; found {nlp.meta.get('version')}.")
    if not {"parser", "tagger", "lemmatizer", "ner"}.issubset(nlp.pipe_names):
        raise DataError("The English pipeline lacks required local components.")
    nlp._ste100_fingerprint = hashlib.sha256(nlp.to_bytes()).hexdigest()
    return nlp
