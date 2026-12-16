# Technical terminology

A glossary is a record of technical eligibility and authority, not a mechanism to silence unknown-word findings. Dictionary approval and technical-term eligibility are different routes under Issue 9.

## Entry requirements

```json
{
  "schema_version": 1,
  "terms": [
    {
      "term": "job queue",
      "kind": "TN",
      "category": 19,
      "meaning": "The application's ordered collection of jobs awaiting execution.",
      "domain": "Example application",
      "approval_source": "Replace with a real terminology authority reference",
      "referent": "example-job-queue",
      "forms": ["job queue", "job queues"],
      "short_forms": []
    }
  ]
}
```

This is a proposed example, **not an approved term declaration**. Supply real authority and domain context before using it. `forms` includes the preferred term. List approved short forms separately; an official long name must still be introduced correctly. Technical verbs need explicit permitted inflections and must follow Section 3.

The validator rejects missing meaning, domain, approval source, category, referent, forms, and ambiguous duplicate forms. A valid JSON schema cannot prove an authority reference genuine or a category assignment appropriate. Review these explicitly. Do not use blanket regular expressions or automatically import every unknown word into the glossary.

An immutable quotation, document title, or label may use optional `"verbatim": true` only with TN category 10 or 15 and actual authority. The checker preserves that exact span, counts it as a reference unit, and reports a mandatory verbatim-scope review instead of rewriting its internal text. This is not a general vocabulary exemption: confirm that the text is an immutable reference, not newly authored prose disguised as a quotation. Ordinary quotation marks alone never silence grammatical or lexical checks.

## Technical noun categories

These independently abbreviated labels are navigation aids, not copies of category definitions. Consult Rule 1.5 in the user's source for the full applicability boundaries.

| ID | Subject |
|---|---|
| 1 | Official part nomenclature |
| 2 | Vehicles, machines, and locations |
| 3 | Tools and support equipment |
| 4 | Materials and substances |
| 5 | Facilities and logistics |
| 6 | Systems and components |
| 7 | Mathematics, science, and engineering |
| 8 | Navigation and geography |
| 9 | Quantities, measurements, and time |
| 10 | Quoted material |
| 11 | People, roles, organizations, and entities |
| 12 | Anatomy |
| 13 | Personal items, food, and drink |
| 14 | Medicine |
| 15 | Documents and standards |
| 16 | Environmental and operational conditions |
| 17 | Colors |
| 18 | Damage descriptions |
| 19 | Computing and communications |
| 20 | Civil and military operations |
| 21 | Law |
| 22 | Living organisms |

## Technical verb categories

| ID | Subject |
|---|---|
| 1 | Manufacturing processes |
| 2 | Computer processes |
| 3 | Processes in applicable subject fields |
| 4 | Law |

Category 3 is not permission for any verb in any domain; consult its source subcategories. A noun cannot be converted into a verb, or a verb into a noun, merely because the surface spelling appears elsewhere.

## Review

Check the term's actual meaning, applicable category, established authority, grammatical role, spelling, and referent. Use the same name for the same item. Distinct actions such as checking a condition and confirming receipt must not be conflated by a synonym detector.

For official long names, preserve the full first occurrence and verify how the document establishes any short form or abbreviation. Hyphenation should show actual relationships, not disguise a long string.

Run `ste100 glossary validate FILE --json` before checks. Pass the same glossary to every iteration; a change invalidates prior review evidence.
