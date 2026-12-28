---
name: review-script
description: Review and optimise a geospatial script or notebook for correctness, speed and Earth Engine quota
argument-hint: "[file]"
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/skills/gis/scripts/geo.py" *)
---

Review: $ARGUMENTS

1. Run `python3 "${CLAUDE_PLUGIN_ROOT}/skills/gis/scripts/geo.py" check FILE`, then read the file.
2. Read only the matching guide: `${CLAUDE_PLUGIN_ROOT}/skills/gis/references/earth-engine.md`, or `python.md` in the same folder.
3. Look for what the checker cannot see: wrong band for the sensor, season mismatch, leakage between training and test, area from pixel counts, misaligned grids.
4. Report findings by effect on the result: wrong answer first, then slow, then style. For each give the line, the effect and the fix.
5. Apply the fixes if the user asked for that, without changing the method silently. Run `check` again.
