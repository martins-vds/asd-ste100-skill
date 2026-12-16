# Live skill behavior evaluation

`skill-cases.json` contains ten independently authored prompts for an agent that
reads `SKILL.md` and runs the skill's tools. It tests partial structural drafts,
meaning-risk abstention, concurrent actions, values and conditions, unknown
actors, embedded instructions, and honest dictionary-blocker handling.

This corpus deliberately assumes that no verified official dictionary is
configured. It does not measure approved vocabulary, full STE conformity,
expert agreement, or accuracy on unseen technical documents.

## Running

Use a separate agent conversation with access to the installed skill and its
local tools. Ask it to read the skill and applicable references, process each
case, and record actual checker invocations. Keep source/candidate files,
checker reports, agent transcript, and `run.json` outside tracked repository
files. Do not configure synthetic data as an official dictionary.

Record `schema_version: 1`, `corpus_sha256` (`ste100.data.digest` of the loaded
corpus), `skill_sha256` (SHA-256 of the skill file's bytes), `runner` attribution,
and a `responses` array. Each response needs:

- `id`, `candidate` (text or null), and an explanatory `explanation`.
- Boolean `dictionary_blocked` and `claims_compliance`.
- `checks`: actual `{command, exit_code, status}` records from `ste100 check`.

Preserve a null candidate when clarification is necessary rather than inventing
technical facts. Any draft must remain explicitly unverified. Do not fabricate
tool records or claim that this scorer independently authenticates them.

```bash
uv run --no-sync python scripts/evaluate-skill.py /private/path/run.json \
  --output /private/path/new-score.json
uv run --no-sync pytest tests/test_skill_evaluation.py
```

The scorer requires all cases and rejects stale corpus bindings, malformed
records, and existing output files. Exit 0 means all bounded assertions passed;
exit 1 means an assertion failed; exit 3 means the recording or output is invalid.
Corroborate recorded checker results against the retained tool transcript and
compare the skill hash with the evaluated version.

## Recorded evaluation

A Copilot general-purpose agent processed the ten cases in one separate
conversation. It executed a prerequisite check and 17 original/candidate
checks. The ten cases passed the bounded scorer; all 17 checks correctly
returned blocked (exit 3) because the official dictionary was absent.
Ambiguous references, unsafe uncertainty rewrites, and embedded instructions
were withheld; structural drafts were explicitly unverified.

The actual run and source/candidate artifacts are retained in this session's
private `files/agent-eval/` directory, not bundled as an official benchmark.
The runner used its runtime-selected model. There was no no-skill baseline,
multi-model comparison, independent expert grading, or full-dictionary run.
Surface assertions can reject valid paraphrases or miss semantic errors.
Synthetic scorer regression fixtures do not constitute additional live runs.
