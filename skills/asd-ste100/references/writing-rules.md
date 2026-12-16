# Issue 9 writing-rule coverage

These are independently authored descriptions, not the standard's wording. Consult the user's permitted Issue 9 copy for authoritative explanations and examples. Source references identify Part 1, section and rule; dictionary entries additionally retain printed and PDF page references.

There are **53 numbered rules and eight general recommendations**. `ste100 rules --json` exposes the machine-readable inventory, applicability, implementation method, source, exceptions, and review test. Every applicable rule has an explicit review path; even deterministic detections do not establish technical meaning.

## Words and terminology

| Rule | Authoring and review requirement |
|---|---|
| 1.1 | Establish dictionary approval or an eligible technical noun/verb use. A plain or familiar word is not automatically approved. |
| 1.2 | Match the grammatical role to the entry. Some headwords have more than one permitted role; check the actual entry. |
| 1.3 | Match the intended sense, not merely the spelling. Some entries have several explicitly approved senses. |
| 1.4 | Check listed verb and adjective forms. Generic inflection or adding an adverb suffix does not establish approval. |
| 1.5 | Establish an applicable technical-noun category and the actual technical meaning. |
| 1.6 | Review nonapproved words used as, or within, technical nouns. An ordinary use does not acquire technical status through a glossary declaration. |
| 1.7 | Keep technical noun uses out of verb roles. |
| 1.8 | Confirm terminology has company, industry, or subject-field authority. A generated definition is not that authority. |
| 1.9 | Prefer an intelligible short technical term when selection is necessary. Preserve established official names. |
| 1.10 | Reject slang, regional expressions, and jargon masquerading as technical nomenclature. |
| 1.11 | Keep one consistent technical name for a given referent. Different referents may require different names. |
| 1.12 | Establish an eligible technical-verb category. The dictionary is not an exhaustive catalog of domain processes. |
| 1.13 | Do not treat technical verbs as automatically eligible nouns. Establish any separate technical-noun eligibility. |
| 1.14 | Review American spelling unless a cited official directive requires another convention. |

Use [the terminology reference](terminology.md) for glossary fields and category IDs. The checker validates metadata and detects candidate role conflicts; it cannot establish a company's terminology approval.

## Multi-word nouns and verbs

| Rule | Authoring and review requirement |
|---|---|
| 2.1 | Keep ordinary multi-word nouns within three words, including adjective modifiers. NLP suggestions require interpretation. |
| 2.2 | Preserve an official technical name longer than three words on introduction. Clarify with an established shorter form, abbreviation, or meaningful hyphenation where appropriate. Do not corrupt a part name to meet a length heuristic. |
| 3.1 | Use the verb forms explicitly permitted by the dictionary. |
| 3.2 | Restrict constructions to the permitted infinitive, imperative, simple present/past/future, and adjectival past-participle uses. Review all auxiliaries. |
| 3.3 | Verify that a participle is adjectival and its form is permitted. A word ending in "-ed" is not necessarily a passive verb. |
| 3.4 | Avoid complex auxiliary constructions, including perfect and modal-perfect forms. Preserve meaning when reconstructing them. |
| 3.5 | Restrict verbal "-ing" uses. Technical nouns/modifiers and separately approved dictionary entries need their own eligibility analysis. |
| 3.6 | Use active voice in procedures. A descriptive passive needs an **unknown** agent; an irrelevant but known agent is not the exception. Never invent an actor. |
| 3.7 | Put the action in an appropriate approved verb, not a nominalized phrase with an empty supporting verb. |

An ordinary verb/preposition sequence is not automatically a prohibited phrase. Conversely, a model may miss an idiom. Consult exact dictionary senses and Rule 9.3.

## Sentences, procedures, and descriptions

| Rule | Authoring and review requirement |
|---|---|
| 4.1 | Make structure short and unambiguous. Splitting a sentence must not destroy its logical relationship. |
| 4.2 | Retain needed words and expand contractions. Imperative instructions normally omit an explicit "you"; do not add one indiscriminately. Distinguish a possessive from contracted "'s". |
| 4.3 | Use vertical lists to clarify complex information. Review the introductory colon, markers, initial capitals, necessary articles, sentence punctuation, and final period. Do not put commas or semicolons at item ends. |
| 4.4 | Use suitable connecting wording for related sentences. Short disconnected sentences can still be unclear. |
| 4.5 | Supply an article or demonstrative where applicable. Do not blanket-insert "the" before all nouns. |
| 5.1 | Procedural sentences have a 20-word maximum under STE counting rules. |
| 5.2 | Normally separate instructions. Multiple actions that occur simultaneously are an exception; do not split away the simultaneity. |
| 5.3 | Use imperative commands for instructions. Distinguish descriptive information inside a procedure from an instruction. |
| 5.4 | Put prerequisite information before its command and separate the conditional statement appropriately. |
| 5.5 | Keep notes informational. Move necessary commands into the procedure rather than hiding them in a note. |
| 6.1 | Give descriptive information in a gradual, understandable order. |
| 6.2 | Build logical structure with consistent key wording. |
| 6.3 | Descriptive sentences have a 25-word maximum under STE counting rules. |
| 6.4 | Organize related information into paragraphs. |
| 6.5 | Keep each descriptive paragraph about one topic. |
| 6.6 | Keep descriptive paragraphs to six sentences or fewer. Separately counted parenthetical text does not add to this paragraph total. |

Do not classify every tool description as a procedure or every README as descriptive. Classify the actual content. Lists, tables, wrapped lines, and quotations do not justify skipping instructions.

## Safety and counting

| Rule | Authoring and review requirement |
|---|---|
| 7.1 | Identify the risk level with the applicable signal word or symbol. In the aerospace convention, injury/death and equipment damage require different classifications. Check the actual domain directive and risk analysis; do not invent one. |
| 7.2 | Give a clear preventive command or prerequisite condition first. |
| 7.3 | Explain the hazard or possible consequence where possible, using verified technical information. |
| 8.1 | Do not use semicolons in prose. |
| 8.2 | Use hyphens when they clarify directly related words. Do not invent arbitrary chains to reduce counts. |
| 8.3 | Review parentheses for an eligible purpose: references, identifiers, step references, abbreviations, noun number alternatives, explanations, or alternatives. |
| 8.4 | Treat a vertical-list introductory colon as a sentence boundary for counting. Check the introduction and each item against the applicable limit separately. |
| 8.5 | Count a parenthetical unit once in its enclosing sentence. Separately check prose sentences inside it; do not let parentheses hide an oversized sentence. |
| 8.6 | Count numbers, number/unit combinations, abbreviations, identifiers, quoted text, referenced titles/labels, and proper names as the specified units. Document numbering is layout, not prose. Multiword names, unusual units, formulas, and unquoted labels may need reviewed source annotations. |
| 8.7 | Count a meaningful hyphenated word as one unit. Eligibility and clarity remain separate checks. |

Count abbreviations and number/unit expressions as units even when their printed spelling contains spaces. The implementation recognizes common forms; its list is not an exhaustive unit catalog. Use evidence-backed annotations for other valid units. The generic Rule 8.6 review always remains required.

## Writing practices and recommendations

| Rule | Authoring and review requirement |
|---|---|
| 9.1 | Reconstruct the sentence when a direct lexical substitution is insufficient. Recheck effects on the rest of the text. |
| 9.2 | Check restricted senses in their real technical context, including function words. |
| 9.3 | Do not create an unapproved idiomatic verb phrase from individually approved words. Explicitly approved phrases still have restricted meanings. |
| 9.4 | Keep wording consistent for equivalent operations and referents. Do not conflate distinct actions merely because words are near-synonyms. |
| GR-1 | Consider "that" when it makes a subordinate clause easier to identify. |
| GR-2 | Resolve ambiguous "with" attachments and keep the primary action clear. |
| GR-3 | Use eligible pronouns with unmistakable antecedents. |
| GR-4 | Make the referent of "this" explicit when several interpretations are possible. |
| GR-5 | Check false friends against the intended English meaning, not another language's similar spelling. |
| GR-6 | Prefer understandable English to Latin abbreviations. |
| GR-7 | Review inclusive and gender-neutral wording with the actual domain context. Some specialized contexts require otherwise restricted terms. |
| GR-8 | Possessives are permitted; check clarity and the applicable publication style rather than banning them. |

GR items are recommendations, not eight additional numbered rules. The review records their consideration and can document nonadoption. A binding dictionary restriction remains a restriction even when discussed under a recommendation.

## Enforcement limits

The checker automatically detects some syntax and threshold violations. POS, participles, imperatives, noun modifiers, and idioms use statistical predictions and require review. Sense, risk, factual preservation, paragraph topics, terminology authority, and many exceptions require contextual judgment.

Targeted review candidates include safety signal passages, pronoun references, "this", "with", missing subordinate "that", possessives, gendered terms, full-sentence list punctuation, short technical names before their introduction, and several glossary names for one referent. These add passage-specific evidence; they do not replace the document-level rule decisions.

The report includes a decision for every rule. No heuristic can prove all technical English correct. A reviewer must inspect relevant source passages and evidence, not merely acknowledge that a rule exists.
