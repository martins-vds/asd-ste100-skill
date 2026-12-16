# Linter Edge Cases

This file has intentional structural violations. It is not compliant prose.
Run `uv run --no-sync ste100 check examples/linter-edge-cases.md --text-type procedural --json`.
The report includes incomplete-list review tasks, list punctuation findings, and
any missing dictionary prerequisites. It is not limited to two findings.

## Incomplete list items

- Set the target and
- Record the result or

## Fenced code

~~~text
- This line ends with and
~~~

Code is excluded and reported for scope review, not silently counted as prose.
