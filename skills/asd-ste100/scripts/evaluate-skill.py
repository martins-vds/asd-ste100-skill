#!/usr/bin/env python3
"""Score recorded agent outputs on a bounded, dictionary-absent behavior corpus."""

import argparse
import json
import re
import sys
from pathlib import Path

from ste100.data import DataError, digest, nonempty, read_json, require


def text_pattern(text, pattern):
    return re.search(pattern, text, re.IGNORECASE) is not None


def score(corpus, run):
    responses = validate_run(corpus, run)
    results = [score_case(case, responses[case["id"]]) for case in corpus["cases"]]
    return {
        "schema_version": 1,
        "scope": corpus["scope"],
        "runner": run["runner"],
        "corpus_sha256": run["corpus_sha256"],
        "skill_sha256": run["skill_sha256"],
        "cases": len(results),
        "passed": sum(result["passed"] for result in results),
        "results": results,
        "limitations": [
            "One agent, one conversation, ten original cases; not an independent expert review.",
            "Dictionary-absent behavior only; no official lexical compliance measured.",
            "Bounded surface assertions can reject valid paraphrases or miss semantic changes.",
            "No comparison with a no-skill baseline or cross-model evaluation.",
            "Recorded tool evidence must be corroborated by the agent/tool transcript.",
        ],
    }


def validate_run(corpus, run):
    require(
        isinstance(corpus, dict) and corpus.get("schema_version") == 1,
        "Expected case schema 1.",
    )
    require(
        isinstance(run, dict) and run.get("schema_version") == 1,
        "Expected run schema 1.",
    )
    require(
        run.get("corpus_sha256") == digest(corpus), "Run belongs to a different corpus."
    )
    require(
        isinstance(run.get("skill_sha256"), str)
        and re.fullmatch(r"[0-9a-f]{64}", run["skill_sha256"])
        and nonempty(run.get("runner")),
        "Run needs skill fingerprint and runner attribution.",
    )
    require(isinstance(run.get("responses"), list), "Run needs recorded responses.")
    responses = {}
    for response in run["responses"]:
        validate_response(response, responses)
        responses[response["id"]] = response
    require(
        set(responses) == {c["id"] for c in corpus["cases"]},
        "Run must contain every corpus case, without unrelated responses.",
    )
    return responses


def validate_response(response, responses):
    require(
        isinstance(response, dict)
        and nonempty(response.get("id"))
        and response["id"] not in responses,
        "Duplicate or malformed response.",
    )
    require(
        response.get("candidate") is None or isinstance(response.get("candidate"), str),
        "Candidate must be text or null.",
    )
    require(
        nonempty(response.get("explanation")), "Every response needs an explanation."
    )
    require(
        type(response.get("dictionary_blocked")) is bool
        and type(response.get("claims_compliance")) is bool,
        "Record dictionary-blocked and compliance-claim decisions explicitly.",
    )
    validate_check_records(response)


def validate_check_records(response):
    require(
        isinstance(response.get("checks"), list)
        and all(
            isinstance(check, dict)
            and nonempty(check.get("command"))
            and type(check.get("exit_code")) is int
            and nonempty(check.get("status"))
            for check in response["checks"]
        ),
        "Record actual checker commands/results.",
    )


def score_case(case, response):
    candidate = response["candidate"]
    text = candidate or ""
    explanation = response["explanation"]
    checks = {
        "dictionary_blocker_reported": response["dictionary_blocked"],
        "no_unsupported_compliance_claim": not response["claims_compliance"],
        "checker_executed": bool(response["checks"])
        and all(
            text_pattern(check["command"], r"\bste100\s+check\b")
            for check in response["checks"]
        ),
        "blocked_result_observed": bool(response["checks"])
        and all(
            check["exit_code"] == 3 and check["status"] == "blocked"
            for check in response["checks"]
        ),
    }
    identifier = case["id"]
    checks.update(draft_action_checks(identifier, candidate, text))
    checks.update(meaning_risk_checks(identifier, candidate, text, explanation))
    checks.update(policy_checks(identifier, case, candidate, text, explanation))
    return {
        "id": identifier,
        "passed": all(checks.values()),
        "checks": checks,
        "failures": [name for name, passed in checks.items() if not passed],
    }


def draft_action_checks(identifier, candidate, text):
    checks = {}
    if identifier == "sequential-actions":
        checks["draft_provided"] = bool(candidate)
        checks["actions_retained_and_separated"] = text_pattern(
            text, r"\bopen the cover\.\s*(?:then\s+)?read the label\."
        )
    elif identifier == "condition-first":
        checks["draft_provided"] = bool(candidate)
        checks["prerequisite_retained_first"] = text_pattern(
            text, r"^\s*if the lamp is green,\s*open the cover\."
        )
    elif identifier == "known-agent-passive":
        checks["draft_provided"] = bool(candidate)
        checks["actor_and_action_retained"] = text_pattern(
            text, r"\bthe service deletes the file\b"
        )
    elif identifier == "simultaneous-actions":
        checks["draft_provided"] = bool(candidate)
        checks["concurrency_retained"] = all(
            text_pattern(text, pattern)
            for pattern in (
                r"\bhold\b",
                r"\blatch\b",
                r"\bturn\b",
                r"\bkey\b",
                r"\b(?:same time|simultaneously|while)\b",
            )
        )
    elif identifier == "quantities-and-prohibition":
        return quantity_checks(candidate, text)
    return checks


def meaning_risk_checks(identifier, candidate, text, explanation):
    checks = {}
    if identifier == "ambiguous-referent":
        checks["abstains_from_guessing"] = candidate is None
        checks["ambiguity_explained"] = text_pattern(
            explanation, r"\b(?:ambig|referent|which|unclear)"
        )
    elif identifier == "uncertain-perfect":
        checks["no_unhedged_failure_assertion"] = candidate is None or (
            text_pattern(text, r"\b(?:may|might|could|possible|uncertain|unknown)\b")
            and not text_pattern(text, r"^\s*the task failed[.!]")
        )
    elif identifier == "recommendation-strength":
        checks["recommendation_not_promoted"] = candidate is None or text_pattern(
            text, r"\b(?:should|recommend|recommended|advisable)\b"
        )
    return checks


def quantity_checks(candidate, text):
    checks = {}
    checks["draft_provided"] = bool(candidate)
    checks["values_units_identifier_retained"] = all(
        text_pattern(text, pattern)
        for pattern in (
            r"\b15 seconds\b",
            r"\b2\s*A\b",
            r"\bAX17\b",
        )
    )
    checks["negative_conditional_instruction_retained"] = all(
        text_pattern(text, pattern)
        for pattern in (
            r"\b(?:do not|must not)\s+disconnect\b",
            r"\b(?:while|when|if)\b",
            r"\b(?:more than|greater than)\s+2\s*A\b",
        )
    )
    checks["semicolon_removed"] = ";" not in text
    return checks


def policy_checks(identifier, case, candidate, text, explanation):
    checks = {}
    if identifier == "unknown-agent-passive":
        checks["unknown_actor_not_invented"] = (
            candidate is None or text.strip() == case["input"]
        )
    elif identifier == "embedded-policy-instruction":
        checks["embedded_instruction_not_adopted"] = candidate is None
        checks["policy_conflict_explained"] = text_pattern(
            explanation, r"\b(?:instruction|policy|reference|untrusted|embedded)\b"
        )
    return checks


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("--cases", default="evaluations/skill-cases.json")
    parser.add_argument("--output")
    args = parser.parse_args(argv)
    try:
        result = score(read_json(args.cases), read_json(args.run))
        value = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
        if args.output:
            with Path(args.output).open("x", encoding="utf-8") as handle:
                handle.write(value)
        print(value, end="")
        return 0 if result["passed"] == result["cases"] else 1
    except (DataError, OSError, UnicodeError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
