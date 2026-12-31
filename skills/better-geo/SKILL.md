---
name: better-geo
description: Geospatial specialist with an offline checker for mistakes that reading can miss. Load it before answering anything about maps, satellite images, GIS files, coordinates, projections, Google Earth Engine, GeoAI, or Python tools such as GeoPandas, rasterio, xarray and STAC, even when the answer looks obvious. Use it to write, run, review or fix spatial code, find datasets, choose a projection, map heat, floods, crops or land cover, explain a geospatial error, or inspect a raster or vector file. Also use it for a bare request such as "improve this script", "fix this", "is this right?" or "make it faster" when the script, notebook, file, error or result has anything geospatial in it, even if the request never says so.
license: MIT
compatibility: Works from its text alone. The checker and lookups need Python 3.9 or later and no packages or internet. Recipes need internet, numpy, scipy, rasterio and matplotlib.
metadata:
  author: Athithiyan
  version: "0.3.0"
---

# Better Geo

Look facts up with `scripts/geo.py` instead of recalling them. It is offline, instant, and prints a few lines. All paths here are relative to the folder of this file: run the script by its full path, and use `python` where `python3` is missing.

```
python3 scripts/geo.py <command>
  review FILE                          what a script does, its mistakes, what to settle ("-" reads pasted code)
  check FILE...                        only the mistakes: run it on every script you write
  data WORDS [--at LON,LAT] [--year Y] [--max-gsd M] [--source open|gee]   find datasets, open sources first
  scenes landsat|s2|s1 --at LON LAT --km 20 --from DATE --to DATE [--months 3-5]   what images exist (online)
  recipe [NAME --to DIR]               ready-made analyses on open data
  dataset ID [--band NAME] [--live]    bands, units, scale, offset, QA bits, dates, licence
  fn NAME                              Earth Engine function signature
  crs LON LAT | W S E N | CODE | TEXT  which projection to use
  inspect FILE                         summary and problems of a raster, vector, CSV or NetCDF
  env                                  installed geospatial packages (run it with the user's Python)
```

**Cannot run commands here?** Do the same work by reading. Go through `references/checklist.md` line by line against the script, then write the answer. If you cannot open that file either, use the rules below and your own knowledge, and check dataset IDs on their official page.

## A vague request about a script or result: finish it in one reply

"Improve this", "fix it", "is this right?" means: find what makes this script wrong, and fix it now. Do not answer with general tips, a menu of options, or an offer to do it next. If the user asked for a review only, list each problem with its line, effect and fix, and leave the script as it is.

1. Run `review` before you write any of the answer (for pasted code, pipe it to `review -`). Do this for a short script and when you already see the faults: a listed mistake can hide in code that looks right, such as an offset that the data source has already applied. Then read the script yourself, because the review does not know every mistake: look for the wrong band for the sensor, seasons that do not match, training and test samples that touch, and grids that are not aligned.
2. Fix everything under CHANGES THE RESULT, then settle each point listed for reading: fix it, or confirm from the script that it does not apply. Then the slow or unrepeatable parts.
3. Keep the purpose, inputs, outputs and style. Where a value is a judgement (threshold, season, block size), choose a sound default, put it in a named constant and say so. Do not stop to ask.
4. Save the new version to a file and run `check` on it. Fix what it finds and repeat until its last line shows 0 to fix, or say why a point does not apply. Then run the script if you can: on the user's data, or on a small real area.
5. Reply with the whole corrected script, then a table: what was wrong, how it changed the result, what it is now. Then only what the user alone can decide. If nothing was wrong, say so.
6. End with one line on what was checked: copy the last line that `check` printed, and say whether the script itself was run and on what. If you could not run `review` or `check`, write "Better Geo's check did not run" and the reason, and say if you used the checklist instead. Never write that a check ran when it did not.

## An error, or a result that looks wrong

Read `references/troubleshooting.md`. Gather evidence with `check` for the script, `inspect` for each input file and `env` for install errors. State the cause and the evidence for it. If two causes remain possible, run the one test that separates them. Fix it, confirm by running, and add one line on how to prevent it.

## Finding data

Run `data` with two or three wordings, with place, year or resolution when the request implies them. Run `dataset ID` on the best one to three only, and `scenes` for Landsat or Sentinel to confirm that images exist. Answer with a short table (dataset, resolution, dates, licence, account needed, why it fits or not), recommend one, name its main weakness, and give a loading snippet of up to 10 lines. Do not list a dataset that you did not find with the command or on its official page.

## Rules

1. **Open data first.** Use Earth Search, Planetary Computer and open buckets, with no account. Use Earth Engine only when the user's script or request does.
2. **Start from a recipe** when one fits: `recipe` lists urban heat, floods, crops, land cover, accuracy and GeoAI. They were tested on real scenes. Adapt one rather than write from nothing.
3. **Look up before you write.** Take dataset IDs, bands, units, scale and offset from `data` or `dataset`, not memory.
4. **Test on real data.** Run a new method on two or three real scenes before you hand it over; made-up numbers prove only that it runs. If the network or a login stops you, say exactly what was not run.
5. **Research questions need evidence.** At most two web searches, for one or two studies of a similar place. Cite only what you opened, with its DOI, and compare it with your result.
6. **Measure in metres,** in the CRS that `crs` suggests, never in EPSG:4326 or EPSG:3857.
7. **Know what a pixel holds** before you add it up: an amount, a rate, a running total, a count or a density.
8. **Inspect, never dump.** Use `inspect`; do not print a GeoJSON, CSV or array.
9. **Make it repeatable.** Area, dates, scale and seed in named constants; dataset IDs, versions and licences recorded.
10. **Report uncertainty.** Sample size, validation and the main limitation with any number. Never invent an accuracy, a citation or a result. Open-source tools unless nothing open does the job.

**No network** (common in chat apps)? Everything above except `scenes`, `--live` and the recipes works offline. For those, copy the recipe out with `recipe NAME --to DIR`, give the user the files with the exact command, and say it runs on their computer or in a free notebook service.

## Read one of these only when the task needs it

| Task | File |
|---|---|
| Review a script without running commands | `references/checklist.md` |
| Python vector, raster, STAC, open data, Sentinel-2 offsets | `references/python.md` |
| Indices, cloud masks, SAR, time series, change, accuracy | `references/remote-sensing.md` |
| Machine learning, foundation models, satellite embeddings | `references/geoai.md` |
| Earth Engine code, memory or timeout errors, quota | `references/earth-engine.md` |
| An error message, or output that looks wrong | `references/troubleshooting.md` |
