---
name: find-data
description: Find and compare geospatial datasets for a purpose and place
argument-hint: "[what you need, where, when]"
disable-model-invocation: true
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/skills/gis/scripts/geo.py" *)
---

Find data for: $ARGUMENTS

1. Run `python3 "${CLAUDE_PLUGIN_ROOT}/skills/gis/scripts/geo.py" data WORDS` with two or three different wordings, adding `--at LON,LAT`, `--year` or `--max-gsd` when the request implies them.
2. Run `… dataset ID --live` on the best one to three only.
3. Answer with a short table: dataset, resolution, dates, licence, and why it fits or does not. Then recommend one, name its main weakness, and give a loading snippet of up to 10 lines.

If nothing fits, say so and name the closest option. Do not list a dataset you did not find with the command or on its official page.
