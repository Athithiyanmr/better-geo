---
name: review-script
description: Review and fix a geospatial script or notebook in one pass, for correctness, speed and repeatability
argument-hint: "[file]"
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/skills/gis/scripts/geo.py" *)
---

Review: $ARGUMENTS

Use the `gis` skill and follow its section "A vague request about a script or result". The first step is:

`python3 "${CLAUDE_PLUGIN_ROOT}/skills/gis/scripts/geo.py" review FILE`

Beyond what that prints, look for the wrong band for the sensor, seasons that do not match, training and test samples that touch, and grids that are not aligned. If the user asked for a review only, list each problem with its line, its effect on the result and the fix, wrong results first, and leave the file as it is.
