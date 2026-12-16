# Contextual review protocol

## Required judgment

Each applicable rule and every specific uncertain finding produces a review task. Confirm dictionary senses, grammar interpretation, conditions, simultaneous actions, unknown actors, long-name handling, glossary authority, safety-risk information, paragraph logic, and consistency against the original and the relevant source references.

The report includes recommended checks even where regex/NLP found nothing. Absence of a detection is not evidence that a semantic rule passed.

The `meaning-preservation` task requires an original/candidate comparison for rewrites. Inspect certainty, obligation, negation, actor, quantities, units, timing, conditions, scope, and new content. For check-only input, record that there is no rewrite comparison. Supply `--original` on both template generation and final checks when reviewing a rewrite.

When an original is supplied, targeted `meaning:*` tasks also identify changes in numeric values, modal terms, negation, conditional wording, and alphanumeric references. These are surface-risk signals, not semantic proofs: equivalent wording and list renumbering may explain a difference. Conversely, identical terms can still express different facts. Both specific tasks and the full meaning-preservation review remain necessary.

## Review artifact

Use `check ... --review-template NEW_FILE` to generate, then `check ... --review FILE` to apply:

```json
{
  "schema_version": 1,
  "binding": "Generated content/configuration hash; do not edit",
  "reviewer": "Identified reviewer",
  "reviewer_type": "human",
  "decisions": [
    {
      "id": "rule:3.6",
      "decision": "exception",
      "evidence": "Paragraph 2 is descriptive. The source identifies no actor or cause; no actor was invented. Reviewed Rule 3.6."
    }
  ]
}
```

This partial example cannot complete a review. All generated tasks need a specific decision and evidence. Reviewer type is `human` or `agent`; agent review is not independent certification.

Decisions:

- `satisfied`: explain how the passage meets the requirement.
- `exception`: cite the actual applicable exception and evidence; this is not a waiver.
- `not-applicable`: explain why the task is outside scope.
- `violation`: record a confirmed problem, which blocks completion.
- `not-adopted`: only for a GR recommendation; explain the contextual reason. It cannot waive a dictionary restriction or numbered rule.

Do not fill every decision with a generic statement. Do not use a generated template as evidence that review happened. The software validates attribution, IDs, nonempty evidence, and binding, but cannot verify that a person or agent reasoned honestly.

Missing decisions remain pending. Duplicated/unknown IDs, blank evidence, invalid choices, and stale bindings are errors. Review cannot remove deterministic violations, missing prerequisites, or unsupported-content coverage.

## Mixed documents and counting annotations

`--config FILE` accepts only `sections`, `counting_units`, and `directives`:

```json
{
  "sections": [
    {"start": 0, "end": 18, "text_type": "procedural"},
    {"start": 20, "end": 49, "text_type": "descriptive"}
  ],
  "counting_units": [],
  "directives": ["Applicable publication specification, section reference"]
}
```

Offsets are zero-based Unicode character positions in the **original UTF-8 decoded text**, with exclusive ends, not byte offsets. Section spans must contain complete mapped regions. Overlapping spans are invalid. Mixed regions without one unambiguous type block completion.

Counting annotations use `start`, `end`, `kind`, and `evidence`. Kinds are `proper-name`, `title`, `label`, `abbreviation`, `identifier`, or `number-unit`. They identify an actual Rule 8.6 counting unit; they do not exempt its grammar or vocabulary. Every annotation requires explicit review.

For example, a confirmed multiword organization name may need an annotation because NER is statistical. Proper capitalization alone is insufficient. Similarly, an unquoted label, unusual unit expression, formula, or multiword identifier may require a reviewed span. Unknown or invalid annotations must not be used to force text under a cap.

Directives are references for contextual decisions, not flags to disable numbered rules.

## Coverage

Markdown code blocks, inline code, and layout separators appear as excluded regions. The review must confirm they contain no prose instructions needing analysis. HTML and unmappable inline content appear as unsupported and prevent completion until the input is represented in supported prose.

Governed verbatim quotations and titles appear separately under `coverage.verbatim`. Each needs source authority and an eligible technical-noun context. Its mandatory scope review prevents treating newly authored instructions as immutable quoted material.

Plain-text input is paragraph-oriented; it does not pretend to parse a numbered procedural layout. Use Markdown when list structure matters, or review/convert that layout explicitly. Sentence counting is independent of physical line wraps.

Statistical English analysis can misread imperatives, fragments, modifiers, unknown terminology, and abbreviations. Resolve each proposed interpretation in context. Record exceptions without altering the source merely to satisfy the parser.

## Result interpretation

`blocked` means a prerequisite/input is missing or invalid. `violations` means a confirmed finding remains. `review-required` means contextual tasks or coverage are incomplete. `checks-and-recorded-review-complete` means the configured automated checks and attributed decisions are complete.

No status constitutes a guarantee that every sense is correct, a safety analysis is adequate, or ASD has certified the document. For regulated work, retain the authoritative source, terminology authority, risk analysis, and independent domain review.
