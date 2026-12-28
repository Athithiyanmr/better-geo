# Better Geo

A geospatial assistant plugin for Claude Code. It helps GIS professionals, researchers and data scientists find data, write and fix Earth Engine and Python code, apply remote sensing and GeoAI methods, and catch the mistakes that produce a wrong map without an error.

It aims at two things: **better results**, because dataset IDs, bands, scales and function names are looked up in official records and not recalled, and **fewer tokens**, because each lookup returns a few lines where a web page or a raw file would return thousands.

## Install

You need [Claude Code](https://code.claude.com/docs) and Python 3.9 or later. Nothing else: the lookups use only the standard library and work offline.

From a folder on your computer:

```
claude plugin marketplace add /path/to/better-geo
claude plugin install better-geo@better-geo
```

From GitHub, once it is published there:

```
claude plugin marketplace add Athithiyanmr/better-geo
claude plugin install better-geo@better-geo
```

Restart Claude Code, then ask as you normally would:

- *Map flood extent around Kuttanad for August 2018 with Sentinel-1.*
- *My reduceRegions call runs out of memory. Fix it.*
- *Which free elevation data is best for a hillslope study in Kerala?*

Or call a command directly:

| Command | Does |
|---|---|
| `/better-geo:find-data` | Finds and compares datasets for a purpose and place |
| `/better-geo:review-script` | Reviews a script for wrong results, speed and quota |
| `/better-geo:diagnose` | Finds the cause of an error or a strange result |

On Windows, `python3` must run Python. If it opens the Microsoft Store, switch off that alias in Settings, or the automatic script check will not run.

## What is inside

- **`gis` skill.** Working rules, plus five short guides (Earth Engine, Python, remote sensing, GeoAI, troubleshooting) that load only when a task needs them.
- **`geo.py`.** Lookups over 1,209 Earth Engine datasets, 772 AWS open datasets, 15 other portals (with ISRO and other Indian sources), 990 Earth Engine functions and 5,974 EPSG projections; a script checker; and a file inspector.
- **Automatic check.** After Claude writes a `.py`, `.js` or `.ipynb` with geospatial code, a hook checks it for retired datasets, wrong bands, functions that do not exist, missing scale, degrees used as metres and similar faults. It stays silent when the file is fine.

You can use the lookups yourself:

```
python3 skills/gis/scripts/geo.py data daily rainfall --at 76.3,10
python3 skills/gis/scripts/geo.py dataset COPERNICUS/S2_SR_HARMONIZED --band SCL
python3 skills/gis/scripts/geo.py crs 76.27 9.93
python3 skills/gis/scripts/geo.py check my_script.py
```

`inspect` needs `rasterio` for rasters, `geopandas` for vectors and `xarray` for NetCDF. GeoJSON and CSV need nothing.

## Other apps

Apps that support MCP but not Claude Code plugins can use the same lookups through one tool. Add this to the app's MCP settings:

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

Lookups run on your computer. The one network call is `dataset ID --live`, which reads that dataset's public record from Google. No account details, code or files are sent.

## Limits

- The bundled tables are a snapshot; `skills/gis/data/BUILT` holds the date. Refresh them with `python3 tools/build_index.py`.
- The checker knows common mistakes. A clean result does not prove that a script is right.
- Running Earth Engine code needs your own Earth Engine account and project.

## Development

```
python3 -m unittest discover tests
claude plugin validate .
```

Raise `version` in `.claude-plugin/plugin.json` for each release, or users will not receive it.

## Licence and sources

Code: MIT. The tables in `skills/gis/data` are condensed from the [Earth Engine Data Catalog](https://developers.google.com/earth-engine/datasets), the [Earth Engine API](https://github.com/google/earthengine-api) (Apache-2.0), the [Registry of Open Data on AWS](https://github.com/awslabs/open-data-registry) (Apache-2.0) and the EPSG Dataset through [PROJ](https://proj.org). Each dataset keeps its own licence, which `dataset ID` shows. This project is not affiliated with Google, Amazon, ISRO or Anthropic.
