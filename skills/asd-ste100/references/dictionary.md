# Dictionary access and provenance

## Status and rights

The Issue 9 dictionary is distributed at `data/issue9/` with ASD's written permission, recorded in the manifest's `rights` attestation. ASD's Issue 9 notice restricts reproduction; see `data/issue9/NOTICE.md`. Any other dataset needs its own permission; do not infer it from public availability. A local-use attestation does not authorize distribution.

The bundled entries were bulk-accepted from the automated extraction on maintainer instruction. They were not compared entry by entry against the PDF. Report defects as GitHub issues. The manifest's `review` evidence states this. Issue 9 declares 875 approved and 1,274 nonapproved words without defining the counting unit. The bundled data has 878 and 1,318 headword/part-of-speech entries. The manifest's `inventory_discrepancy` records the declared totals, the observed totals, and the explanation. Validation recomputes this record and rejects it when the totals reconcile.

The code can inspect locally supplied data, but cannot independently establish ownership, permission, or that someone has honestly verified the source. Manifest fields are auditable attestations, not a cryptographic endorsement by ASD.

`ste100 dictionary validate --for-distribution --json` requires the manifest's authorized-distribution attestation in addition to full data verification. Local-only data can be consulted but fails this publication gate. The repository test and optional CI distribution job also enforce that distinction. After genuine permission is obtained, adding the authorized data does not require weakening these gates.

Keep local data under ignored `.ste100/`. Commands run in the skill directory, so the `.ste100/` paths below are relative to it. Prefer an absolute private location outside an installed skill directory; installers copy every file in that directory. Set `STE100_DICTIONARY` to the absolute path of the verified dictionary. Without `--dictionary` or `STE100_DICTIONARY`, the CLI uses the bundled `data/issue9/dictionary.json`, resolved from the skill directory. Replacing the bundled data requires a deliberate review of the permission scope, notices, and the official-data test gate. Do not copy private permission correspondence into Git.

## Preparation workflow

1. Establish permitted use of the user's Issue 9 source. Confirm the document is the correct edition; keep its SHA-256 and printed/PDF page correspondence.
2. Extract **private candidates**, never silently promote them to dictionary entries:

   ```bash
   uv sync --frozen --python 3.12 --extra model --extra import --extra dev
   mkdir -p .ste100
   uv run --no-sync python scripts/import-dictionary.py extract /path/to/issue9.pdf \
     --first-page FIRST --last-page LAST --output .ste100/extraction.json
   ```

   Replace `FIRST`/`LAST` with the actual one-based dictionary page range. Output preserves page dimensions, positioned words, detected tables, and layout text. An existing output is never overwritten. Table detection is not trusted as an authoritative parser.
3. Prepare source-linked entry drafts using the observed PDF column and body boundaries:

   ```bash
   uv run --no-sync python scripts/import-dictionary.py prepare .ste100/extraction.json \
     --columns X1 X2 X3 --body-top TOP --body-bottom BOTTOM \
     --output .ste100/candidates.json
   ```

   Replace the geometry placeholders with measured PDF point coordinates. The four-column parser records all source lines, including cross-page continuations and unassigned lines. Headword, POS, and case-derived approval suggestions are **not** verified entries. Incorrect geometry or wrapped headers need correction and a new candidate.

   For mirrored margins, supply `--even-page-columns X1 X2 X3` with separately
   measured boundaries for even **PDF page numbers**. The default boundaries
   then apply to odd pages. Do not use one geometry for both layouts.
   Preparation recognizes POS markers wrapped across up to three adjacent
   first-column lines on the same page; wider gaps, longer headings, and other
   ambiguous layouts still need source review. Retained lines are unchanged.
   Header counts and uppercase approval guesses do not establish completeness
   or replace reconciliation against the actual source inventory.

4. Preserve `candidates.json` unchanged. Copy it to a separate private review packet. Reconcile all dictionary columns, uppercase/lowercase approval, wrapped headwords, permitted forms, senses, cross-page continuations, notes, alternatives, TN/TV references, and examples against the source. Extraction output is deliberately **not** accepted by the checker. Each candidate's `entry` must contain a complete canonical entry, or a list of distinct POS/sense entries belonging to that source word. Supply `decision: "verified"` and specific `evidence`; use `"not-an-entry"` only for a documented false header with `entry: null`. Do not use case alone to approve a continued entry.

5. Verify every dictionary page, including pages without new entries. Set each page's `printed_page`, `decision: "verified"`, and specific `evidence`. Retain its extraction checksum and source lines. Set `unassigned_evidence` to explain reconciliation of unassigned/header/wrapped content, even when none exists. Correct ambiguous or missing extraction; do not simply declare success when a row count matches.

   Assembly regenerates the original candidate from the retained extraction and
   geometry. Recomputed checksums cannot authorize invented or altered source lines.

6. Reconcile the source's 875 approved and 1,274 nonapproved **words** into inventory groups. The build derives groups from reviewed candidates, references all canonical entry IDs exactly once, and preserves the review evidence. If entry detection misses a source word, the inventory cannot pass: correct the preparation rather than inventing missing data. If the totals still differ because of the source's counting, set top-level `inventory_discrepancy_evidence` in the review packet to explain the difference. Build then records it in the manifest.

7. Assemble a **local-only** verified dataset:

   ```bash
   uv run --no-sync python scripts/import-dictionary.py build .ste100/reviewed.json \
     --candidate .ste100/candidates.json --extraction .ste100/extraction.json \
     --output .ste100/verified --reviewer "Identified reviewer" \
     --rights-reference "Reference establishing applicable local use"
   ```

   Build checks untouched candidate/extraction fingerprints, every page and entry decision, source-page correspondence, complete inventory, and the same provenance validator used by the checker. The output directory must be new; existing data is not overwritten. It records local-only distribution by default. Add `--distribution authorized` only with written permission to redistribute, and cite it in `--rights-reference`.

8. Validate and select the assembled dataset:

   ```bash
   uv run --no-sync python scripts/import-dictionary.py validate .ste100/verified/dictionary.json \
     --manifest .ste100/verified/manifest.json
   export STE100_DICTIONARY="$PWD/.ste100/verified/dictionary.json"
   uv run --no-sync ste100 doctor --json
   ```

The importer does not automatically reconstruct and certify a 434-page source. Its extraction candidates preserve evidence for a reviewer. Verification and rights decisions are explicit prerequisites.

Reviewed assembly does not prove the review was honest or sufficient. It makes decisions auditable and detects missing or stale evidence; human/domain verification is still necessary.

## Full-field extraction and automated testing

**Extraction engineering and human source approval are separate steps.**
Before manually comparing entries, generate all field drafts:

```bash
uv run --no-sync python scripts/import-dictionary.py fields .ste100/candidates.json \
  --extraction .ste100/extraction.json --output .ste100/new-fields
uv run --no-sync python scripts/import-dictionary.py audit .ste100/new-fields/field-drafts.json \
  --candidate .ste100/candidates.json --extraction .ste100/extraction.json
uv run --no-sync python scripts/import-dictionary.py inspect \
  .ste100/new-fields/field-drafts.json "word"
uv run --no-sync pytest tests/test_drafts.py tests/test_ingest.py tests/test_import.py
```

`fields` creates three private files in a new directory:

| File | Purpose |
|---|---|
| `field-drafts.json` | All entry fields, complete four-column text, retained source lines, printed/PDF pages, and fingerprints |
| `review.csv` | One full-field row per entry, with blank manual decision, evidence, and correction columns |
| `audit.json` | All-entry extraction checks, field counts, independent source POS-marker count, per-page inventory, duplicate-name groups, and inventory deltas |

Each draft includes source-listed form candidates, numbered sense blocks,
restriction/help-note candidates, full alternative text plus parsed POS/TN/TV
suggestions, and both example columns. Parenthetical variants and cross-page
continuations retain their evidence. No inflections, definitions, or substitutes
are invented. Noun plural eligibility is explicitly left for the standard and
entry review, not guessed from spelling.

The raw columns preserve **all** entry text even when normalization is uncertain:
help-note boundaries and form/alternative interpretation are heuristic and
flagged. An empty restrictions list means no note was recognized, not proof
that usage is unrestricted. Nonapproved entries need alternative text, not
fabricated approved senses. The `issues` field identifies interpretation risks.

The audit checks every entry's raw columns and source fingerprints, reproduces
both preparation and field extraction, checks required extracted content and
page labels, and compares independently counted first-column POS markers with
entry counts. Inventory reporting includes POS-specific rows and distinct
headwords; it never pads or silently deduplicates entries to match declared
totals. Engineering `passed` means these mechanical checks passed, **not**
dictionary approval or successful lexical compliance.

`inspect` consults complete drafts by headword/display or explicit form and
clearly labels the result unreviewed. It returns exit 4 for no match.
`audit` returns exit 0 for passing extraction checks, 1 for detected extraction
gaps, and 3 for invalid/stale input. Strict `ste100 check` and official-data
acceptance remain gated on a separately reviewed canonical dictionary/manifest.
Do not replace those gates with a draft packet.

Keep generated packets unchanged. Record manual comparison separately; the CSV
is a review worksheet, not an automatically trusted attestation or canonical
dictionary. After source comparison, transfer corrected complete canonical
entries and attributed decisions into the build review packet described above.

The separate **whole private-source test suite** requires no manual decisions.
Set paths to your extracted artifacts and run it explicitly:

```bash
STE100_SOURCE_PDF=/private/.ste100/issue9.pdf \
STE100_EXTRACTION=/private/.ste100/extraction.json \
STE100_CANDIDATE=/private/.ste100/candidates.json \
STE100_FIELD_DRAFTS=/private/.ste100/new-fields/field-drafts.json \
  uv run --no-sync pytest -m extracted
```

This tests the actual PDF hash, complete Issue 9 page range, all fields and
explicit form/source traces, every headword/form lookup, every review CSV row,
and rejection of drafts as official dictionaries. Default synthetic CI does
not run it because private source data is not distributed. Selecting it without
the required paths fails explicitly rather than silently skipping.

The **official** suite remains distinct: it validates the approved dataset and
manifest after manual comparison. Failure of that approval gate is not a
failure of already passing extraction engineering tests.

## Canonical dictionary schema

Top-level fields: `schema_version: 1`, `edition: 9`, and nonempty `entries`.

Each entry contains:

| Field | Meaning |
|---|---|
| `id` | Unique stable string, preserving distinct POS/sense records |
| `headword` | Exact entry term, including multiword phrases |
| `approved` | Boolean, not inferred at lookup time |
| `pos` | `n`, `v`, `adj`, `adv`, `pron`, `art`, `prep`, `conj`, or `prefix` (nonapproved guidance only) |
| `forms` | Explicit permitted/recognized surface forms, including the headword |
| `senses` | Approved meanings; required for approved entries |
| `notes` | Restrictions, usage conditions, transitivity, and help information |
| `alternatives` | Source alternatives for nonapproved entries; not automatic substitutions |
| `alternative_refs` | Optional canonical entry IDs for alternatives actually represented in this dataset |
| `plural_allowed` | Explicit noun-plural policy; plural morphology alone does not approve other forms |
| `source` | `printed_page` string and one-based `pdf_page` integer |

Preserve separate senses and POS records rather than collapsing them into a single inferred meaning. TN/TV alternatives should retain their designation in alternatives/notes, not become fabricated base-dictionary entries. The checker can use NLP to suggest noun plurals permitted by the dataset; other unlisted forms require review.

These are schema descriptions, not permission to reproduce official text. Test fixtures use synthetic meanings and are explicitly not an official dictionary.

## Manifest schema

The manifest is a separate JSON object:

| Field | Required value or content |
|---|---|
| `schema_version`, `edition`, `issue_date` | `1`, `9`, `"2025-01-15"` |
| `kind` | `"official"`; candidates and synthetic datasets cannot satisfy strict prerequisites |
| `dictionary_sha256` | Canonical dictionary digest, using `ste100.data.digest` |
| `source_sha256` | SHA-256 of the source PDF's original bytes |
| `verification` | `"reviewed"` only after actual source comparison |
| `reviewer`, `verification_reference` | Attributed reviewer and reference to retained verification evidence |
| `distribution` | `"local-only"` or `"authorized"` |
| `rights_reference` | Reference establishing applicable local use or publication permission |
| `source_inventory` | `{"approved": 875, "nonapproved": 1274}` |
| `inventory_reconciliation` | Explanation of source word counts versus canonical entries and forms |
| `inventory_groups` | Objects with boolean `approved`, `entry_ids`, and `explanation` when grouping multiple entries |
| `dictionary_page_range` | Inclusive first/last PDF page numbers for the complete dictionary range |
| `verified_pages` | Every page in that range, with no gaps |

Example inventory-group shape, with synthetic IDs only:

```json
{"approved": true, "entry_ids": ["synthetic-role-1", "synthetic-role-2"],
 "explanation": "Two reviewed role records belong to one source headword."}
```

The canonical digest uses JSON sorted by keys and Unicode text, independent of file whitespace. `dictionary lookup` includes it in output even when inspecting a candidate dataset. Lookup is an inspection operation, not approval of a dataset; `dictionary validate`, `info`, `doctor`, and `check` enforce the manifest.

## Agent queries

```bash
uv run --no-sync ste100 dictionary lookup "word" "phrase" --dictionary /path/dictionary.json --json
uv run --no-sync ste100 dictionary search "concept" --limit 10 --dictionary /path/dictionary.json --json
```

Lookups match explicit surface forms case-insensitively and return **all** matching entries, with senses and provenance. Search is bounded and returns candidate entries, not a compliance determination. No match returns exit 4. Always check actual grammatical role, context, and restrictions before using an alternative.

Check reports deduplicate cited entries in `dictionary_evidence`; a finding's `{"dictionary_entry": "ID"}` reference points into that map. This avoids repeating a function word's full entry at every occurrence while preserving the exact consulted evidence.
