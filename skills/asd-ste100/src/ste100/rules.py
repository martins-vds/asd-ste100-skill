"""Independently authored coverage inventory; no official rule text is embedded."""

import hashlib
import json
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    method: str
    scope: str = "all"
    exception: str = ""

    @property
    def source(self):
        if self.id.startswith("GR"):
            return f"ASD-STE100 Issue 9, Part 1, Section 9, {self.id}"
        return f"ASD-STE100 Issue 9, Part 1, Section {self.id[0]}, Rule {self.id}"


# Every rule retains contextual review. A parser cannot establish technical meaning.
RULES = (
    Rule("1.1", "Use dictionary entries or eligible technical terms", "lexical"),
    Rule("1.2", "Check the approved grammatical role", "nlp"),
    Rule("1.3", "Check the permitted sense in context", "review"),
    Rule("1.4", "Check approved verb and adjective forms", "lexical"),
    Rule("1.5", "Classify technical nouns", "glossary"),
    Rule("1.6", "Limit nonapproved noun uses to eligible technical contexts", "review"),
    Rule("1.7", "Do not turn technical nouns into verbs", "nlp"),
    Rule("1.8", "Use established domain terminology", "review"),
    Rule("1.9", "Choose intelligible technical names", "review"),
    Rule("1.10", "Exclude slang and regional technical names", "review"),
    Rule("1.11", "Use consistent names for the same referent", "glossary"),
    Rule("1.12", "Classify technical verbs", "glossary"),
    Rule("1.13", "Do not turn technical verbs into nouns", "nlp"),
    Rule("1.14", "Check American spelling", "review", exception="An official directive may specify another convention."),
    Rule("2.1", "Keep multi-word nouns short", "nlp", exception="Apply 2.2 to official long technical nouns."),
    Rule("2.2", "Introduce official long terms and clarify them", "glossary"),
    Rule("3.1", "Use listed verb forms", "lexical"),
    Rule("3.2", "Use the permitted tenses and verb constructions", "nlp"),
    Rule("3.3", "Check adjectival participles", "nlp"),
    Rule("3.4", "Avoid complex auxiliary constructions", "nlp"),
    Rule("3.5", "Restrict verbal -ing constructions", "nlp", exception="Technical nouns/modifiers and separately approved entries can be eligible."),
    Rule("3.6", "Check active voice and its descriptive exception", "nlp", exception="Descriptive passive requires an unknown agent."),
    Rule("3.7", "Express an action through its approved verb", "nlp"),
    Rule("4.1", "Make sentence structure clear", "review"),
    Rule("4.2", "Retain necessary words and avoid contractions", "deterministic"),
    Rule("4.3", "Structure complex information as vertical lists", "structure"),
    Rule("4.4", "Connect related statements explicitly", "review"),
    Rule("4.5", "Use articles or demonstratives where needed", "nlp"),
    Rule("5.1", "Limit procedural sentences to 20 words", "count", "procedural"),
    Rule("5.2", "Separate instructions", "nlp", "procedural", "Concurrent actions may share a sentence."),
    Rule("5.3", "Use imperative instructions", "nlp", "procedural"),
    Rule("5.4", "Place prerequisite conditions before commands", "nlp", "procedural"),
    Rule("5.5", "Keep commands out of notes", "nlp", "procedural"),
    Rule("6.1", "Introduce descriptive information gradually", "review", "descriptive"),
    Rule("6.2", "Build a logical descriptive sequence", "review", "descriptive"),
    Rule("6.3", "Limit descriptive sentences to 25 words", "count", "descriptive"),
    Rule("6.4", "Group related descriptive information", "review", "descriptive"),
    Rule("6.5", "Use one topic per paragraph", "review", "descriptive"),
    Rule("6.6", "Limit descriptive paragraphs to six sentences", "count", "descriptive"),
    Rule("7.1", "Identify the risk level", "nlp", "safety"),
    Rule("7.2", "Lead safety text with a command or condition", "nlp", "safety"),
    Rule("7.3", "Explain the hazard or consequence", "nlp", "safety"),
    Rule("8.1", "Do not use semicolons", "deterministic"),
    Rule("8.2", "Use hyphens to clarify related words", "review"),
    Rule("8.3", "Check the purpose of parentheses", "review"),
    Rule("8.4", "Count vertical-list parts separately", "count"),
    Rule("8.5", "Count parenthetical content separately", "count"),
    Rule("8.6", "Count special elements as units", "count"),
    Rule("8.7", "Count hyphenated units together", "count"),
    Rule("9.1", "Reconstruct sentences when substitution is insufficient", "review"),
    Rule("9.2", "Check restricted dictionary usage", "review"),
    Rule("9.3", "Check multiword verbs against approved senses", "nlp", exception="Explicitly approved restricted phrases are eligible."),
    Rule("9.4", "Keep equivalent terminology and wording consistent", "review"),
    Rule("GR-1", "Use that to clarify subordinate clauses", "recommendation"),
    Rule("GR-2", "Resolve ambiguity in with phrases", "recommendation"),
    Rule("GR-3", "Make pronoun references clear", "recommendation"),
    Rule("GR-4", "Make the referent of this clear", "recommendation"),
    Rule("GR-5", "Check misleading cross-language similarities", "recommendation"),
    Rule("GR-6", "Prefer English to Latin abbreviations", "recommendation"),
    Rule("GR-7", "Use inclusive language in context", "recommendation"),
    Rule("GR-8", "Use unambiguous possessives", "recommendation"),
)
BY_ID = {rule.id: rule for rule in RULES}


def inventory():
    return [{**asdict(rule), "source": rule.source,
             "review": "Required for applicability, exceptions, and meaning",
             "test": "tests/test_rules.py::test_every_rule_has_review_path"}
            for rule in RULES]


def fingerprint():
    return hashlib.sha256(json.dumps(inventory(), sort_keys=True).encode()).hexdigest()
