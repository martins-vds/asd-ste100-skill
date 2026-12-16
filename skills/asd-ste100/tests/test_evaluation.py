"""Small synthetic detection evaluation; not a compliance accuracy benchmark."""

import json

from ste100.checker import analyze


CASES = [
    ("The task may have failed.", {"3.4"}),
    ("The task has finished.", {"3.4"}),
    ("The task might not have finished.", {"3.4"}),
    ("The task may fail.", set()),
    ("The panel was opened by the operator.", {"3.6"}),
    ("The operator opens the panel.", set()),
    ("The operator is opening the panel.", {"3.5"}),
    ("The operator opens the hatch.", set()),
    ("Open the panel and close the hatch.", {"5.2"}),
    ("Hold the latch and turn the key at the same time.", {"5.2"}),
]
DETECTORS = {"3.4", "3.5", "3.6", "5.2"}


def test_measured_nlp_detection(nlp):
    true_positive = false_positive = false_negative = 0
    misses = []
    for text, expected in CASES:
        report = analyze(text, "synthetic.txt", "procedural", "text", None,
                         {"schema_version": 1, "terms": []}, nlp)
        detected = {f["rule"] for f in report["findings"]} & DETECTORS
        true_positive += len(detected & expected)
        false_positive += len(detected - expected)
        false_negative += len(expected - detected)
        if detected != expected:
            misses.append({"text": text, "expected": sorted(expected), "detected": sorted(detected)})
    metrics = {
        "scope": "Synthetic detector candidates, not semantic compliance",
        "cases": len(CASES), "true_positive": true_positive,
        "false_positive": false_positive, "false_negative": false_negative,
        "precision": true_positive / (true_positive + false_positive) if true_positive + false_positive else None,
        "recall": true_positive / (true_positive + false_negative) if true_positive + false_negative else None,
        "differences": misses,
    }
    print(json.dumps(metrics, indent=2))
    # Snapshot the measured corpus behavior; no claim about unseen natural language.
    assert (true_positive, false_positive, false_negative) == (7, 0, 0)


def test_meaning_preservation_always_needs_evidence(nlp):
    adversarial = [
        ("The task may fail.", "The task fails."),
        ("The task should stop.", "Stop the task."),
        ("Do not open the hatch.", "Open the hatch."),
        ("Wait 10 seconds.", "Wait 5 seconds."),
        ("If the lamp is green, open the panel.", "Open the panel."),
        ("The client could be incompatible.", "The client is the usual cause."),
    ]
    for original, changed in adversarial:
        result = analyze(changed, "candidate.txt", "procedural", "text", None,
                         {"schema_version": 1, "terms": []}, nlp,
                         original=original)
        assert any(task["id"] == "meaning-preservation" and task["state"] == "pending"
                   for task in result["review_tasks"])
        assert result["exit_code"] != 0
        assert any(task["id"].startswith("meaning:") for task in result["review_tasks"])
