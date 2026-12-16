from pathlib import Path
import re
import subprocess

import yaml

from ste100.rules import RULES


def test_skill_frontmatter_and_direct_links():
    text = Path("SKILL.md").read_text()
    frontmatter = yaml.safe_load(text.split("---", 2)[1])
    assert re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", frontmatter["name"])
    assert len(frontmatter["name"]) <= 64
    assert 0 < len(frontmatter["description"]) <= 1024
    assert frontmatter["metadata"]["version"] == "1.0.0"
    assert len(text.splitlines()) < 500
    for target in re.findall(r"\]\(([^)]+)\)", text):
        if "://" not in target:
            assert Path(target).is_file()


def test_reference_covers_all_ids():
    reference = Path("references/writing-rules.md").read_text()
    for rule in RULES:
        assert f"| {rule.id} |" in reference


def test_official_data_requires_distribution_authorization():
    from ste100.data import Dictionary

    files = subprocess.run(
        ["git", "ls-files", "data/issue9/dictionary.json", "data/issue9/manifest.json"],
        text=True, capture_output=True, check=True,
    )
    tracked = set(files.stdout.splitlines())
    if not tracked:
        return
    assert tracked == {"data/issue9/dictionary.json", "data/issue9/manifest.json"}, \
        "Publishing a partial official dataset is not permitted."
    manifest = Dictionary("data/issue9/dictionary.json").official_status("data/issue9/manifest.json")
    assert manifest["distribution"] == "authorized", \
        "Local-use verification is not redistribution permission."
