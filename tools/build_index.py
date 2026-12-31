#!/usr/bin/env python3
"""Rebuild the bundled lookup tables in data/ from their official sources.

Needs: pip install pyyaml pyproj earthengine-api   (no Earth Engine account needed)
Run:   python3 tools/build_index.py
"""
import concurrent.futures as cf
import datetime
import inspect
import io
import json
import pathlib
import re
import tarfile
import urllib.request

DATA = pathlib.Path(__file__).resolve().parent.parent / "skills" / "better-geo" / "data"
STAC = "https://storage.googleapis.com/earthengine-stac/catalog/catalog.json"
ALGORITHMS = "https://raw.githubusercontent.com/google/earthengine-api/master/python/ee/tests/algorithms.json"
AWS = "https://codeload.github.com/awslabs/open-data-registry/tar.gz/refs/heads/main"
OPEN_STAC = {"pc": "https://planetarycomputer.microsoft.com/api/stac/v1", "es": "https://earth-search.aws.element84.com/v1"}
AWS_TAGS = {
    "satellite imagery", "earth observation", "geospatial", "climate", "weather", "elevation", "lidar",
    "land cover", "land", "mapping", "oceans", "hydrology", "precipitation", "soil moisture", "air quality",
    "disaster response", "meteorological", "coastal", "water", "agriculture", "biodiversity", "ecosystems",
}
AWS_SKIP = {"autonomous vehicles", "life sciences", "genomic", "medicine", "health", "bioinformatics", "neuroscience"}


def fetch(url):
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return r.read()
        except OSError:
            if attempt == 3:
                raise


def flat(text, limit):
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text or "")
    text = re.sub(r"<[^>]+>|[*`#]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def write(name, rows):
    with open(DATA / name, "w", encoding="utf-8") as f:
        f.write("[\n" + ",\n".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in rows) + "\n]\n")  # one record a line
    print(f"{name}: {len(rows)} rows, {(DATA / name).stat().st_size // 1024} KB")


def bitmasks(band):
    out = []
    for part in (band.get("gee:bitmask") or {}).get("bitmask_parts", []):
        vals = ", ".join(f"{v.get('value')}={flat(v.get('description'), 40)}" for v in part.get("values", []))
        first, n = part.get("first_bit", 0), part.get("bit_count", 1)
        bits = f"{first}" if n == 1 else f"{first}-{first + n - 1}"
        out.append(f"bit {bits} {flat(part.get('description'), 60)}" + (f" ({vals})" if vals else ""))
    return out


def dataset(d):
    s = d.get("summaries", {})
    bands = []
    for b in s.get("eo:bands") or []:
        row = {"n": b.get("name"), "d": flat(b.get("description"), 70)}
        for src, key in (("gee:units", "u"), ("gee:scale", "s"), ("gee:offset", "o"), ("gsd", "g"), ("gee:wavelength", "w")):
            value = b.get(src)
            if isinstance(value, list):
                value = min(value) if value and src == "gsd" else None
            if value not in (None, ""):
                row[key] = value
        if bitmasks(b):
            row["bits"] = bitmasks(b)
        if b.get("gee:classes"):
            row["cls"] = ", ".join(f"{c.get('value')}={flat(c.get('description'), 30)}" for c in b["gee:classes"][:40])
        bands.append(row)
    ext = d.get("extent", {})
    interval = (ext.get("temporal", {}).get("interval") or [[None, None]])[0]
    bbox = (ext.get("spatial", {}).get("bbox") or [[-180, -90, 180, 90]])[0]
    nxt = next((l.get("title") for r in ("latest-version", "successor-version") for l in d.get("links", []) if l["rel"] == r), None)
    gsd = [v for v in s.get("gsd") or [] if isinstance(v, (int, float))]
    gsd = gsd or [b["g"] for b in bands if isinstance(b.get("g"), (int, float))]
    row = {
        "id": d["id"], "t": d.get("title"), "k": d.get("gee:type"),
        "st": "deprecated" if d.get("deprecated") or d.get("gee:status") == "deprecated" else d.get("gee:status", "ready"),
        "from": (interval[0] or "")[:10], "to": (interval[1] or "")[:10],
        "bbox": [round(v, 1) for v in bbox], "gsd": min(gsd) if gsd else None,
        "tags": d.get("keywords", []) + d.get("gee:categories", []),
        "d": flat(d.get("description"), 320), "b": bands,
        "f": [p["name"] for p in (s.get("gee:schema") or [])][:80],
        "lic": d.get("license"), "terms": flat(d.get("gee:terms_of_use"), 200), "doi": d.get("sci:doi"),
    }
    if nxt and nxt != d["id"]:
        row["next"] = nxt
    return {k: v for k, v in row.items() if v not in (None, "", [])}


def gee():
    queue, found = [STAC], []
    with cf.ThreadPoolExecutor(32) as pool:
        while queue:
            level = []
            for doc in pool.map(lambda u: json.loads(fetch(u)), queue):
                if "gee:type" in doc:
                    found.append(dataset(doc))
                else:
                    level += [l["href"] for l in doc["links"] if l["rel"] == "child"]
            queue = level
    write("gee_datasets.json", sorted(found, key=lambda r: r["id"]))


def functions():
    import ee
    short = lambda t: re.sub(r"<.*", "", t or "Object")
    rows, seen = [], set()
    for a in json.loads(fetch(ALGORITHMS))["algorithms"]:
        name = a["name"].replace("algorithms/", "")
        args = [
            {"n": x["argumentName"], "t": short(x.get("type")), "d": flat(x.get("description"), 140),
             **({"def": x.get("defaultValue")} if x.get("optional") else {"req": 1})}
            for x in a.get("arguments", [])
        ]
        row = {"n": name, "r": short(a.get("returnType")), "d": flat(a.get("description"), 260), "a": args}
        if a.get("deprecated"):
            row["dep"] = flat(a["deprecated"], 120) if isinstance(a["deprecated"], str) else "deprecated"
        rows.append(row)
        seen.add(name)
    write("ee_functions.json", rows)
    # every public name of each client class, so the checker knows what exists
    names = {}
    for cls_name, cls in inspect.getmembers(ee, inspect.isclass):
        if cls.__module__.startswith("ee."):
            names[cls_name] = {m for m in dir(cls) if not m.startswith("_")}
    for name in seen:
        if name.count(".") == 1:
            c, m = name.split(".")
            if c in names:
                names[c].add(m)
    json.dump({k: sorted(v) for k, v in names.items()}, open(DATA / "ee_client.json", "w"), separators=(",", ":"))


def crs():
    from pyproj.database import query_crs_info
    rows = []
    for c in query_crs_info(auth_name="EPSG", allow_deprecated=False):
        kind = c.type.name.replace("_CRS", "").replace("GEOGRAPHIC_2D", "geographic").lower()
        if kind not in ("projected", "geographic") or not c.area_of_use:
            continue
        a = c.area_of_use
        rows.append([int(c.code), c.name, kind[0], round(a.west, 2), round(a.south, 2), round(a.east, 2), round(a.north, 2), flat(a.name, 90)])
    write("crs.json", rows)


def aws():
    import yaml
    rows = []
    with tarfile.open(fileobj=io.BytesIO(fetch(AWS)), mode="r:gz") as tar:
        for m in tar:
            if "/datasets/" not in m.name or not m.name.endswith(".yaml"):
                continue
            d = yaml.safe_load(tar.extractfile(m).read())
            tags = set(d.get("Tags") or [])
            if not tags & AWS_TAGS or tags & AWS_SKIP or d.get("Deprecated"):
                continue
            res = [{"arn": r.get("ARN", "").replace("arn:aws:s3:::", "s3://"), "reg": r.get("Region"),
                    **({"pays": 1} if r.get("RequesterPays") else {}),
                    **({"stac": r["Explore"]} if r.get("Explore") else {})}
                   for r in d.get("Resources") or [] if r.get("Type") == "S3 Bucket"][:3]
            slug = pathlib.Path(m.name).stem
            rows.append({"id": "aws:" + slug, "t": flat(d.get("Name"), 120), "tags": sorted(tags - {"aws-pds"}),
                         "d": flat(d.get("Description"), 260), "lic": flat(str(d.get("License") or ""), 140),
                         "upd": flat(str(d.get("UpdateFrequency") or ""), 60),
                         "url": f"https://registry.opendata.aws/{slug}/", "res": res})
    write("aws_datasets.json", sorted(rows, key=lambda r: r["id"]))


def open_collections():
    """Collections that can be read without an account, from two open STAC catalogues."""
    rows = []
    for short, api in OPEN_STAC.items():
        for c in json.loads(fetch(api + "/collections"))["collections"]:
            bands = []
            for name, asset in (c.get("item_assets") or {}).items():
                if not {"data", "reflectance", "temperature"} & set(asset.get("roles") or ["data"]):
                    continue
                if name.endswith("-jp2"):
                    continue
                first = (asset.get("raster:bands") or [{}])[0]
                row = {"n": name, "d": flat(asset.get("description") if len(asset.get("title", "")) < 4 else asset.get("title"), 70), "u": first.get("unit"),
                       "s": first.get("scale"), "o": first.get("offset"), "g": first.get("spatial_resolution")}
                bands.append({k: v for k, v in row.items() if v not in (None, "")})
            summary, (start, end) = c.get("summaries") or {}, c["extent"]["temporal"]["interval"][0]
            sizes = [v for v in (summary.get("gsd") or []) if isinstance(v, (int, float))] or [b["g"] for b in bands if isinstance(b.get("g"), (int, float))]
            pays = short == "es" and (c["id"] in ("landsat-c2-l2", "sentinel-1-grd", "naip", "sentinel-2-l1c"))
            row = {"id": f"{short}:{c['id']}", "t": c.get("title"), "k": "collection", "from": (start or "")[:10], "to": (end or "")[:10],
                   "bbox": [round(v, 1) for v in c["extent"]["spatial"]["bbox"][0]][:4], "gsd": min(sizes) if sizes else None, "tags": c.get("keywords", []),
                   "d": flat(c.get("msft:short_description") or c.get("description"), 260), "b": bands[:60], "lic": None if c.get("license") in ("proprietary", "various") else c.get("license"),
                   "acc": "requester pays" if pays else "account needed" if c.get("msft:requires_account") else None}
            rows.append({k: v for k, v in row.items() if v not in (None, "", [])})
    write("open_collections.json", sorted(rows, key=lambda r: r["id"]))


if __name__ == "__main__":
    DATA.mkdir(exist_ok=True)
    for step in (gee, functions, crs, aws, open_collections):
        step()
    (DATA / "built.txt").write_text(datetime.date.today().isoformat() + "\n")
