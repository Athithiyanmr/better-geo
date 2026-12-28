---
name: diagnose
description: Find the cause of a geospatial error or a result that looks wrong
argument-hint: "[error message, file or symptom]"
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/skills/gis/scripts/geo.py" *)
---

Problem: $ARGUMENTS

1. Read `${CLAUDE_PLUGIN_ROOT}/skills/gis/references/troubleshooting.md`.
2. Gather evidence with `python3 "${CLAUDE_PLUGIN_ROOT}/skills/gis/scripts/geo.py"`: `check` for the script, `inspect` for each input file, `env` for install errors (use the user's own Python for `inspect` and `env`).
3. State the cause and the evidence for it. If two causes remain possible, run the one test that separates them.
4. Fix it, confirm by running, and add one line on how to prevent it.
