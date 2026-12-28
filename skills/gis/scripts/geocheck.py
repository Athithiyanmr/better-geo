"""Static checks for Earth Engine (JS or Python) and Python geospatial scripts.

Every rule targets a mistake that runs without a clear error, or fails with an unhelpful one.
"""
import difflib
import json
import re

GEO_HINT = re.compile(r"\bee\.|geopandas|rasterio|shapely|pyproj|xarray|osgeo|rioxarray|sentinelsat|scihub|geemap")
STRING = r"""(?:'([^'\n]+)'|"([^"\n]+)")"""


def load_code(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    if path.endswith(".ipynb"):
        cells = [c for c in json.loads(text).get("cells", []) if c.get("cell_type") == "code"]
        return "\n".join("".join(c["source"]) if isinstance(c["source"], list) else c["source"] for c in cells), "py"
    return text, "js" if path.endswith((".js", ".gee")) else "py"


def strip_comments(code, lang):
    """Blank out comments, keeping strings and line numbers."""
    comment = r"//[^\n]*|/\*.*?\*/" if lang == "js" else r"#[^\n]*"
    strings = r"'''.*?'''|\"\"\".*?\"\"\"|'(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\""
    blank = lambda m: m[0] if m[0][0] in "'\"" else re.sub(r"[^\n]", " ", m[0])
    return re.sub(f"{strings}|{comment}", blank, code, flags=re.S)


def call_args(code, open_paren):
    """Text between a bracket and its match, plus the index after it."""
    depth, i, quote = 0, open_paren, None
    while i < len(code):
        ch = code[i]
        if quote:
            if ch == "\\":
                i += 1
            elif ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
            if depth == 0:
                return code[open_paren + 1:i], i + 1
        i += 1
    return code[open_paren + 1:], len(code)


def split_args(text):
    out, depth, start, quote = [], 0, 0, None
    for i, ch in enumerate(text):
        if quote:
            quote = None if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            out.append(text[start:i])
            start = i + 1
    out.append(text[start:])
    return [a.strip() for a in out if a.strip()]


# Real assets that the public catalogue does not list
UNLISTED = {"COPERNICUS/S1_GRD_FLOAT"}
# Collection methods after which band names are still the dataset's own
KEEPS_BANDS = {"filter", "filterDate", "filterBounds", "filterMetadata", "sort", "limit", "first", "median", "mean",
               "min", "max", "mosaic", "sum", "mode", "clip", "distinct"}


class Checker:
    def __init__(self, datasets, client):
        self.datasets, self.client = datasets, client
        self.found = []

    def add(self, level, pos, message):
        item = (self.code.count("\n", 0, pos) + 1, level, message)
        if item not in self.found:
            self.found.append(item)

    def each(self, pattern, level, message, flags=0):
        for m in re.finditer(pattern, self.code, flags):
            self.add(level, m.start(), message)

    def run(self, code, lang):
        self.found, self.lang = [], lang
        self.code = strip_comments(code, lang)
        if re.search(r"\bee\.[A-Z]|\bExport\.", self.code):
            self.earth_engine()
        if lang == "py":
            self.python()
        order = {"ERROR": 0, "WARN": 1, "INFO": 2}
        return sorted(self.found, key=lambda f: (order[f[1]], f[0]))

    # Earth Engine
    def earth_engine(self):
        code, used = self.code, set()
        for m in re.finditer(r"\bee\.(ImageCollection|Image|FeatureCollection)(?:\.load)?\(\s*" + STRING, code):
            self.dataset(m, m[2] or m[3], used)
        for m in re.finditer(r"\bee\.([A-Z]\w+)\.(\w+)\s*\(", code):
            self.static_name(m)
        for name, positional in (("reduceRegion", 3), ("reduceRegions", 3), ("sample", 2), ("sampleRegions", 3), ("stratifiedSample", 5)):
            for m in re.finditer(rf"\.{name}\s*\(", code):
                args, _ = call_args(code, m.end() - 1)
                if name == "sample" and not re.search(r"region|numPixels|geometr", args):
                    continue  # could be a pandas .sample()
                if not re.search(r"\b(scale|crsTransform|crs_transform)\b|\*\*", args) and len(split_args(args)) < positional:
                    self.add("WARN", m.start(), f"{name}() without scale: a composite's default projection is 1 degree, so the result can be silently wrong. Pass scale= the dataset's pixel size.")
        for m in re.finditer(r"Export\.image\.\w+\s*\(", code):
            args, _ = call_args(code, m.end() - 1)
            if not re.search(r"\b(scale|crsTransform|crs_transform)\b|\*\*", args) and (":" in args or "=" in args):
                self.add("WARN", m.start(), "Export.image without scale: the default is 1000 m per pixel.")

        landsat = any(re.match(r"LANDSAT/L\w+/C02/T\d_L2", d) for d in used)
        s2 = any(d.startswith("COPERNICUS/S2") and "CLOUD" not in d for d in used)
        if landsat and re.search(r"\bS[RT]_B", code) and not re.search(r"0?\.0000275|2\.75e-0?5|0?\.00341802|scale_and_offset|scaleAndOffset", code):
            self.add("WARN", re.search(r"\bS[RT]_B", code).start(), "Landsat C2 L2 bands are used without scale and offset: SR = DN*0.0000275 - 0.2, ST(K) = DN*0.00341802 + 149. Because of the offset, even ratios such as NDVI are wrong on raw DN.")
        evi = re.search(r"\b7\.5\s*\*|\*\s*7\.5\b", code)
        if evi and (s2 or landsat) and not re.search(r"10000|1e4|0\.0001|0\.0000275|2\.75e-0?5|scale_and_offset", code):
            self.add("WARN", evi.start(), "EVI needs reflectance in 0-1. Divide Sentinel-2 by 10000, or apply the Landsat scale and offset, first.")
        s1 = re.search(r"COPERNICUS/S1_GRD", code)
        if s1:
            missing = [w for w in ("instrumentMode", "transmitterReceiverPolarisation", "orbitProperties_pass") if w not in code]
            if missing:
                self.add("WARN", s1.start(), "Sentinel-1 GRD is not filtered on " + ", ".join(missing) + ": mixing modes, polarisations or look directions creates false change.")
        qa60 = re.search(r"\bQA60\b", code)
        if qa60:
            self.add("INFO", qa60.start(), "QA60 is masked out from 2022-01-25 to 2024-02-28. Prefer GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED (cs_cdf >= 0.6 is a usual start).")
        if re.search(r"randomColumn\s*\(", code) and re.search(r"errorMatrix|confusionMatrix", code):
            self.add("INFO", re.search(r"randomColumn", code).start(), "A random split puts neighbouring pixels in both train and test, which inflates accuracy. Split by polygon or spatial block.")
        if self.lang == "py":
            self.each(r"\bee\.Initialize\(\s*\)", "WARN", "ee.Initialize() needs a Cloud project: ee.Initialize(project='your-project').")
            self.each(r"\bee\.Filter\.(and|or|not)\b", "ERROR", "Python reserves this word: use ee.Filter.And, Or, Not.")
            self.each(r"\)\s*\.(and|or|not)\(", "ERROR", "Python reserves this word: use .And(), .Or(), .Not() on ee objects.")
            self.getinfo_in_loop()

    def dataset(self, m, name, used):
        data = self.datasets
        if name.startswith(("projects/", "users/")) and name not in data:
            return
        base = name if name in data else next((name[:i] for i in range(len(name) - 1, 0, -1) if name[i] == "/" and name[:i] in data), None)
        if not base:
            if "/" in name and re.fullmatch(r"[\w\-./]+", name):
                if name in UNLISTED:
                    return
                if re.match(r"LANDSAT/\w+/C01/", name):
                    self.add("ERROR", m.start(), f"'{name}': Landsat Collection 1 is retired. Use Collection 2 (C02), e.g. {name[:12]}/C02/T1_L2, and its new band names and scaling.")
                    return
                near = difflib.get_close_matches(name, data, 2, 0.75)
                self.add("WARN", m.start(), f"'{name}' is not in the public Earth Engine catalogue: mistyped, retired or unlisted." + (f" Closest: {', '.join(near)}" if near else ""))
            return
        used.add(base)
        row = data[base]
        if row.get("st") == "deprecated":
            nxt = row.get("next") or (base + "_HARMONIZED" if base + "_HARMONIZED" in data else None)
            self.add("WARN", m.start(), f"'{base}' is deprecated" + (f": use {nxt}" if nxt else f" (data ends {row.get('to', '?')})"))
        bands = {b["n"] for b in row.get("b", []) if b.get("n")}
        _, i = call_args(self.code, self.code.index("(", m.start()))
        while bands:
            step = re.compile(r"[\s\\]*\.(\w+)\s*\(").match(self.code, i)
            if not step:
                return
            args, i = call_args(self.code, step.end() - 1)
            if step[1] == "select":
                first = (split_args(args) or [""])[0]
                picked = split_args(args) if not first.startswith("[") else [first]
                names = [s[0] or s[1] for a in picked for s in re.findall(STRING, a)]
                bad = [n for n in names if n not in bands and re.fullmatch(r"\w+", n)]
                if bad:
                    self.add("ERROR", step.start(), f"{base} has no band {', '.join(bad)}. Bands: {' '.join(sorted(bands)[:24])}")
                return
            if step[1] not in KEEPS_BANDS:
                return

    def static_name(self, m):
        known = self.client.get(m[1])
        if known is None or m[2] in known or m[2].strip("_") != m[2] or m[2] in ("base", "construct"):
            return  # unknown class, real name, or library internals
        if m[2].lower() in {k.lower() for k in known}:
            return  # JS and Python differ in case; reserved words have their own rule
        near = difflib.get_close_matches(m[2], known, 3, 0.6)
        self.add("ERROR", m.start(), f"ee.{m[1]}.{m[2]} does not exist." + (f" Closest: {', '.join(near)}" if near else ""))

    def getinfo_in_loop(self):
        loops, pos = [], 0
        for line in self.code.split("\n"):
            if line.strip():
                indent = len(line) - len(line.lstrip())
                loops = [d for d in loops if d < indent]
                if loops and ".getInfo()" in line:
                    self.add("WARN", pos, "getInfo() inside a loop sends one blocking request per pass. Map on the server and fetch once, or export.")
                if re.match(r"\s*(for|while)\b", line):
                    loops.append(indent)
            pos += len(line) + 1

    # Python stack
    def python(self):
        code = self.code
        imports = lambda name: re.search(rf"^\s*(?:import\s+(?:[^\n#]*,\s*)?|from\s+){name}\b", code, re.M)
        gpd = imports("geopandas")
        if gpd:
            self.each(r"\bsjoin\([^)]*\bop\s*=", "ERROR", "sjoin(op=) was removed in GeoPandas 1.0: use predicate=.")
            self.each(r"\b(?:gpd|geopandas)\.datasets\b", "ERROR", "geopandas.datasets was removed in 1.0: use the geodatasets package or a direct source.")
            self.each(r"\.unary_union\b", "INFO", "unary_union is deprecated: use .union_all().")
            metric = re.search(r"\.(buffer|area|length|distance|centroid)\b(?=\(|[^\w(=]|$)", code)
            if metric and not re.search(r"to_crs|estimate_utm_crs", code):
                self.add("WARN", metric.start(), f".{metric[1]} with no reprojection in the file: on EPSG:4326 the unit is degrees. Use gdf.to_crs(gdf.estimate_utm_crs()), or an equal-area CRS for areas.")
        if (gpd or imports("shapely")) and re.search(r"to_crs\(\s*(?:epsg\s*=\s*)?['\"]?(?:EPSG:)?3857", code, re.I) and re.search(r"\.(area|buffer)\b", code):
            self.each(r"to_crs\(\s*(?:epsg\s*=\s*)?['\"]?(?:EPSG:)?3857", "WARN", "EPSG:3857 inflates area by 1/cos(lat)^2 (about 4x at 60 degrees). Use UTM or an equal-area CRS to measure.", re.I)
        self.each(r"\bcascaded_union\b", "ERROR", "cascaded_union was removed in Shapely 2: use union_all.")
        self.each(r"['\"]init['\"]\s*:\s*['\"]epsg|\+init=epsg", "WARN", "The 'init' CRS form is deprecated and swaps axis order: use 'EPSG:xxxx'.", re.I)
        for m in re.finditer(r"Transformer\.from_crs\s*\(", code):
            if "always_xy" not in call_args(code, m.end() - 1)[0]:
                self.add("WARN", m.start(), "Transformer.from_crs without always_xy=True: EPSG:4326 then expects (lat, lon), so x and y get swapped.")
        self.each(r"\bpyproj\.transform\s*\(", "WARN", "pyproj.transform is deprecated: use Transformer.from_crs(..., always_xy=True).")
        self.each(r"\b(?:xr|xarray)\.open_rasterio\b", "ERROR", "xarray.open_rasterio was removed: use rioxarray.open_rasterio.")
        self.each(r"scihub\.copernicus\.eu|\bsentinelsat\b", "ERROR", "Copernicus SciHub is closed: use the Copernicus Data Space STAC API, https://stac.dataspace.copernicus.eu/v1/.")
        self.each(r"catalogue\.dataspace\.copernicus\.eu/stac", "WARN", "This STAC endpoint is deprecated: use https://stac.dataspace.copernicus.eu/v1/.")
        raster = imports("rasterio") or imports("rioxarray") or imports("osgeo")
        if raster:
            for m in re.finditer(r"\(\s*(\w+)\s*-\s*(\w+)\s*\)\s*/\s*\(\s*\1\s*\+\s*\2\b", code):
                if not re.search(r"astype|float|masked\s*=\s*True|np\.divide", code):
                    self.add("WARN", m.start(), "Index computed on integer arrays: unsigned values wrap around when the difference is negative. Cast with .astype('float32') first.")
        if imports("rasterio"):
            read = re.search(r"\.read\(", code)
            if read and re.search(r"\.(mean|std|min|max|sum|percentile)\(|np\.(mean|std|min|max|sum|percentile)\(", code) and not re.search(r"nodata|masked|nanmean|nan(min|max|std|sum|percentile)|read_masks|dataset_mask", code):
                self.add("WARN", read.start(), "Statistics on read() output with no nodata handling: use src.read(masked=True).")
        if (gpd or raster) and re.search(r"train_test_split|\bKFold\(", code) and not re.search(r"GroupKFold|GroupShuffleSplit|groups\s*=", code):
            self.add("INFO", re.search(r"train_test_split|\bKFold\(", code).start(), "A random split on spatial samples inflates accuracy. Use GroupKFold on spatial blocks and report both scores.")
