---
name: asd-ste100-configure
description: Configure the ASD-STE100 document gate for this workspace.
argument-hint: "[glob and text type]"
disable-model-invocation: true
---

# Configure the ASD-STE100 gate

Edit the workspace's `.ste100.json`, shared by the Claude and Copilot hooks
and the CI action.

1. Find the Git repository root and read its existing `.ste100.json`, if
   present. Preserve entries and options the user did not ask to change.
2. Identify the requested workspace-relative glob or exact path and its
   `text_type`: `procedural`, `descriptive`, or `mixed`. Ask for whichever is
   missing; do not infer a type for mixed content.
3. Add, change, or remove only the requested entries. Each entry has exactly
   one `path` or `glob` and a `text_type`. Optional `review`, `original`,
   `config`, and `glossary` paths are relative to the workspace. In glob
   entries, `{path}` in an option expands to the matched relative file path.
   Mixed documents need a per-document section configuration.
4. Validate the JSON and check that each configured glob matches files inside
   the workspace without overlapping another entry. Run the sibling
   `asd-ste100/scripts/agent-gate.py --ci --root <workspace>` if the plugin's
   checker is set up. Report configuration errors and any missing
   prerequisites or contextual reviews. If setup is missing, tell the user to
   invoke `/asd-ste100:asd-ste100-install`. Never create or approve review
   evidence on the user's behalf.
5. Tell the user which entries changed and that the same configuration is
   used by both agent hooks and CI.
