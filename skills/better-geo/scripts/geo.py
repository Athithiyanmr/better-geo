#!/usr/bin/env python3
"""Compact geospatial lookups for Claude. Standard library only; prints a few lines per answer.

  geo.py data QUERY... [--source open|gee] [--at LON,LAT] [--max-gsd M] [--year Y] [-n 5]
  geo.py dataset ID [--band NAME] [--live]   bands, scale, offset, QA bits, dates, licence, citation
  geo.py fn NAME                             Earth Engine function signature
  geo.py crs LON LAT | W S E N | CODE | TEXT which projection to use
  geo.py review FILE                         what a script does, its mistakes, and the points to settle ('-' reads pasted code)
  geo.py check FILE...                       find mistakes in a script or notebook
  geo.py scenes landsat|s2|s1 --at LON LAT --km 20 --from 2024-01-01 --to 2024-12-31 [--months 3-5] [--cloud 30]
  geo.py recipe [NAME --to DIR]              ready-made analyses on open data; --to copies one out
  geo.py inspect FILE                        summarise a raster or vector file and its problems
  geo.py env                                 versions of installed geospatial packages
"""
import argparse
import json
import math
import os
import pathlib
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from geocheck import GEO_HINT, Checker, load_code  # noqa: E402

VERSION = "0.3.0"
DATA = pathlib.Path(__file__).resolve().parent.parent / "data"


def rows(name):
    with open(DATA / name, encoding="utf-8") as f:
        return json.load(f)


def built():
    return (DATA / "built.txt").read_text().strip()


def cut(text, n):
    text = str(text)
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


# ---------------------------------------------------------------- data search
SYNONYMS = {
    "s2": "sentinel-2", "sentinel2": "sentinel-2", "s1": "sentinel-1", "sentinel1": "sentinel-1", "s5p": "sentinel-5p",
    "rainfall": "precipitation", "rain": "precipitation", "dem": "elevation", "dsm": "elevation", "topography": "elevation",
    "lulc": "landcover", "lst": "temperature", "population": "population", "chlorophyll": "ocean", "no2": "no2",
    "radar": "sar", "vegetation": "ndvi", "flood": "flood", "burned": "burn", "wildfire": "fire", "building": "buildings",
    "footprints": "buildings", "road": "roads", "boundaries": "boundary", "borders": "boundary", "et": "evapotranspiration",
    "embeddings": "embedding", "nightlights": "nighttime", "canopy": "canopy", "biomass": "biomass", "soils": "soil",
}
# Words people use that the official titles leave out
ALIASES = {
    "COPERNICUS/S2_SR_HARMONIZED": "sentinel-2 surface reflectance multispectral optical imagery l2a",
    "GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED": "sentinel-2 cloud mask cloud score",
    "COPERNICUS/S1_GRD": "sentinel-1 sar radar backscatter flood",
    "ESA/WorldCover/v200": "landcover land cover map 10m global",
    "JRC/GSW1_4/GlobalSurfaceWater": "surface water occurrence permanent",
    "GOOGLE/DYNAMICWORLD/V1": "landcover near real time",
    "WorldPop/GP/100m/R2025A/v1/pop": "population gridded 100m",
    "NOAA/VIIRS/DNB/MONTHLY_V1/VCMSLCFG": "nighttime lights monthly",
    "NOAA/VIIRS/DNB/ANNUAL_V22": "nighttime lights annual",
    "MODIS/061/MOD13Q1": "ndvi vegetation index 250m",
    "MODIS/061/MOD16A2GF": "evapotranspiration",
    "es:sentinel-2-l2a": "sentinel-2 surface reflectance multispectral optical imagery ndvi 10m", "es:sentinel-2-c1-l2a": "sentinel-2 surface reflectance multispectral optical",
    "pc:sentinel-2-l2a": "sentinel-2 surface reflectance multispectral optical", "pc:landsat-c2-l2": "landsat 8 9 7 5 surface reflectance surface temperature thermal 30m",
    "pc:sentinel-1-grd": "sentinel-1 sar radar backscatter flood", "es:cop-dem-glo-30": "elevation terrain slope 30m global", "pc:modis-11A1-061": "surface temperature daily 1km",
    "pc:modis-13Q1-061": "ndvi vegetation index 250m", "pc:modis-64A1-061": "burn burned area fire monthly", "pc:ms-buildings": "buildings footprints", "pc:hls2-s30": "sentinel-2 landsat harmonized 30m",
}
# First choice when several products answer the same need
PREFERRED = {
    "es:sentinel-2-l2a", "pc:landsat-c2-l2", "pc:sentinel-1-grd", "es:cop-dem-glo-30", "pc:modis-11A1-061", "pc:modis-13Q1-061", "pc:modis-64A1-061", "pc:modis-16A3GF-061", "pc:ms-buildings",
    "portal:overture", "open:alphaearth", "open:worldcover", "open:surface-water", "open:forest-change", "open:era5", "open:chirps3", "open:worldpop",
    "COPERNICUS/S2_SR_HARMONIZED", "GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED", "COPERNICUS/S1_GRD", "LANDSAT/LC08/C02/T1_L2",
    "LANDSAT/LC09/C02/T1_L2", "COPERNICUS/DEM/GLO30_2024_1", "ESA/WorldCover/v200", "GOOGLE/DYNAMICWORLD/V1", "ECMWF/ERA5_LAND/DAILY_AGGR",
    "ECMWF/ERA5_LAND/HOURLY", "UCSB-CHC/CHIRPS/V3/DAILY_SAT", "UCSB-CHC/CHIRPS/V3/DAILY_RNL", "MODIS/061/MOD13Q1", "MODIS/061/MOD11A1",
    "MODIS/061/MCD64A1", "JRC/GSW1_4/GlobalSurfaceWater", "GOOGLE/SATELLITE_EMBEDDING/V1/ANNUAL", "UMD/hansen/global_forest_change_2025_v1_13", "WorldPop/GP/100m/R2025A/v1/pop", "NASA/HLS/HLSS30/v002", "NASA/HLS/HLSL30/v002",
    "GOOGLE/Research/open-buildings/v3/polygons", "WM/geoLab/geoBoundaries/600/ADM1", "NOAA/VIIRS/DNB/MONTHLY_V1/VCMSLCFG", "NOAA/VIIRS/DNB/ANNUAL_V22", "MODIS/061/MOD16A2GF",
}
STOP = set("a an and any at best by data dataset datasets find for free from global good high i in is me most need of on open or resolution satellite some the to use using with which what".split())


def norm(text):
    text = re.sub(r"(sentinel|landsat)[ _](\d)", r"\1-\2", text.lower())
    return re.sub(r"land[ -]cover", "landcover", re.sub(r"(\d) (m|km)\b", r"\1\2", text))


def words(text):
    return [w for w in re.findall(r"[a-z0-9]+(?:-[0-9][a-z0-9]*)?", norm(text)) if w not in STOP]


def search(query, source=None, at=None, max_gsd=None, year=None, n=5):
    terms = [(w, SYNONYMS.get(w, w)) for w in words(query)]
    docs = [d for name in ("gee_datasets", "portals", "open_collections", "aws_datasets") for d in rows(name + ".json")]
    fields = []
    for d in docs:
        fields.append((
            norm(" ".join([d["id"].replace("/", " "), d.get("t") or "", ALIASES.get(d["id"], "")])),
            norm(" ".join(d.get("tags", []))),
            norm(d.get("d") or ""),
            " ".join(b.get("n", "") + " " + b.get("d", "") for b in d.get("b", [])[:60]).lower(),
        ))
    hit = lambda term, text: re.search(rf"(?<![a-z0-9]){re.escape(term)}s?(?![a-z0-9])", text) is not None
    matches = {}
    for pair in terms:
        for t in set(pair):
            matches[t] = [[hit(t, f) for f in fs] for fs in fields]
    idf = {t: math.log(1 + len(docs) / (1 + sum(any(m) for m in ms))) for t, ms in matches.items()}
    out = []
    for i, d in enumerate(docs):
        if source and (source == "gee") != ("/" in d["id"].partition(":")[0]):
            continue
        if at and d.get("bbox") and not (d["bbox"][0] <= at[0] <= d["bbox"][2] and d["bbox"][1] <= at[1] <= d["bbox"][3]):
            continue
        if max_gsd and not (d.get("gsd") and d["gsd"] <= max_gsd):
            continue
        if year and d.get("from") and not (d["from"][:4] <= str(year) <= (d.get("to") or "9999")[:4]):
            continue
        score, got = 0.0, 0
        for pair in terms:
            best = max(idf[t] * sum(w for w, m in zip((3, 2, 1, 0.7), matches[t][i]) if m) for t in set(pair))
            score += best
            got += best > 0
        if not score:
            continue
        score *= (got / len(terms)) ** 2
        if d.get("st") == "deprecated":
            score *= 0.15
        if d["id"] in PREFERRED:
            score *= 2.2
        place = d["id"].partition(":")[0]
        if source != "gee" and "/" in place:
            score *= 0.45  # Earth Engine needs an account: it fills in where the open sources have nothing as good
        elif d.get("acc"):
            score *= 0.4
        elif d.get("to") and d["to"][:4] < str(int(built()[:4]) - 3) and "global" not in d.get("tags", []):
            score *= 0.5  # an archive that stopped years ago
        elif place == "aws":
            score *= 0.6
        out.append((score, d))
    out.sort(key=lambda x: -x[0])
    return [d for _, d in out[:n]]


TABLES = {"aws": "aws_datasets.json", "portal": "portals.json", "open": "portals.json", "pc": "open_collections.json", "es": "open_collections.json"}
APIS = {"pc": "https://planetarycomputer.microsoft.com/api/stac/v1", "es": "https://earth-search.aws.element84.com/v1"}


def cmd_data(a):
    at = [float(v) for v in a.at.split(",")] if a.at else None
    found = search(" ".join(a.query), a.source, at, a.max_gsd, a.year, a.n)
    if not found:
        print("No match. Use fewer or broader words, or drop a filter.")
        return 1
    for d in found:
        if d["id"].startswith(("portal:", "open:")):
            print(f"{d['id']} | {d['t']} | {d['lic']}\n  {d['d']}")
            continue
        if d["id"].startswith("aws:"):
            where = "; ".join(r["arn"] + (" (requester pays)" if r.get("pays") else "") for r in d.get("res", [])[:1])
            print(f"{d['id']} | {d['t']} | {where} | {cut(d.get('lic', ''), 50)}\n  {cut(d.get('d', ''), 150)}")
            continue
        facts = [f"{d['gsd']:g} m" if d.get("gsd") else "", f"{d.get('from', '?')[:7]}..{d.get('to', 'now')[:7]}", d.get("k", ""),
                 "DEPRECATED -> " + d.get("next", "no successor") if d.get("st") == "deprecated" else ""]
        place = d["id"].partition(":")[0]
        facts.append((d.get("acc") or "open, no account") if place in APIS else "Earth Engine account needed")
        print(f"{d['id']} | {d['t']} | " + ", ".join(f for f in facts if f))
    print(f"(catalogue of {built()}; 'dataset ID' gives bands, scale and QA bits)")
    return 0


# ------------------------------------------------------------- dataset detail
def cmd_dataset(a):
    place = a.id.partition(":")[0]
    name = TABLES.get(place, "gee_datasets.json")
    table = {d["id"]: d for d in rows(name)}
    d = table.get(a.id) or next((v for k, v in table.items() if k.lower() == a.id.lower()), None)
    if not d:
        import difflib
        print(f"Unknown id '{a.id}'. Closest: " + (", ".join(difflib.get_close_matches(a.id, table, 4, 0.5)) or "none; try 'data'"))
        return 1
    if name in ("aws_datasets.json", "portals.json"):
        for key, value in d.items():
            print(f"{key}: {value if not isinstance(value, list) else json.dumps(value)}")
        return 0
    bands = d.get("b", [])
    if a.band:
        bands = [b for b in bands if a.band.lower() in b["n"].lower()]
        if not bands:
            print(f"No band matching '{a.band}'. Bands: " + " ".join(b["n"] for b in d.get("b", [])))
            return 1
    else:
        print(f"{d['id']} [{d['k']}] {d['t']}")
        if d.get("st") == "deprecated":
            print("DEPRECATED. Use: " + d.get("next", "see catalogue"))
        end = f"{d.get('to', 'now' if place in APIS else '?')} as of {built()}"
        if a.live and place not in APIS:
            end = live_end(d["id"]) or end + " (live check failed)"
        print(f"dates {d.get('from', '?')} to {end} | pixel {d.get('gsd', '?')} m | bbox {d.get('bbox')}")
        print(f"licence {d.get('lic', 'on the catalogue page')}: {cut(d.get('terms', ''), 140)}" + (f" | doi {d['doi']}" if d.get("doi") else ""))
    limit = 30
    for b in bands[:limit]:
        bit = [f"x{b['s']:g}" if isinstance(b.get("s"), (int, float)) else "", f"{b['o']:+g}" if isinstance(b.get("o"), (int, float)) else "",
               str(b.get("u", "")), f"{b['g']:g}m" if b.get("g") and b["g"] != d.get("gsd") else "", str(b.get("w", ""))]
        print(f"  {b['n']}: {b.get('d', '')} " + " ".join(x for x in bit if x))
        if a.band or len(bands) <= 3:
            for line in b.get("bits", []):
                print("      " + line)
            if b.get("cls"):
                print("      classes " + b["cls"])
        elif b.get("bits") or b.get("cls"):
            print(f"      ({'QA bits' if b.get('bits') else 'classes'}: --band {b['n']})")
    if len(bands) > limit:
        print(f"  … {len(bands) - limit} more, e.g. {bands[-1]['n']} (--band to filter)")
    if d.get("f") and not a.band:
        print("properties: " + ", ".join(d["f"][:25]) + (" …" if len(d["f"]) > 25 else ""))
    if place in APIS:
        print(f"STAC {APIS[place]} collection '{d['id'][3:]}' | " + d.get("acc", "no account") + ("; sign links with planetary_computer.sign_inplace" if place == "pc" else ""))
        if "sentinel-2" in d["id"]:
            print({"es:sentinel-2-c1-l2a": "offset: reflectance = DN * 0.0001 - 0.1 at every date", "es:sentinel-2-l2a": "offset: subtract 0.1 only where earthsearch:boa_offset_applied is false; the offset listed per band is not reliable"}.get(
                d["id"], "offset: reflectance = DN * 0.0001 - 0.1 from processing baseline 04.00 (25 January 2022)"))
    elif not a.band:
        print("page: https://developers.google.com/earth-engine/datasets/catalog/" + d["id"].replace("/", "_"))
    return 0


def live_end(dataset_id):
    import urllib.request
    url = f"https://storage.googleapis.com/earthengine-stac/catalog/{dataset_id.split('/')[0]}/{dataset_id.replace('/', '_')}.json"
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            end = json.load(r)["extent"]["temporal"]["interval"][0][1]
        return f"{(end or 'ongoing')[:10]} (live)"
    except (OSError, KeyError, ValueError):
        return None


# ------------------------------------------------------- Earth Engine functions
def cmd_fn(a):
    import difflib
    table = {f["n"]: f for f in rows("ee_functions.json")}
    want = a.name[3:] if a.name.startswith("ee.") else a.name
    hits = [n for n in table if n.lower() == want.lower()] or [n for n in table if n.lower().split(".")[-1] == want.lower()]
    if not hits:
        client = json.loads((DATA / "ee_client.json").read_text())
        cls, _, method = want.rpartition(".")
        if method in client.get(cls, []):
            print(f"ee.{want} exists (client library method); its signature is not in the server list.")
            return 0
        near = [n for n in table if want.lower() in n.lower()][:8] or difflib.get_close_matches(want, table, 5, 0.6)
        print(f"No Earth Engine function '{want}'. " + ("Related: " + ", ".join(near) if near else ""))
        return 1
    full = hits[:3]
    for n in full:
        f = table[n]
        sig = ", ".join(x["n"] + (f"={json.dumps(x['def'])}" if "def" in x and "req" not in x else "") for x in f["a"])
        print(f"ee.{n}({sig}) -> {f['r']}" + (f"  DEPRECATED: {f['dep']}" if f.get("dep") else ""))
        print("  " + f["d"])
        for x in f["a"]:
            if x.get("d"):
                print(f"  {x['n']}: {x['t']}. {x['d']}")
    if len(hits) > 3:
        print("also: " + ", ".join(hits[3:15]))
    return 0


# ------------------------------------------------------------------------- CRS
def utm(lon, lat):
    zone = min(int((lon + 180) // 6) + 1, 60)
    if 56 <= lat < 64 and 3 <= lon < 12:
        zone = 32
    if 72 <= lat <= 84 and 0 <= lon < 42:
        zone = 31 if lon < 9 else 33 if lon < 21 else 35 if lon < 33 else 37
    return zone, (32600 if lat >= 0 else 32700) + zone


def cmd_crs(a):
    table = rows("crs.json")
    show = lambda r: print(f"EPSG:{r[0]} {r[1]} ({'projected' if r[2] == 'p' else 'geographic'}) | {r[7]} | {r[3]},{r[4]},{r[5]},{r[6]}")
    try:
        nums = [float(v) for v in re.split(r"[,\s]+", " ".join(a.where).strip()) if v]
    except ValueError:
        nums = None
    if nums is None or len(nums) == 1:
        text = " ".join(a.where).lower().replace("epsg:", "").strip()
        found = [r for r in table if str(r[0]) == text] or [r for r in table if all(w in f"{r[1]} {r[7]}".lower() for w in text.split())]
        for r in found[:6]:
            show(r)
        print(f"{len(found)} match(es)" if found else "No match; try coordinates instead.")
        return 0 if found else 1
    if len(nums) == 2:
        w, s, e, n = nums[0], nums[1], nums[0], nums[1]
    elif len(nums) == 4:
        w, s, e, n = nums
    else:
        print("Give LON LAT, or W S E N.")
        return 1
    if not (-180 <= w <= e <= 180 and -90 <= s <= n <= 90):
        print("Out of range. Order is longitude first: LON LAT, or W S E N.")
        return 1
    lon, lat = (w + e) / 2, (s + n) / 2
    if abs(lat) <= 84 and utm(w, lat)[0] == utm(e, lat)[0] and n - s < 12:
        zone, code = utm(lon, lat)
        print(f"distance, buffers, local area: EPSG:{code} WGS 84 / UTM zone {zone}{'N' if lat >= 0 else 'S'} (distance error up to about 0.1% inside the zone)")
    else:
        print("extent crosses UTM zones: use one of the projections below for the whole area")
    print(f"area over a large extent: +proj=laea +lat_0={lat:.4g} +lon_0={lon:.4g} +datum=WGS84 +units=m (equal-area, centred here); global: EPSG:6933")
    slack_x, slack_y = (e - w) * 0.03, (n - s) * 0.03  # a few percent of overhang is fine for a country-sized box
    inside = [r for r in table if r[2] == "p" and r[3] <= w + slack_x and r[5] >= e - slack_x and r[4] <= s + slack_y and r[6] >= n - slack_y and "UTM zone" not in r[1]
              and (r[5] - r[3]) * (r[6] - r[4]) < 5000]
    inside.sort(key=lambda r: ((r[5] - r[3]) * (r[6] - r[4]), "WGS 84" not in r[1], -r[0]))
    if inside:
        print("national or regional CRS covering it (smallest area first):")
        for r in inside[:4]:
            print(f"  EPSG:{r[0]} {r[1]} | {cut(r[7], 60)}")
    print("web tiles only, never measurement: EPSG:3857")
    return 0


# ----------------------------------------------------------------------- check
def checker():
    return Checker({d["id"]: d for d in rows("gee_datasets.json")}, json.loads((DATA / "ee_client.json").read_text()), built())


def pasted():
    """Code from standard input, with its language guessed."""
    code = sys.stdin.read()
    script = re.search(r"^\s*(?:var|let|const|function)\s|\bMap\.(?:addLayer|centerObject)\(|;\s*$", code, re.M)
    python = re.search(r"^\s*(?:import|from)\s+\w|^\s*def\s+\w+\(|\bee\.Initialize", code, re.M)
    return code, "js" if script and not python else "py"


def cmd_review(a):
    code, lang = pasted() if a.file == "-" else load_code(a.file)
    c = checker()
    r = c.review(code, lang)
    kind = ("Earth Engine " if re.search(r"\bee\.[A-Z]", code) else "") + {"js": "JavaScript", "py": "Python"}[lang]
    table = c.datasets
    data = [f"{d} ({table[d].get('gsd', '?')} m, {table[d].get('from', '?')[:4]}-{table[d].get('to', 'now')[:4]})" for d in r["data"][:6]]
    print(f"{kind}, {code.count(chr(10)) + 1} lines" + (" | does: " + ", ".join(r["tasks"]) if r["tasks"] else "") + (" | data: " + "; ".join(data) if data else ""))
    if not GEO_HINT.search(code):
        print("! no geospatial library recognised: these checks do not apply")
    for title, levels in (("CHANGES THE RESULT OR FAILS", ("ERROR", "WARN")), ("SLOWER, OR HARDER TO REPEAT", ("INFO",))):
        some = [f for f in r["findings"] if f[1] in levels]
        if some:
            print(title)
            for line, level, message in some[:25]:
                print(f"  line {line}: {message}")
    if not r["findings"]:
        print("no known mistake found by the checker")
    if r["look"]:
        print("SETTLE THESE BY READING THE SCRIPT (nothing in it shows they were handled)")
        for text in r["look"]:
            print("  - " + text)
    print("NEXT: unless only a review was asked for, fix all of this in one reply, save the new version, run `check` on it, and end the reply with the last line it prints.")
    return 0


def cmd_check(a):
    c, worst, left, notes = checker(), 0, 0, 0
    for path in a.files:
        found = c.run(*(pasted() if path == "-" else load_code(path)))
        for line, level, message in found:
            print(f"{path}:{line} {level} {message}")
            worst = max(worst, level == "ERROR")
            left, notes = left + (level != "INFO"), notes + (level == "INFO")
        if not found:
            print(f"{path}: no known problem found")
    print(f"Better Geo {VERSION} check: {len(a.files)} file{'s' * (len(a.files) != 1)}, {left} to fix, {notes} note{'s' * (notes != 1)}. It knows common mistakes, not all.")
    return worst


def just_written(event):
    """Scripts this tool call saved. A shell command can save one too, so look for paths in it that changed a moment ago."""
    given = event.get("tool_input", {})
    if given.get("file_path"):
        return [given["file_path"]]
    command, folder = given.get("command", ""), event.get("cwd") or os.getcwd()
    folders = [folder] + [os.path.join(folder, os.path.expanduser(d.strip("'\""))) for d in re.findall(r"\bcd\s+('[^']+'|\"[^\"]+\"|[^\s;&|]+)", command)]
    names = [a or b or c for a, b, c in re.findall(r"'([^'\n]+\.(?:py|js|ipynb))'|\"([^\"\n]+\.(?:py|js|ipynb))\"|([^\s'\"<>=;|&()]+\.(?:py|js|ipynb))\b", command)]
    own = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    paths = {os.path.realpath(os.path.join(f, os.path.expanduser(n))) for f in folders for n in names[:20]}
    return sorted(p for p in paths if os.path.isfile(p) and time.time() - os.path.getmtime(p) < 90 and not p.startswith(os.path.realpath(own)))[:4]


def cmd_hook(_):
    """PostToolUse hook: silent unless a script that was just saved has a real problem."""
    try:
        event, notes = json.load(sys.stdin), []
        for path in just_written(event):
            if not path.endswith((".py", ".js", ".ipynb")) or not os.path.isfile(path) or os.path.getsize(path) > 500_000:
                continue
            code, lang = load_code(path)
            if not GEO_HINT.search(code):
                continue
            found = [f for f in checker().run(code, lang) if f[1] != "INFO"][:8]
            if found:
                notes.append(f"geospatial check of {os.path.basename(path)}:\n" + "\n".join(f"line {n} {lv}: {msg}" for n, lv, msg in found))
        if notes:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": "\n".join(notes)}}))
    except Exception:  # a broken check must never interrupt someone's work
        pass
    return 0


# ---------------------------------------------------------------------- recipes
RECIPES = pathlib.Path(__file__).resolve().parent.parent / "recipes"


def cmd_scenes(a):
    """What images exist, from the open catalogues. Needs the internet, but no account and no extra package."""
    import eo
    if a.at and not a.bbox:
        d = a.km / 222
        a.bbox = [a.at[0] - d / math.cos(math.radians(a.at[1])), a.at[1] - d, a.at[0] + d / math.cos(math.radians(a.at[1])), a.at[1] + d]
    if not a.bbox:
        print("Give the area: --at LON LAT --km 20, or --bbox W S E N.")
        return 1
    try:
        if a.sensor == "s1":
            found = eo.s1_scenes(a.bbox, a.start, a.end, a.months)
        else:
            found = {"s2": eo.s2_scenes, "landsat": eo.landsat_scenes}[a.sensor](a.bbox, a.start, a.end, a.cloud, a.months)
    except eo.Unavailable as e:
        print(f"STOPPED: {e}")
        return 1
    if not found:
        print("No image matches. Raise --cloud or widen the dates.")
        return 1
    years = {}
    for g in found:
        years.setdefault(g["date"][:4], []).append(g)
    print(f"{len(found)} passes" + ("" if a.sensor == "s1" else f" under {a.cloud:g}% cloud") + ", per year: " + ", ".join(f"{y} {len(v)}" for y, v in years.items()))
    if a.sensor == "s1":
        orbits = {}
        for g in found:
            orbits.setdefault(g["orbit"], []).append(g)
        for orbit, v in sorted(orbits.items(), key=lambda t: -max(g["covers"] for g in t[1])):
            print(f"  orbit {orbit}: {len(v)} passes, covers up to {max(g['covers'] for g in v):.0%} | " + " ".join(g["date"] for g in v[-a.n:]))
        print("Compare only passes of one orbit.")
    else:
        for g in sorted(sorted(found, key=lambda g: g["cloud"] - 60 * g["covers"])[:a.n], key=lambda g: g["key"]):
            print(f"  {g['key']}: cloud {g['cloud']:.0f}%, covers {g['covers']:.0%} | {' '.join(i['id'] for i in g['items'][:3])}")
        print("Cloud is for whole scenes, not your area.")
    return 0


def cmd_recipe(a):
    """List the recipes, or copy one with what it needs, to run on the user's computer or in a notebook service."""
    import shutil
    found = {p.stem: p for p in sorted(RECIPES.glob("*.py")) if not p.name.startswith("_")}
    if a.name not in found:
        for name, path in found.items():
            print(f"{name}: {re.search(chr(34) * 3 + '(.*)', path.read_text(encoding='utf-8'))[1]}")
        return 0 if a.name is None else 1
    folder = pathlib.Path(a.to or a.name)
    folder.mkdir(parents=True, exist_ok=True)
    for path in (found[a.name], RECIPES / "_learn.py", RECIPES / "landcover.py", RECIPES.parent / "scripts" / "eo.py"):
        if path.stem in (a.name, "eo") or f"import {path.stem}" in found[a.name].read_text(encoding="utf-8"):
            shutil.copy(path, folder / path.name)
    shutil.copy(RECIPES.parent / "scripts" / "egm96_1deg.csv", folder)  # sea level table that eo.py reads
    print(f"{folder}: {', '.join(sorted(p.name for p in folder.glob('*.py')))}\nrun: pip install numpy scipy rasterio matplotlib scikit-learn pyarrow && python3 {found[a.name].name} --help")
    return 0


# --------------------------------------------------------------------- inspect
def need(package):
    print(f"{package} is not installed in {sys.executable}. Run this script with the Python of the user's geospatial environment.")
    return 2


def cmd_inspect(a):
    path = a.file
    if not os.path.exists(path) and "://" not in path:
        print(f"No such file: {path}")
        return 1
    ext = os.path.splitext(path)[1].lower()
    if ext in (".csv", ".tsv"):
        return inspect_table(path, "\t" if ext == ".tsv" else ",")
    if ext in (".geojson", ".json"):
        return inspect_geojson(path)
    if ext in (".nc", ".nc4", ".zarr", ".h5", ".hdf5"):
        return inspect_cube(path)
    if ext in (".shp", ".gpkg", ".parquet", ".geoparquet", ".fgb", ".kml", ".gdb", ".zip"):
        return inspect_vector(path)
    return inspect_raster(path)


def report(problems):
    for p in problems:
        print("! " + p)
    if not problems:
        print("no problem found")


def inspect_raster(path):
    try:
        import rasterio
        from rasterio.enums import Resampling
    except ImportError:
        return need("rasterio")
    with rasterio.open(path) as src:
        crs = src.crs.to_string() if src.crs else "NONE"
        print(f"{src.driver} {src.width}x{src.height} {src.count} band(s) {'/'.join(sorted(set(src.dtypes)))} | crs {cut(crs, 60)} | pixel {src.res[0]:.6g} x {src.res[1]:.6g} | nodata {src.nodata}")
        print("bounds " + " ".join(f"{v:.6g}" for v in src.bounds))
        bad, factor = [], max(1, max(src.width, src.height) // 512)
        shape = (max(1, src.height // factor), max(1, src.width // factor))
        for i in list(src.indexes)[:12]:
            arr = src.read(i, out_shape=shape, masked=True, resampling=Resampling.nearest)
            valid = arr.compressed()
            label = src.descriptions[i - 1] or ""
            if not valid.size:
                print(f"  band {i} {label}: no valid pixel in the sample")
                bad.append(f"band {i} is entirely nodata")
                continue
            print(f"  band {i} {label}: min {valid.min():.4g} mean {valid.astype('float64').mean():.4g} max {valid.max():.4g} valid {100 * valid.size / arr.size:.0f}% scale {src.scales[i - 1]:g} offset {src.offsets[i - 1]:g}")
            for v in (-9999, -32768, -3.4028234663852886e38):
                if src.nodata is None and (valid == v).any():
                    bad.append(f"band {i} holds {v:g} but nodata is not set: statistics will be wrong")
        if src.count > 12:
            print(f"  … {src.count - 12} more bands")
        if not src.crs:
            bad.append("no CRS: find it in the source's documentation, do not guess")
        elif src.crs.is_geographic:
            bad.append("geographic CRS: pixels are in degrees, so reproject before measuring area or slope")
        if max(src.width, src.height) > 2048 and (not src.is_tiled or not src.overviews(1)):
            bad.append("not cloud-optimised: gdal_translate -of COG -co COMPRESS=DEFLATE in.tif out.tif")
        print(f"(statistics from every {factor}th pixel)" if factor > 1 else "(statistics from all pixels)")
        report(bad)
    return 0


def inspect_vector(path):
    try:
        import geopandas as gpd
    except ImportError:
        return need("geopandas")
    gdf = gpd.read_parquet(path) if path.endswith("parquet") else gpd.read_file(path)
    kinds = gdf.geom_type.value_counts(dropna=False).to_dict()
    print(f"{len(gdf)} features {kinds} | crs {gdf.crs.to_string() if gdf.crs else 'NONE'}")
    print("bounds " + " ".join(f"{v:.6g}" for v in gdf.total_bounds))
    print("columns " + ", ".join(f"{c}:{t}" + (f"({gdf[c].isna().sum()} null)" if gdf[c].isna().any() else "") for c, t in gdf.dtypes.items() if c != gdf.geometry.name))
    bad, empty = [], int((gdf.geometry.isna() | gdf.geometry.is_empty).sum())
    invalid = int((~gdf.geometry.is_valid & gdf.geometry.notna()).sum())
    if empty:
        bad.append(f"{empty} null or empty geometries")
    if invalid:
        bad.append(f"{invalid} invalid geometries: use gdf.geometry.make_valid()")
    dup = int(gdf.geometry.to_wkb().duplicated().sum())
    if dup:
        bad.append(f"{dup} duplicate geometries")
    if not gdf.crs:
        bad.append("no CRS: set_crs() only once you know it from the source")
    elif gdf.crs.is_geographic:
        bad.append(f"geographic CRS: use to_crs('{gdf.estimate_utm_crs()}') or equal-area before area, length or buffer")
    report(bad)
    return 0


def inspect_geojson(path):
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    feats = d.get("features") if d.get("type") == "FeatureCollection" else [d] if d.get("type") == "Feature" else None
    if feats is None:
        print(f"Not a GeoJSON feature collection. Top-level keys: {list(d)[:12]}")
        return 1
    kinds, props, xs, ys, empty = {}, {}, [], [], 0

    def walk(c):
        if c and isinstance(c[0], (int, float)):
            xs.append(c[0])
            ys.append(c[1])
        else:
            for x in c:
                walk(x)
    for ft in feats:
        g = ft.get("geometry")
        if not g:
            empty += 1
            continue
        kinds[g["type"]] = kinds.get(g["type"], 0) + 1
        for part in g.get("geometries", [g]):
            walk(part.get("coordinates", []))
        for k, v in (ft.get("properties") or {}).items():
            props.setdefault(k, type(v).__name__)
    print(f"{len(feats)} features {kinds} | GeoJSON, so EPSG:4326 unless a legacy 'crs' member says otherwise")
    if xs:
        print(f"bounds {min(xs):.6g} {min(ys):.6g} {max(xs):.6g} {max(ys):.6g}")
    print("columns " + ", ".join(f"{k}:{t}" for k, t in list(props.items())[:40]))
    bad = [f"{empty} features have no geometry"] if empty else []
    if xs and (max(map(abs, xs)) > 180 or max(map(abs, ys)) > 90):
        bad.append("coordinates are not degrees, or latitude and longitude are swapped" + (f"; the file declares {d['crs']}" if d.get("crs") else ""))
    report(bad)
    return 0


def inspect_table(path, sep):
    import csv
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f, delimiter=sep)
        cols, data = reader.fieldnames or [], list(reader)
    print(f"{len(data)} rows | columns {', '.join(cols[:40])}")
    find = lambda names: next((c for c in cols if c.strip().lower() in names), None)
    x, y = find({"lon", "long", "longitude", "lng", "x", "decimallongitude"}), find({"lat", "latitude", "y", "decimallatitude"})
    if not (x and y):
        print("no longitude/latitude columns recognised")
        return 0
    pts, bad = [], []
    for r in data:
        try:
            pts.append((float(r[x]), float(r[y])))
        except (TypeError, ValueError):
            pass
    if len(pts) < len(data):
        bad.append(f"{len(data) - len(pts)} rows have no usable coordinates")
    if pts:
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        print(f"coordinates {x}/{y}: bounds {min(xs):.6g} {min(ys):.6g} {max(xs):.6g} {max(ys):.6g}")
        zero, dup = pts.count((0.0, 0.0)), len(pts) - len(set(pts))
        if max(map(abs, ys)) > 90:
            bad.append("latitude outside -90..90: columns are swapped, or the coordinates are projected")
        if zero:
            bad.append(f"{zero} points at 0,0")
        if dup:
            bad.append(f"{dup} duplicate locations")
    report(bad)
    return 0


def inspect_cube(path):
    try:
        import xarray as xr
    except ImportError:
        return need("xarray")
    ds = xr.open_zarr(path) if path.endswith(".zarr") else xr.open_dataset(path)
    print("dims " + ", ".join(f"{k}={v}" for k, v in ds.sizes.items()))
    for name, c in ds.coords.items():
        if c.ndim == 1 and c.size:
            print(f"  {name}: {c.values[0]} .. {c.values[-1]}")
    for name, v in list(ds.data_vars.items())[:25]:
        print(f"  {name}{v.dims} {v.dtype} {v.attrs.get('units', '')} {cut(v.attrs.get('long_name', ''), 60)}")
    bad = []
    lon = next((ds[c] for c in ("lon", "longitude", "x") if c in ds.coords and ds[c].size), None)
    if lon is not None and lon.ndim == 1 and 180 < float(lon.max()) <= 360:
        bad.append("longitude runs 0..360: ds.assign_coords(lon=((ds.lon + 180) % 360) - 180).sortby('lon') before clipping")
    if "spatial_ref" not in ds.coords and not any("grid_mapping" in {**v.attrs, **v.encoding} for v in ds.data_vars.values()):
        bad.append("no CRS stored: check the documentation, then ds.rio.write_crs(...)")
    report(bad)
    return 0


def cmd_env(_):
    from importlib import metadata
    names = ("gdal rasterio fiona pyogrio geopandas shapely pyproj rioxarray xarray dask numpy pandas earthengine-api geemap pystac-client "
             "odc-stac stackstac planetary-computer earthaccess osmnx duckdb exactextract rasterstats scikit-learn torch torchgeo terratorch").split()
    have, missing = [], []
    for n in names:
        try:
            have.append(f"{n} {metadata.version(n)}")
        except metadata.PackageNotFoundError:
            missing.append(n)
    print(f"Python {sys.version.split()[0]} at {sys.executable}")
    print("installed: " + (", ".join(have) or "none"))
    print("missing: " + ", ".join(missing))
    gdal = {}
    for mod, attr in (("rasterio", "__gdal_version__"), ("pyogrio", "__gdal_version_string__"), ("fiona", "__gdal_version__")):
        try:
            gdal[mod] = getattr(__import__(mod), attr)
        except Exception as e:  # a broken binary install raises many kinds of error
            if any(h.startswith(mod + " ") for h in have):
                print(f"! {mod} is installed but does not import: {type(e).__name__}: {cut(e, 120)}")
    if gdal:
        print("bundled GDAL: " + ", ".join(f"{k} {v}" for k, v in gdal.items()))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("data")
    s.add_argument("query", nargs="+")
    s.add_argument("--source", choices=["open", "gee"])
    s.add_argument("--at")
    s.add_argument("--max-gsd", type=float)
    s.add_argument("--year", type=int)
    s.add_argument("-n", type=int, default=5)
    s = sub.add_parser("dataset")
    s.add_argument("id")
    s.add_argument("--band")
    s.add_argument("--live", action="store_true")
    sub.add_parser("fn").add_argument("name")
    sub.add_parser("crs").add_argument("where", nargs="+")
    sub.add_parser("review").add_argument("file")
    sub.add_parser("check").add_argument("files", nargs="+")
    sub.add_parser("inspect").add_argument("file")
    sub.add_parser("env")
    sub.add_parser("hook")
    s = sub.add_parser("scenes")
    s.add_argument("sensor", choices=["landsat", "s2", "s1"])
    s.add_argument("--bbox", nargs=4, type=float)
    s.add_argument("--at", nargs=2, type=float)
    s.add_argument("--km", type=float, default=20)
    s.add_argument("--from", dest="start", required=True)
    s.add_argument("--to", dest="end", required=True)
    s.add_argument("--months")
    s.add_argument("--cloud", type=float, default=30)
    s.add_argument("-n", type=int, default=8)
    s = sub.add_parser("recipe")
    s.add_argument("name", nargs="?")
    s.add_argument("--to")
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["crs"]:  # keep argparse from reading negative coordinates as options
        a = argparse.Namespace(cmd="crs", where=argv[1:]) if argv[1:] else p.parse_args(argv)
    else:
        if argv[:1] == ["data"] and "--at" in argv[:-1]:
            i = argv.index("--at")
            argv[i:i + 2] = ["--at=" + argv[i + 1]]
        a = p.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    return globals()["cmd_" + a.cmd](a)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:  # output piped to head
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
