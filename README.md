# ASD-STE100 Issue 9 skill

A strict technical-English authoring skill with a local dictionary interface, Markdown-aware analysis, English NLP, and recorded contextual review. Covers all **53 writing rules and eight general recommendations** through automatic checks or explicit review paths.

**The Issue 9 dictionary is bundled** in [`skills/asd-ste100/data/issue9/`](skills/asd-ste100/data/issue9/) with ASD's written redistribution permission. ASD material keeps its own [notice](skills/asd-ste100/data/issue9/NOTICE.md) and is not covered by the MIT license. The bundled entries were bulk-accepted from the automated extraction on maintainer instruction. They were not compared entry by entry against the PDF. Report defects as GitHub issues. This tool is not an ASD certification system.

## Install

Install the skill with the [`skills` CLI](https://github.com/vercel-labs/skills) (Node.js 22.20 or later):

```bash
npx skills add martins-vds/asd-ste100-skill --skill asd-ste100
```

Add `-g` to install for all projects, or `-a <agent>` to select a coding agent. The skill lives in [`skills/asd-ste100/`](skills/asd-ste100/). It contains Python tools and must retain `src/`, `scripts/`, `pyproject.toml`, `uv.lock`, and its references.

Use Python 3.12 or 3.13 and [uv](https://docs.astral.sh/uv/). Python 3.14 is not a supported environment for this pinned NLP stack. Run setup in the installed skill directory (or `skills/asd-ste100/` in a clone):

```bash
uv sync --frozen --python 3.12 --extra model
uv run --no-sync ste100 doctor --json
```

Initial setup downloads packages and `en_core_web_sm` 3.8.0. Checking and dictionary lookup do not use the network. The lockfile pins transitive packages; `--no-sync` avoids modifying the installed environment during a check. The CLI also works independently of an agent.

## Agent plugins and CI gate

The repository is also an agent plugin for Claude Code and the Copilot harness
in VS Code. In Claude Code, add the marketplace
`martins-vds/asd-ste100-skill` and install `asd-ste100@asd-ste100-skill`.
In VS Code, enable agent plugins and install the repository from source via
**Chat: Install Plugin from Source**. Restart the session and verify that the
`asd-ste100` skill and its hook are loaded. VS Code agent plugins and hooks
are subject to client support, workspace trust, and enterprise policy.

In either host's chat, run `/asd-ste100:asd-ste100-install` to install and
verify `ste100` in the installed plugin's environment, on the host where the
agent runs. It is not added to the global PATH. Alternatively, run the setup
commands above in the **installed plugin's** `skills/asd-ste100/` directory.
Plugin updates may require repeating setup. The hook requires Python 3, Git,
and `uv` on PATH. It does not install dependencies or download the model
during a check.

Hooks are opt-in per workspace. In either Claude Code or VS Code chat, invoke
`/asd-ste100:asd-ste100-configure` and provide the paths and text type, for
example: `check docs/**/*.md as descriptive text`. Use the same command to
change or remove entries later. The skill edits the shared `.ste100.json` at
the Git repository root, which you can also edit directly:

```json
{
  "files": [
    {
      "glob": "docs/**/*.md",
      "text_type": "descriptive"
    }
  ]
}
```

When you invoke the main `asd-ste100` skill without text or file paths, it
asks whether to check the configured files or other input. Selecting the
configuration runs the same checks as CI; it does not rewrite files.

Each entry requires exactly one of `path` or `glob`, and a `text_type`
(`procedural`, `descriptive`, or `mixed`). Globs use Python `pathlib` syntax:
`*` matches within a directory, and `**` matches zero or more directories.
Globs include hidden files, do not recursively follow directory symlinks, and
must match at least one file. Overlapping entries are errors. Matches resolving
outside the workspace are rejected.

Optional `review`, `original`, `config`, and `glossary` paths map to the
corresponding `ste100 check` options and must also be inside the workspace. In
glob entries, `{path}` expands to each matched workspace-relative path,
including its extension: `"review": "reviews/{path}.json"` maps
`docs/guides/a.md` to
`reviews/docs/guides/a.md.json`. Options without `{path}` use the same path
for every match. Exact-path entries retain literal option paths.
Mixed text requires a section configuration. A review is bound to the exact
document and inputs; changes require a new review. Missing files, invalid
configuration, violations, prerequisites, and incomplete reviews all fail the
gate. See the [review protocol](skills/asd-ste100/references/review.md) for
generating and completing review evidence.

On an agent stop, the hook checks every configured file, even if it was not
edited in that turn. It asks the agent to continue once when checks fail, then
allows the next stop to avoid a loop, so the agent can report blockers requiring
human input. It does not inspect arbitrary chat replies, intercept every file
write, or guarantee that an agent uses the skill. Disabled hooks, host policy,
errors, and timeouts can also prevent enforcement. Claude's hook uses
`python3`; on Windows, provide that command on PATH. No configuration means
the plugin hook does nothing.

For an independent CI gate, commit the configuration and add this step after
`actions/checkout` in a GitHub Actions job:

```yaml
- uses: martins-vds/asd-ste100-skill@master
```

Pin the action to a reviewed commit SHA for reproducibility. The action installs
the locked checker and fails if configuration is absent or any check is
non-passing. It checks the configured files, not generated chat responses.
CI still cannot establish factual accuracy or replace contextual review.

## Dictionary and domain terminology

Issue 9 declares **875 approved words** and **1,274 nonapproved words** with suggested alternatives. Entries restrict senses, grammatical roles, and permitted forms; an ordinary word list is insufficient. Some entries have multiple approved senses or roles. Technical nouns and verbs require their own eligibility review.

The bundled data has 878 approved and 1,318 nonapproved headword/part-of-speech entries. The standard does not define how it counts words, so the manifest records this difference from the declared totals instead of merging or padding entries. See [dictionary preparation and schema](skills/asd-ste100/references/dictionary.md) for extraction, verification, lookup, and the distribution gate. Do not commit the PDF or intermediate extraction files. MIT licensing of this code does not license ASD material.

The importer supports `extract`, geometry-based `prepare` (including wrapped
headers and explicit mirrored-page boundaries), and `build` from an attributed
page/entry review packet. Build rejects stale source evidence and incomplete
inventories, produces local-only data unless `--distribution authorized` is given, and runs the checker's provenance validator.
It does not automatically mark PDF text verified.

`fields` extracts all entry columns into queryable forms, senses, restrictions,
notes, alternatives and example drafts plus a full-field review CSV. `audit`
tests every draft against retained source evidence; `inspect` consults drafts
without claiming approval. See [full-field extraction and testing](skills/asd-ste100/references/dictionary.md#full-field-extraction-and-automated-testing).
Automated extraction completion is separate from your manual source comparison
and subsequent official-data acceptance.

```bash
uv run --no-sync ste100 dictionary lookup panel "a phrase" --json
uv run --no-sync ste100 dictionary search pressure --limit 10 --json
uv run --no-sync ste100 dictionary validate --json
uv run --no-sync ste100 glossary validate /path/to/glossary.json --json
```

Dictionary commands accept `--dictionary` and `--manifest`. Without them, the bundled dictionary is used from any working directory. Alternatively set `STE100_DICTIONARY` to an absolute path; the default manifest is its sibling `manifest.json`. Technical glossaries are [governed domain terms](skills/asd-ste100/references/terminology.md), not arbitrary ignore lists.

## Check and review

```bash
uv run --no-sync ste100 check /path/to/procedure.md --text-type procedural --json
printf 'A short description.\n' | uv run --no-sync ste100 check --text-type descriptive --json
uv run --no-sync ste100 rules --json
```

Provide `--text-type procedural`, `descriptive`, or `mixed`. Mixed documents need explicit section ranges. Markdown tables, lists, headings, blockquotes, and wrapped sentences retain source offsets. Code exclusions are reported and require scope review; unsupported relevant syntax cannot yield a passing result.

Automatic checks cannot establish restricted word senses, unknown actors, hazard levels, domain approval, or preservation of meaning. Generate a review template, inspect all tasks, then submit attributed evidence:

```bash
uv run --no-sync ste100 check /path/to/candidate.md --text-type procedural \
  --original /path/to/original.md --review-template /path/to/new-review.json --json
# Complete the template after reviewing the evidence. Never bulk-approve it.
uv run --no-sync ste100 check /path/to/candidate.md --text-type procedural \
  --original /path/to/original.md --review /path/to/new-review.json --json
```

A template is created exclusively, never overwritten. Reviews bind the exact text, original, configuration, dictionary/manifest, glossary, model metadata, engine version, and rule inventory. Edits invalidate previous evidence. Reviews do not remove confirmed automatic violations or setup failures. See [review protocol and JSON configuration](skills/asd-ste100/references/review.md).

| Exit | Meaning |
|---|---|
| 0 | All configured automatic checks and recorded contextual decisions are complete; **not independent certification** |
| 1 | Confirmed violations remain |
| 2 | Review/coverage is incomplete, or CLI usage is invalid |
| 3 | Missing or invalid prerequisite/input |
| 4 | Dictionary lookup/search found no entry |

Prerequisite failures take precedence over violation and review states; partial findings are still reported.

## Rules and migration

[Rule coverage](skills/asd-ste100/references/writing-rules.md) documents every numbered rule, all eight recommendations, and review boundaries. [Examples](skills/asd-ste100/examples/before-after.md) use original text, not reproduced standard examples.

Version 1 replaces the earlier STE-inspired behavior:

- No STE-flavored mode, dictionary-free compliance, or protected modal-perfect exception. Preserve uncertainty through a conforming reconstruction or report a conflict.
- Proper procedural/descriptive limits, STE-specific counting units, and contextual exceptions.
- No blanket synonym or marketing-word ban. Check the actual dictionary sense and technical meaning.
- `scripts/ste-lint.py` forwards to strict `check` and requires `--text-type`. `--baseline`, `--disable`, and `--selftest` are removed. JSON output and exit meanings have changed; migrate consumers to schema version 1.

Unknown words, statistical grammar analyses, and technical-term eligibility are surfaced rather than silently approved. The checker does **not** prove factual correctness or guarantee preservation of meaning.

## Development and validation

Run development commands in `skills/asd-ste100/`:

```bash
cd skills/asd-ste100
uv sync --frozen --python 3.12 --extra model --extra import --extra dev
uv run --no-sync pytest
uv run --no-sync pytest tests/test_evaluation.py -s
```

Default tests use independently authored **synthetic data**, never a miniature official dictionary or proof of lexical conformity. Tests cover each rule's review path, specific detectors, exceptions, counts, source positions, CLI failure states, and stale reviews. The small NLP evaluation measures detection tasks only, not overall compliance.

A separate [live skill behavior evaluation](skills/asd-ste100/evaluations/README.md) ran an agent
following [`SKILL.md`](skills/asd-ste100/SKILL.md) on ten original cases: 10/10 bounded assertions passed,
with 17 actual checker invocations correctly blocked by the dictionary, which was absent at that time.
This measures structural/fidelity and blocker behavior, not lexical conformity.
The corpus and recording scorer are reusable; actual session evidence stays
outside tracked files.

Full-PDF extraction has its own `pytest -m extracted` suite, separate from
synthetic tests and the manually approved official-data gate. It tests every
field draft, source trace, headword/form lookup, and CSV review row against
private artifacts, without requiring or fabricating manual validation. See the
dictionary reference for the four required artifact paths.

### Complexity and mutation testing

The repository includes `.agents/skills/python-crap` and `python-mutmut` for
quality analysis. They are marked internal, so `npx skills add` does not offer them. Install the optional tooling with the existing locked workflow:

```bash
uv sync --frozen --python 3.12 --extra model --extra import --extra dev --extra quality
uv run --no-sync pytest --cov=ste100 --cov=scripts --cov-branch \
  --crap --crap-threshold=10 --crap-top-n=200
uv run --no-sync mutmut run --max-children 2
uv run --no-sync mutmut results
uv run --no-sync mutmut show 'fully.qualified.mutant_name'
```

CRAP is reported per function across the production package and scripts;
the target is **strictly below 10**, not an average. The plugin reports risks
but does not itself turn a high score into a test failure. Mutation scope
includes `src/ste100/` and `scripts/`, with no covered-line or string exclusions.
Default synthetic tests are used; private-source comparison and official data
approval remain distinct gates. Dynamic script imports use their actual
module names so mutmut can associate their tests.

Mutation state stays in ignored `skills/asd-ste100/mutants/`; retain it for incremental reruns.
Mutmut removes passing tests' temporary files and retains failed-test evidence
with pytest's cleanup locks intact. If `/tmp` is memory-backed or constrained,
set `TMPDIR` to a dedicated disk-backed directory before running mutation tests.
Storage failures can produce false kills; revalidate affected results after
resolving them.
Dependency changes trigger reruns of affected verdicts. A mutation score claim
must specify its denominator; untested, suspicious and timed-out mutants are
not killed mutants. Incomplete runs cannot establish the **above 90%** target.
The additional target is **fewer than 100 raw surviving mutants** across the
same full scope. Equivalent mutants remain counted; do not exclude them to meet
the target. Report terminal counts and recheck the unmutated suite after the run.

Full dictionary acceptance is a separate, mandatory gate for the bundled data:

```bash
STE100_DICTIONARY=data/issue9/dictionary.json uv run --no-sync pytest -m official
uv run --no-sync ste100 dictionary validate --for-distribution --json
```

The official test **fails** when data is missing or unverified; it is not silently skipped. The distribution check rejects local-only data and requires the manifest's authorized-distribution attestation. CI runs both on every push and pull request.

## Sources and license

Authoritative source: ASD-STE100 Issue 9, January 2025, available through [ASD](https://www.asd-ste100.org/STE_downloads.html). This repository's rule descriptions are independently authored.

Skill structure follows the [Agent Skills specification](https://agentskills.io/specification) and [authoring guidance](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices). Grammar analysis uses [spaCy](https://spacy.io/usage/linguistic-features); its predictions are not authoritative judgments.

Project code and original prose: MIT, see [LICENSE](LICENSE). Any separately authorized ASD material retains its own terms and notices.
