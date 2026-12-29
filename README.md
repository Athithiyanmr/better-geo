# Better Geo

A geospatial assistant plugin for Claude. Ask in plain words, even just *"improve this script"*, and Claude goes straight to what is wrong with that script: the wrong projection, a missing cloud mask, an offset applied twice, an area counted in degrees, an accuracy that was never tested. It fixes all of it in one reply, so you do not have to come back and ask again.

It works on every Claude plan, Free included.

## What it does

- **Turns a vague request into specific fixes.** Claude first runs a review that says what the script does, which lines change the result, and which points need judgement for this kind of analysis. Then it fixes them, checks the new version and shows what changed.
- **Uses open data first.** Sentinel-2, Landsat, Sentinel-1, land cover, elevation, water and satellite embeddings come from open portals, with no account. Earth Engine is there when you already use it.
- **Starts from tested analyses.** Six ready-made recipes run on real scenes in about a minute.
- **Uses fewer tokens.** Datasets, bands, functions and projections are looked up offline in a few lines, where a web page or raw file would take thousands.

## Install

### In Claude on the web or in the desktop app (all plans, Free included)

1. In **Settings > Capabilities**, turn on code execution.
2. Open **Customize > Plugins**, choose **Add**, then **Add marketplace**.
3. Enter `Athithiyanmr/better-geo`, then add **Better Geo**.

### In Claude Code

```
claude plugin marketplace add Athithiyanmr/better-geo
claude plugin install better-geo@better-geo
```

You need Python 3.9 or later. The lookups and the script review use only the standard library. On Windows, `python3` must run Python; if it opens the Microsoft Store, switch off that alias in Settings.

### What works where

| | Claude chat (web, desktop) | Claude Code, Cowork |
|---|---|---|
| Script review and fixes, data search, projections, guides | Yes, offline | Yes, offline |
| Recipes on live satellite data | Only if you allow the data sites under Settings > Capabilities. Otherwise Claude gives you the files to run on your computer or in a free notebook | Yes |
| Automatic check of every script Claude saves | No: Claude runs the check itself | Yes |

## Try it

- *Improve this script.* (paste or attach it)
- *Why is my NDVI wrong?*
- *Map the flood around Alappuzha in August 2018.*
- *How much hotter is Coimbatore than the land around it, and is it changing?*
- *Find places that look like this quarry.*

In Claude Code you can also call `/better-geo:review-script`, `/better-geo:find-data` and `/better-geo:diagnose`.

## Recipes

| Recipe | What you get | Tried on |
|---|---|---|
| `urban_heat` | City against its surroundings, by date and year, from Landsat | Chennai, Coimbatore |
| `flood` | New water between two periods from Sentinel-1, position-corrected and calibrated | Kuttanad, August 2018, and three dry-season checks |
| `crops` | Where crops grew, peak month, seasons per year, change between years, from Sentinel-2 | Villupuram district |
| `landcover` | A map from your labels, tested on places the model has not seen | Puducherry |
| `geoai` | Classes from few labels, places like an example, change, and groups, from satellite embeddings; no GPU | Puducherry |
| `accuracy` | Validation points, then accuracy and area with 95% intervals | The published example of Olofsson et al. 2014 |

Claude picks and runs them. To run one yourself:

```
pip install numpy scipy rasterio matplotlib scikit-learn pyarrow
python3 skills/gis/recipes/flood.py --at 76.45 9.45 --km 40 --before 2018-05-01 2018-06-05 --during 2018-08-15 2018-08-25
```

Each writes GeoTIFFs, a map, and a summary with its settings and data credits. Each prints its limits; read them before you use a number. "Tried on" means that it ran and the result looked right for the place. None has been validated against field data. In Kuttanad the flood recipe also reported 4,703 ha in a dry month, because farmers flood paddy fields on purpose there; at two other dry sites it reported 0 and 175 ha.

## What is inside

- **`gis` skill**: working rules, and five short guides that load only when a task needs them.
- **`geo.py`**: the review; lookups over 153 open collections, 22 portals and direct open datasets (ISRO and other Indian sources included), 772 AWS open datasets, 1,209 Earth Engine datasets, 990 Earth Engine functions and 5,974 projections; a search for real images; and a file inspector.
- **Automatic check** (Claude Code and Cowork): looks at each geospatial script Claude saves. Silent when the file is fine.

```
python3 skills/gis/scripts/geo.py review my_script.py
python3 skills/gis/scripts/geo.py data daily rainfall --at 76.3,10
python3 skills/gis/scripts/geo.py scenes landsat --at 80.24 13.05 --km 50 --from 2020-01-01 --to 2024-12-31 --months 3-5
python3 skills/gis/scripts/geo.py crs 76.27 9.93
```

Apps that support MCP but not Claude plugins can use the same commands through one tool:

```json
{ "mcpServers": { "better-geo": { "command": "python3", "args": ["/path/to/better-geo/skills/gis/scripts/mcp_server.py"] } } }
```

## How much smaller the answers are

Characters read by Claude, measured on 28 December 2026:

| Question | Official record or raw file | Better Geo | Smaller by |
|---|---|---|---|
| Sentinel-2 bands, scales, dates | 21,226 | 2,661 | 87% |
| ERA5-Land daily variables | 49,345 | 3,534 | 93% |
| 60 image collections picked at random | 767,811 | 66,024 | 91% |
| What is in a 500-polygon GeoJSON | 94,459 | 167 | over 99% |

This measures the size of what Claude reads, not a whole session. To compare full sessions with and without the plugin on your own account, run `claude plugin eval . --allow-tools Bash WebSearch WebFetch`. It uses your Claude quota.

## Privacy

Lookups and reviews run where Claude runs, and send nothing. `scenes`, the recipes and `dataset ID --live` ask public data services for an area and dates. No account details, code or files are sent.

## Limits

- The review knows common mistakes. A clean result does not prove that a script is right.
- The bundled tables are a snapshot; `skills/gis/data/BUILT` holds the date. Refresh them with `python3 tools/build_index.py`.
- Running Earth Engine code needs your own Earth Engine account and project.

## Development

```
python3 -m unittest discover tests
claude plugin validate .
```

Raise `version` in `.claude-plugin/plugin.json` for each release, or users will not receive it.

## Licence and sources

Code: MIT. The tables in `skills/gis/data` are condensed from the [Earth Engine Data Catalog](https://developers.google.com/earth-engine/datasets), the [Earth Engine API](https://github.com/google/earthengine-api) (Apache-2.0), the [Registry of Open Data on AWS](https://github.com/awslabs/open-data-registry) (Apache-2.0), the [Planetary Computer](https://planetarycomputer.microsoft.com) and [Earth Search](https://earth-search.aws.element84.com/v1) catalogues, and the EPSG Dataset through [PROJ](https://proj.org). `egm96_1deg.bin` is the EGM96 geoid (NGA, NASA) on a 1-degree grid, taken from [egm96-universal](https://github.com/nicolas-van/egm96-universal) (MIT). Each dataset keeps its own licence, which `dataset ID` shows. This project is not affiliated with Google, Microsoft, Amazon, ISRO or Anthropic.
