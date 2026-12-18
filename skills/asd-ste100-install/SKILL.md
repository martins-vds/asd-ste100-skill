---
name: asd-ste100-install
description: Install and verify the STE100 executable in the plugin environment.
disable-model-invocation: true
---

# Install STE100

Set up the installed plugin on the host where its hooks run. This installs
`ste100` into the plugin's project environment, not the global PATH.

1. Locate this skill's installed directory. Its sibling `asd-ste100/` must
   contain `pyproject.toml`, `uv.lock`, and `data/issue9/`. Use that sibling's
   absolute path as `<project>`. If it is unavailable, report the missing
   plugin files; do not install into the user's workspace instead.
2. Check that `uv` is available. If it is missing, report that prerequisite
   and link to https://docs.astral.sh/uv/getting-started/installation/. Check
   that Python 3 and Git are available for the hooks. Stop and report any
   missing prerequisites.
3. Run the following on the plugin host, with `<project>` replaced by the
   quoted absolute path:

   ```bash
   uv sync --frozen --inexact --python 3.12 --extra model --project "<project>"
   uv run --no-sync --project "<project>" ste100 doctor --json
   ```

   Setup can download Python, dependencies, and the pinned model. Keep the
   environment selection consistent with the hooks; do not set
   `UV_PROJECT_ENVIRONMENT` for setup alone. Stop and report any failure,
   including a failed doctor check or an unwritable plugin directory.
4. Report the project path and that `ste100` is available through
   `uv run --no-sync --project "<project>" ste100`. Explain that plugin updates
   may require running this setup again. Do not claim that `ste100` is on PATH.
