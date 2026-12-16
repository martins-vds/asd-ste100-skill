import os
from pathlib import Path

import pytest

from ste100.data import Dictionary


@pytest.mark.official
def test_official_dictionary_acceptance():
    path = os.environ.get("STE100_DICTIONARY")
    assert path, "Official-data gate BLOCKED: set STE100_DICTIONARY to the complete verified dataset."
    dictionary = Dictionary(path)
    manifest = dictionary.official_status(Path(path).with_name("manifest.json"))
    assert manifest["source_inventory"] == {"approved": 875, "nonapproved": 1274}
    assert all(dictionary.lookup(entry["headword"]) for entry in dictionary.entries)
    assert manifest["verification"] == "reviewed"
