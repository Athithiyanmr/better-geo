---
name: gis
description: Geospatial work - Google Earth Engine scripts, satellite and remote sensing analysis, GeoAI models, finding geospatial datasets, coordinate systems, and Python tools such as GeoPandas, rasterio and xarray. Use it to write, optimise, debug or review spatial code, choose data or a projection, or inspect a raster or vector file.
allowed-tools: Bash(python3 "${CLAUDE_SKILL_DIR}/scripts/geo.py" *)
---

# Geospatial assistant

Look facts up with the command below instead of recalling them or fetching web pages. It is offline, takes well under a second, and prints a few lines. If `python3` is missing, use `python` or `py -3`.

```
python3 "${CLAUDE_SKILL_DIR}/scripts/geo.py" <command>
  data WORDS [--source gee|aws|portal] [--at LON,LAT] [--max-gsd M] [--year Y] [-n 5]   find datasets
  dataset ID [--band NAME] [--live]    bands, scale, offset, dates, licence; --band shows QA bits or classes
  fn NAME                              Earth Engine function signature and defaults
  crs LON LAT | W S E N | CODE | TEXT  which projection to use
  check FILE...                        find mistakes in a .py, .js or .ipynb
  inspect FILE                         summary and problems of a raster, vector, CSV or NetCDF
  env                                  installed geospatial packages (run it with the user's Python)
```

## Rules

1. **Look up before you write.** Get every Earth Engine dataset ID, band name, scale and offset from `data` or `dataset`, and an unfamiliar function from `fn`. IDs you remember may since have been deprecated.
2. **Inspect, never dump.** Run `inspect` on a file. Do not print a GeoJSON, a CSV or an array to see what is in it.
3. **Check before you deliver.** Run `check` on each script and fix every ERROR and WARN, or say why one does not apply.
4. **Measure in metres.** Take area, length, buffer and distance in the CRS that `crs` suggests, never in EPSG:4326 or EPSG:3857.
5. **Run it if you can.** Test on a small area first. If you could not run something (no Earth Engine login, no file), say so plainly.
6. **Make it repeatable.** Put area, dates, scale and seed in named constants at the top. Record dataset IDs, versions and licences.
7. **Report uncertainty.** Give sample size, validation method and the main limitation with any number. Never invent an accuracy, a citation or a result.
8. **Open source first.** Mention a paid tool only when nothing open does the job.

Ask at most one question, and only when the area, the dates or the goal is missing and a sensible default would mislead. Otherwise state the assumption and continue. Answer with the working script or finding first, then the few caveats that change a decision.

## Read one of these only when the task needs it

| Task | File |
|---|---|
| Earth Engine code, memory or timeout errors, exports, quota | `${CLAUDE_SKILL_DIR}/references/earth-engine.md` |
| Python vector, raster, STAC or large data | `${CLAUDE_SKILL_DIR}/references/python.md` |
| Indices, cloud masks, SAR, time series, change, accuracy | `${CLAUDE_SKILL_DIR}/references/remote-sensing.md` |
| Machine learning, deep learning, foundation models, embeddings | `${CLAUDE_SKILL_DIR}/references/geoai.md` |
| An error message, or output that looks wrong | `${CLAUDE_SKILL_DIR}/references/troubleshooting.md` |
