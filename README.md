# Better Geo

A geospatial skill for AI assistants. Ask in plain words, even just *"improve this script"*, and your assistant goes straight to what is wrong with that script: the wrong projection, a missing cloud mask, an offset applied twice, an area counted in degrees, hourly rain added up twelve times over. It fixes all of it in one reply, so you do not have to come back and ask again.

It is one folder in the open [Agent Skills](https://agentskills.io) format, so the same files work in Claude, ChatGPT, Codex, Gemini, GitHub Copilot, Cursor and other tools that read `SKILL.md`. For anything else there is a one-file version.

## What it does

- **Turns a vague request into specific fixes.** A review says what the script does, which lines change the result, and which points need judgement for this kind of analysis. The assistant then fixes them, checks the new version and shows what changed.
- **Uses open data first.** Sentinel-2, Landsat, Sentinel-1, land cover, elevation, water and satellite embeddings come from open portals, with no account. Earth Engine is there when you already use it.
- **Starts from tested analyses.** Six ready-made recipes run on real scenes in about a minute.
- **Uses fewer tokens.** Datasets, bands, functions and projections are looked up offline in a few lines, where a web page or raw file would take thousands.

## Install

Download what you need from the [`dist`](dist) folder: open the file on GitHub and press the download button.

| Where you work | What to do |
|---|---|
| **Claude**, web or desktop | Check that code execution is on in **Settings > Capabilities**. Then **Plugins > Add > Upload plugin** and choose `better-geo-skill.zip`. If your sidebar shows **Customize** instead: **Customize > Skills > + > Create skill > Upload a skill** |
| **ChatGPT** | **Plugins > Skills > Add > Upload from your computer**, then `better-geo-skill.zip`. OpenAI's pages disagree on whether Free and Plus accounts have this: if you see no Skills tab, use the one-file version |
| **Gemini** app, on the web | **Skills > Create > Upload**, then `better-geo-skill-gemini.zip`. Keep this one for Gemini: it wants `SKILL.md` at the top of the zip |
| **Any coding tool** (Codex, Gemini CLI, Copilot, Cursor, Claude Code and more) | `npx skills add Athithiyanmr/better-geo` and pick your tools. It needs Node.js |
| Gemini CLI | `gemini skills install https://github.com/Athithiyanmr/better-geo --path skills/better-geo` |
| Claude Code, as a plugin | `claude plugin marketplace add Athithiyanmr/better-geo`, then `claude plugin install better-geo@better-geo`. This also checks every script Claude saves |
| By hand | Copy the folder `skills/better-geo` into `.agents/skills/` in your project or your home folder. Claude Code reads `.claude/skills/` |
| **Any other AI app** | Attach `better-geo-one-file.md` to the chat or project and write *"Follow this file"*. It has the rules, checklist and guides, without the automatic checker |

Install it one way only in each app, so that the assistant does not see it twice. If you had the 0.2 plugin, update it or remove it first.

The checker needs Python 3.9 or later and nothing else. On Windows, use `python` if `python3` does not start.

### What works where

| | Full skill, where the app can run Python | Full skill, no code running | One-file version |
|---|---|---|---|
| Finding and fixing mistakes | Automatic checker, offline, plus reading | Reading against a checklist | Reading against a checklist |
| Lookups: 2,100 datasets, functions, projections | Yes, offline | No | No |
| Recipes on live satellite data | Where the app allows internet access. Gemini does not. Otherwise you get the files to run on your computer or in a free notebook | No | No |

### Where it was tested

Checked on 31 December 2026 with version 0.3.0.

| Place | What was checked |
|---|---|
| Codex CLI 0.180.0, Gemini CLI 0.74.1, Copilot CLI 1.0.129, Claude Code 2.1.358 | It installs, and the tool lists it. No live conversation yet |
| Claude, ChatGPT and Gemini apps, Cursor | Built to their published rules or guides. Not yet uploaded or tried in this version |
| Agent Skills format | Passes the official validator |

**Did it work?** An improved script should end with a line such as `Better Geo 0.3.0 check: 1 file, 0 to fix, 0 notes`, or say why the check did not run. If neither is there, name the skill: *"Use the better-geo skill to improve this script"*. In Codex, always start with `$better-geo`, because Codex shows the model only the names of skills, not what they are for.

## Try it

- *Improve this script.* (paste or attach it)
- *Why is my NDVI wrong?*
- *Map the flood around Alappuzha in August 2018.*
- *How much hotter is Coimbatore than the land around it, and is it changing?*
- *Find places that look like this quarry.*

## Recipes

| Recipe | What you get | Tried on |
|---|---|---|
| `urban_heat` | City against its surroundings, by date and year, from Landsat | Chennai, Coimbatore |
| `flood` | New water between two periods from Sentinel-1, position-corrected and calibrated | Kuttanad, August 2018, and three dry-season checks |
| `crops` | Where crops grew, peak month, seasons per year, change between years, from Sentinel-2 | Villupuram district |
| `landcover` | A map from your labels, tested on places the model has not seen | Puducherry |
| `geoai` | Classes from few labels, places like an example, change, and groups, from satellite embeddings; no GPU | Puducherry |
| `accuracy` | Validation points, then accuracy and area with 95% intervals | The published example of Olofsson et al. 2014 |

Your assistant picks and runs them. To run one yourself:

```
pip install numpy scipy rasterio matplotlib scikit-learn pyarrow
python3 skills/better-geo/recipes/flood.py --at 76.45 9.45 --km 40 --before 2018-05-01 2018-06-05 --during 2018-08-15 2018-08-25
```

Each writes GeoTIFFs, a map, and a summary with its settings and data credits. Each prints its limits; read them before you use a number. "Tried on" means that it ran and the result looked right for the place. None has been validated against field data. In Kuttanad the flood recipe also reported 4,703 ha in a dry month, because farmers flood paddy fields on purpose there; at two other dry sites it reported 0 and 175 ha.

## What is inside

- **`skills/better-geo`**: the skill. `SKILL.md` holds the working rules; a checklist and five short guides load only when a task needs them.
- **`geo.py`**: the review; lookups over 153 open collections, 22 portals and direct open datasets (ISRO and other Indian sources included), 772 AWS open datasets, 1,209 Earth Engine datasets, 990 Earth Engine functions and 5,974 projections; a search for real images; and a file inspector.
- **`.claude-plugin` and `hooks`**: an optional wrapper that installs the skill as a plugin. In Claude Code and Cowork it also checks each geospatial script Claude saves, and stays silent when the file is fine.
- **`dist`**: the downloads, built from the skill by `python3 tools/package.py`.

```
python3 skills/better-geo/scripts/geo.py review my_script.py
python3 skills/better-geo/scripts/geo.py data daily rainfall --at 76.3,10
python3 skills/better-geo/scripts/geo.py scenes landsat --at 80.24 13.05 --km 50 --from 2020-01-01 --to 2024-12-31 --months 3-5
python3 skills/better-geo/scripts/geo.py crs 76.27 9.93
```

Apps that support MCP but not skills can use the same commands through one tool:

```json
{ "mcpServers": { "better-geo": { "command": "python3", "args": ["/path/to/better-geo/skills/better-geo/scripts/mcp_server.py"] } } }
```

## How much smaller the answers are

Characters read by the model, measured on 28 December 2026:

| Question | Official record or raw file | Better Geo | Smaller by |
|---|---|---|---|
| Sentinel-2 bands, scales, dates | 21,226 | 2,661 | 87% |
| ERA5-Land daily variables | 49,345 | 3,534 | 93% |
| 60 image collections picked at random | 767,811 | 66,024 | 91% |
| What is in a 500-polygon GeoJSON | 94,459 | 167 | over 99% |

This measures the size of what the model reads, not a whole session. To compare full sessions in Claude Code with and without it, run `claude plugin eval . --allow-tools Bash WebSearch WebFetch`. It uses your Claude quota.

## Privacy

Lookups and reviews run where your assistant runs, and send nothing. `scenes`, the recipes and `dataset ID --live` ask public data services for an area and dates. No account details, code or files are sent.

## Limits

- The review knows common mistakes. A clean result does not prove that a script is right.
- The bundled tables are a snapshot; `skills/better-geo/data/built.txt` holds the date. Refresh them with `python3 tools/build_index.py`.
- Running Earth Engine code needs your own Earth Engine account and project.

## Development

```
python3 -m unittest discover tests
python3 tools/package.py
```

For each release, raise the version in `scripts/geo.py`, `SKILL.md` and `.claude-plugin/plugin.json`; a test checks that they agree. Then run `tools/package.py`, so that `dist` holds the same files.

## Licence and sources

Code: MIT. The tables in `skills/better-geo/data` are condensed from the [Earth Engine Data Catalog](https://developers.google.com/earth-engine/datasets), the [Earth Engine API](https://github.com/google/earthengine-api) (Apache-2.0), the [Registry of Open Data on AWS](https://github.com/awslabs/open-data-registry) (Apache-2.0), the [Planetary Computer](https://planetarycomputer.microsoft.com) and [Earth Search](https://earth-search.aws.element84.com/v1) catalogues, and the EPSG Dataset through [PROJ](https://proj.org). `egm96_1deg.csv` is the EGM96 geoid (NGA, NASA) on a 1-degree grid, taken from [egm96-universal](https://github.com/nicolas-van/egm96-universal) (MIT). Each dataset keeps its own licence, which `dataset ID` shows. This project is not affiliated with Google, Microsoft, Amazon, ISRO, Anthropic, OpenAI or GitHub.
