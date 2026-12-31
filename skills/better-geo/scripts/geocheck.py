"""Static checks for Earth Engine (JS or Python) and Python geospatial scripts.

Every rule targets a mistake that runs without a clear error, or fails with an unhelpful one.
"""
import difflib
import json
import re

GEO_HINT = re.compile(r"\bee\.|geopandas|rasterio|shapely|pyproj|xarray|osgeo|rioxarray|sentinelsat|scihub|geemap|pystac|odc\.stac|stackstac")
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


def strip_strings(code):
    return re.sub(r"'(?:\\.|[^'\\\n])*'|\"(?:\\.|[^\"\\\n])*\"", "''", code)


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

# Bands that hold a rate: what one image adds, and signs in the script that this was done
RATE = re.compile(r"^(?:mm/hr|kg/m\^2/s|kg m\^-2 s\^-[12])$")
SECONDS = r"\b(?:3600|10800|21600|86400)\b|60\s*\*\s*60|\b(?:3\.6e3|1\.08e4|2\.16e4|8\.64e4)\b|864e2"
STEPS = [
    (r"NASA/GPM_L3/IMERG_V", "0.5, because the images are half an hour apart", r"(?<!\d)0?\.5\b|\b1\s*/\s*2\b|divide\(\s*2(?:\.0)?\s*\)|/\s*2\b|\b30\s*/\s*60\b"),
    (r"NASA/GPM_L3/IMERG_MONTHLY|TRMM/3B43", "the hours in its month", r"\b24\b|\b7[0-4]\d\b|hour"),
    (r"TRMM/3B42$", "3, because the images are 3 hours apart", r"(?:multiply\(|\*)\s*3\b|\b3(?:\.0)?\s*\*"),
    (r"NASA/GLDAS/\w+/NOAH|NASA/SMAP/SPL4", "10800 seconds, because the images are 3 hours apart", SECONDS),
    (r"NASA/GLDAS/\w+/CLSM", "86400 seconds", SECONDS),
    (r"NASA/FLDAS", "the seconds in its month", SECONDS),
    (r"NOAA/CFSV2", "21600 seconds, because the images are 6 hours apart", SECONDS),
    (r"ECMWF/ERA5/HOURLY", "3600 seconds", SECONDS),
]
# Datasets whose pixels hold a number of things, so that pixels of another size need a sum
COUNTS = re.compile(r"WorldPop/|CIESIN/GPW.*(?:[Cc]ount|Basic_Demographic)|JRC/GHSL/.*GHS_(?:POP|BUILT_[SV])|POP_GPW|LandScan|LANDSCAN|livestock-headcount")
POP_FILE = re.compile(r"worldpop|ghs_?pop|landscan|hrsl|_ppp_|_pop_|gpw\w*count|(?:^|[/_\-. ])pop(?:ulation)?(?:[/_\-. \d]|$)", re.I)


# What a script is for, judged from its own words
TASKS = {
    "classification": r"classif(?:y|ier)|RandomForest|smile(?:RandomForest|Cart|GradientTreeBoost)|XGB|svm|KMeans|wekaKMeans",
    "change detection": r"\bchange_?(?:map|detect)|\bbefore\b|\bafter\b|dNBR|\bpre_|\bpost_",
    "trend or time series": r"trend|sen'?s|linearFit|kendall|polyfit|linregress|time.?series|landtrendr|ccdc",
    "area figures": r"pixelArea|\.area\b|hectare|sq_?km|km2|\bacres?\b",
    "flood or water": r"flood|ndwi|mndwi|inundat",
    "surface temperature": r"\bLST\b|ST_B(?:10|6)|lwir|surface.?temperature|heat.?island",
    "terrain": r"slope|aspect|hillshade|twi\b|flow.?acc",
    "zonal statistics": r"zonal|reduceRegions|exactextract",
    "deep learning": r"\btorch\b|tensorflow|keras|terratorch|unet",
}
# Points only a reader can settle: shown when the script does the thing (first pattern) and shows no sign of the safeguard (second)
LOOK = [
    (r"classif(?:y|ier)|RandomForest|XGB|smile\w+", r"errorMatrix|confusion|accuracy|f1_score|kappa|classification_report|cohen", "No accuracy is measured. Hold out whole blocks or polygons and report per-class user's and producer's accuracy."),
    (r"classif(?:y|ier)|RandomForest|XGB|smile\w+", r"$^", "Do the training labels come from the same year and season as the imagery, and are rare classes sampled enough?"),
    (r"classif\w+[\s\S]*(?:pixelArea|\.area\b|hectare|km2)|(?:pixelArea|hectare|km2)[\s\S]*classif", r"olofsson|error.?adjusted|confidence", "Area comes from counting classified pixels, which carries the map's errors. Give an error-adjusted area with a 95% interval (recipes/accuracy.py)."),
    (r"(?i)\bbefore\b[\s\S]*\bafter\b|\bpre_[\s\S]*\bpost_|dNBR|\bchange_?(?:map|detect)", r"calendarRange|\.month|season", "Change between dates: are both sides the same season, sensor, orbit and compositing method?"),
    (r"(?i)linearFit|linregress|polyfit|trend", r"(?i)kendall|sens?_?slope|theil", "A least-squares trend is sensitive to outliers and autocorrelation: use Sen's slope with Mann-Kendall, on one value per season."),
    (r"\b(?:ndvi|ndwi|mndwi|nbr|ndbi)\w*\s*(?:\.(?:gt|gte|lt|lte)\(|[<>]=?)\s*-?[\d.]+|\.(?:gt|gte|lt|lte)\(\s*-?0?\.\d+|(?i:ndvi|ndwi|nbr|ndbi)[^\n=]*\)\s*[<>]=?\s*-?0?\.\d+", r"(?i)otsu|percentile", "A fixed threshold decides the result. Is it derived here (Otsu) or from a study of a similar place? Report how the figure moves with threshold ±0.05."),
    (r"(?i)LANDSAT/L[ET]0[57][\s\S]*LANDSAT/LC0|LANDSAT/LC0[\s\S]*LANDSAT/L[ET]0", r"(?i)harmoni|roy|0\.0003|etmToOli", "Landsat 5/7 and 8/9 are mixed: rename bands to common names and harmonise the reflectance before a trend."),
    (r"\bST_B(?:10|6)\b|lwir", r"273\.15", "Landsat surface temperature is in kelvin: subtract 273.15 before labelling it Celsius. It is skin temperature at about 10:30, not air temperature."),
    (r"COPERNICUS/S1_GRD|sentinel-1", r"focal|speckle|\blee\b|refined|boxcar|uniform_filter|smooth", "No speckle reduction is visible: smooth or average before thresholding radar."),
    (r"(?i)flood", r"(?i)slope|surface.?water|occurrence|permanent", "Flood map: remove permanent water, slopes over 5 degrees and tiny patches."),
    (r"\breproject\w*\(|\bResampling\b|\.resample\(", r"(?i)nearest|\bmode\b", "Is any resampled layer a class map? Classes need nearest or mode, never bilinear."),
    (r"(?i)hillshade|slope|np\.gradient", r"to_crs|reproject|setDefaultProjection|ee\.Terrain|crs", "Slope needs a projected grid with height and pixel size in the same unit."),
    (r"(?i)(?:precip|rain|runoff|evapo|radiation|\btp\b)[\s\S]*\.sum\(\s*(?:\)|['\"]\w*time|dim|axis)|resample\([^\n]*\.sum\(", r"(?i)chirps|gridmet|_aggr\b|_hourly\b|0\.5\b|3600|10800|86400|\.diff\(|IMERG|ERA5_LAND/HOURLY",
     "Rain, runoff, evaporation or radiation is added over time: is each step an amount, a rate (multiply by the length of the step) or a running total (take differences first)?"),
    (r"(?i)(?:popul|worldpop|ghs_?pop|landscan|hrsl)[\s\S]*(?:reproject|resampl|coarsen|zoom\()", r"Resampling\.sum|Reducer\.sum\(\)[\s\S]*reproject|r=sum",
     "People are counts per pixel: on another pixel size they must be summed, not averaged or copied. Compare the total before and after."),
    (r"torch|keras|tensorflow", r"(?i)\bstd\b|normali[sz]e", "Inputs are not normalised with the statistics the model was trained on."),
]


class Checker:
    def __init__(self, datasets, client, built="9999"):
        self.datasets, self.client, self.built = datasets, client, built
        self.found = []

    def review(self, code, lang):
        """Findings, plus what the script is and the points a reader has to settle."""
        found = self.run(code, lang)
        plain = self.code
        tasks = [t for t, pattern in TASKS.items() if re.search(pattern, plain, re.I)]
        looks = [text for has, lacks, text in LOOK if re.search(has, plain) and not re.search(lacks, plain)]
        if any("per pixel" in m for _, _, m in found):  # already said, with the line
            looks = [t for t in looks if not t.startswith("People are counts")]
        return {"findings": found, "tasks": tasks, "data": self.used, "look": looks}

    def add(self, level, pos, message):
        item = (self.code.count("\n", 0, pos) + 1, level, message)
        if item not in self.found:
            self.found.append(item)

    def each(self, pattern, level, message, flags=0):
        for m in re.finditer(pattern, self.code, flags):
            self.add(level, m.start(), message)

    def run(self, code, lang):
        self.found, self.lang, self.used = [], lang, []
        self.code = strip_comments(code, lang)
        self.constants = {m[1]: m[2] or m[3] for m in re.finditer(r"(?:^|[\s;])(\w+)\s*=\s*" + STRING, self.code)}
        if re.search(r"\bee\.[A-Z]|\bExport\.", self.code):
            self.earth_engine()
        if lang == "py":
            self.python()
            self.open_data()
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
            if "**" in args or not (":" in args or "=" in args):
                continue
            if not re.search(r"\b(scale|crsTransform|crs_transform)\b", args):
                self.add("WARN", m.start(), "Export.image without scale: the default is 1000 m per pixel.")
            if not re.search(r"\bregion\b", args):
                self.add("WARN", m.start(), "Export.image without region: it takes the map window, or the whole image. Pass region=.")

        landsat = any(re.match(r"LANDSAT/L\w+/C02/T\d_L2", d) for d in used)
        s2 = any(d.startswith("COPERNICUS/S2") and "CLOUD" not in d for d in used)
        self.added_up()
        if landsat and re.search(r"\bS[RT]_B", code) and not re.search(r"0?\.0000275|2\.75e-0?5|0?\.00341802|scale_and_offset|scaleAndOffset", code):
            self.add("WARN", re.search(r"\bS[RT]_B", code).start(), "Landsat C2 L2 bands are used without scale and offset: SR = DN*0.0000275 - 0.2, ST(K) = DN*0.00341802 + 149. Because of the offset, even ratios such as NDVI are wrong on raw DN.")
        evi = re.search(r"\b7\.5\s*\*|\*\s*7\.5\b", code)
        if evi and (s2 or landsat) and not re.search(r"10000|1e4|0\.0001|0\.0000275|2\.75e-0?5|scale_and_offset", code):
            self.add("WARN", evi.start(), "EVI needs reflectance in 0-1. Divide Sentinel-2 by 10000, or apply the Landsat scale and offset, first.")
        optical = re.search(r"LANDSAT/L\w+/C02/T\d(?:_L2|_TOA)?['\"]|COPERNICUS/S2(?:_SR)?(?:_HARMONIZED)?['\"]", code)
        measured = re.search(r"\.(?:median|mean|reduce|reduceRegions?|classify|train|sample|sampleRegions|mosaic|qualityMosaic|linearFit)\s*\(|Export\.(?:image|table)", code)
        if optical and measured and not re.search(r"QA60|SCL|cs_cdf|['\"]cs['\"]|CLOUD_SCORE|CLOUD_PROB|mask_?s2|mask_?l\w*8|cloud_?mask|mask_?cloud|cloud_?free|remove_?cloud|QA_PIXEL|MSK_CLDPRB|probability|simpleComposite|simpleCloudScore|\w*cld\w*|prep\w*\)", code, re.I):
            self.add("WARN", optical.start(), "No cloud mask: filtering on scene cloud percentage still leaves clouds and shadows in the pixels. Sentinel-2: link GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED and keep cs_cdf >= 0.6. Landsat: QA_PIXEL bitwiseAnd(31).eq(0).")
        s1 = re.search(r"COPERNICUS/S1_GRD", code)
        if s1:
            missing = [w for w in ("instrumentMode", "transmitterReceiverPolarisation", "orbitProperties_pass") if w not in code]
            if missing:
                self.add("WARN", s1.start(), "Sentinel-1 GRD is not filtered on " + ", ".join(missing) + ": mixing modes, polarisations or look directions creates false change.")
        qa60 = re.search(r"\bQA60\b", code)
        if qa60:
            self.add("INFO", qa60.start(), "QA60 is masked out from 2022-01-25 to 2024-02-28. Prefer GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED (cs_cdf >= 0.6 is a usual start).")
        self.each(r"\bbestEffort\s*[=:]\s*[Tt]rue", "INFO", "bestEffort silently uses coarser pixels on a large area: set maxPixels=1e10 (and tileScale) for a figure you report.")
        self.each(r"\.map\(\s*(?:function\s*\(\w*\)\s*\{\s*return\s+|lambda\s+\w+\s*:\s*)\w+\.clip\(", "INFO", "clip() inside map() costs time for nothing: pass the region to the reducer or export, or clip the final image once.")
        for m in re.finditer(r"\.filterDate\s*\(", code):
            dates = self.dates(m)
            if len(dates) == 2 and dates[1].endswith("-12-31"):
                self.add("INFO", m.start(), f"filterDate leaves out its end date, so 31 December is missing: end at '{int(dates[1][:4]) + 1}-01-01'.")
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
        if base not in self.used:
            self.used.append(base)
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
            if step[1] == "filterDate":
                self.coverage(step.start() + step[0].index("."), base, row, self.dates(step))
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

    # Totals and counts: follow a dataset through its method calls and variables, down to the sum
    def paths(self, start, i, steps=(), seen=frozenset()):
        """Each chain of (method, arguments, position) applied to the value that ends at i, through the variables it is stored in."""
        code = self.code
        while True:
            step = re.compile(r"[\s\\]*\.(\w+)\s*\(").match(code, i)
            if step:
                args, i = call_args(code, step.end() - 1)
                steps += ((step[1], args, step.start(1)),)
                continue
            wrap = re.search(r"(?:\bee\.(?:Image|ImageCollection)|(?<![\w\s)\]]))\s*\(\s*$", code[:start])
            close = re.compile(r"\s*,?\s*\)").match(code, i)
            if not (wrap and close):
                break
            start, i = wrap.start(), close.end()
        yield steps
        name = re.search(r"(?:^|[\n;]|\b(?:var|let|const)\s)[ \t]*(\w+)\s*=\s*$", code[:start])
        if not name or name[1] in seen or len(seen) > 7 or re.match(r"\s*,", code[i:i + 20]) and not re.search(r"\b(?:var|let|const)\s[^\n]*$", code[:start]):
            return
        v = re.escape(name[1])
        made = re.findall(rf"(?:^|[\n;]|\b(?:var|let|const)\s)[ \t]*{v}\s*=(?!=)\s*\(?\s*(\w+)", code)
        if sum(m != name[1] for m in made) > 1 or re.search(rf"(?:function\s*\w*|\bdef\s+\w+)\s*\([^)]*\b{v}\b|\blambda\b[^:\n]*\b{v}\b|\b{v}\s*\)?\s*=>|\bfor\s+{v}\b", code):
            return  # one name for several things
        for use in re.finditer(rf"(?<![\w.'\"]){v}\b(?!\s*=[^=]|['\"])", code):
            if use.start() > start:
                yield from self.paths(use.start(), use.end(), steps, seen | {name[1]})

    def number(self, text):
        text = text.strip()
        found = re.fullmatch(r"\d+\.?\d*(?:e\d+)?", text) or re.search(rf"(?:^|[\s;,]){re.escape(text)}\s*=\s*(\d+\.?\d*(?:e\d+)?)\s*(?:[;,\n]|$)", self.code) if text else None
        return float(found[found.lastindex or 0]) if found else None

    def added_up(self):
        code, data = self.code, self.datasets
        for m in re.finditer(r"\bee\.(ImageCollection|Image)(?:\.load)?\(\s*" + STRING, code):
            name = m[2] or m[3]
            base = name if name in data else next((name[:i] for i in range(len(name) - 1, 0, -1) if name[i] == "/" and name[:i] in data), None)
            if not base:
                continue
            row = data[base]
            units = {b["n"]: b.get("u") or "" for b in row.get("b", []) if b.get("n")}
            running = {b for b in units if b + "_hourly" in units}
            rate = {b for b, u in units.items() if RATE.match(u)}
            step = next(((f, done) for pattern, f, done in STEPS if re.match(pattern, base)), None)
            counts, density = COUNTS.match(base), "ensity" in base and base.startswith("CIESIN")
            if not (running or rate and step or counts or density):
                continue
            _, end = call_args(code, code.index("(", m.start()))
            for steps in self.paths(m.start(), end):
                if m[1] == "ImageCollection" and (running or rate and step):
                    self.over_time(base, steps, running, rate, step)
                if counts or density:
                    self.over_space(base, steps, row.get("gsd"), density)

    def over_time(self, base, steps, running, rate, step):
        for n, (method, args, pos) in enumerate(steps):
            total = method == "sum" and not args.strip() or method == "reduce" and "Reducer.sum(" in args
            if total or method == "mean" and not args.strip():
                break
            if method in ("first", "median", "mosaic", "max", "min", "map", "reduce", "toList", "iterate"):
                return
        else:
            return
        chosen = {s[0] or s[1] for k, a, _ in steps if k == "select" for s in re.findall(STRING, a)}
        if chosen & running and "hour" not in " ".join(a for _, a, _ in steps[:n]):
            band = sorted(chosen & running)[0]
            self.add("WARN", pos, f"{base} '{band}' is a running total since 00 UTC, so {'adding' if total else 'averaging'} the hours counts the same amount again and again (about 12 times for steady rain). Use '{band}_hourly', or ECMWF/ERA5_LAND/DAILY_AGGR.")
        elif total and step and chosen & rate and not re.search(step[1], self.code):
            band = sorted(chosen & rate)[0]
            self.add("WARN", pos, f"{base} '{band}' is a rate, not an amount: before or after adding the images, multiply by {step[0]}.")

    def over_space(self, base, steps, size, density):
        names = [k for k, _, _ in steps]
        if {"gt", "gte", "lt", "lte", "eq", "neq"} & set(names) or any("pixelArea" in a or "Reducer.sum" in a and k == "reduceResolution" for k, a, _ in steps):
            return
        for method, args, pos in steps:
            if method == "reproject" or method in ("reduceRegion", "reduceRegions") and "Reducer.sum(" in args:
                if density:
                    if method != "reproject" and "multiply" not in names:
                        self.add("WARN", pos, f"{base} holds people per square km, so adding its pixels is not a number of people. Multiply by ee.Image.pixelArea().divide(1e6) first, or use the count dataset.")
                    continue
                scale = re.search(r"\bscale['\"]?\s*[:=]\s*([\w.]+)", args)
                scale = self.number(scale[1]) if scale else None
                if scale and size and not size / 1.5 < scale < size * 1.5:
                    wrong = f"about {(scale / size) ** 2:.0f} times too low" if scale > size else f"about {(size / scale) ** 2:.0f} times too high"
                    self.add("WARN", pos, f"{base} holds a count per pixel of about {size:g} m. At scale {scale:g} the counts are {'averaged' if scale > size else 'copied'}, not added, so the total is {wrong}. Use the dataset's own scale.")
                    return

    def dates(self, m):
        """The dates in filterDate(...), when they are written out or held in a constant."""
        parts = [a.split("=")[-1].strip() for a in split_args(call_args(self.code, m.end() - 1)[0])]
        parts = [p.strip("'\"") if p[:1] in "'\"" else self.constants.get(p, "") for p in parts]
        return [p for p in parts if re.match(r"\d{4}-\d\d-\d\d", p)]

    def coverage(self, pos, base, row, dates):
        if len(dates) != 2 or not row.get("from"):
            return
        first, last = row["from"][:10], (row.get("to") or "9999")[:10]
        ended = last[:7] < f"{int(self.built[:4]) - 1}{self.built[4:7]}"  # a series still being updated has a recent end in the snapshot
        if dates[1] <= first or (ended and dates[0] > last):
            self.add("ERROR", pos, f"{base} has nothing in {dates[0]} to {dates[1]}: it covers {first} to {last}. The collection will be empty.")
        elif dates[0] < first:
            self.add("WARN", pos, f"{base} starts on {first}, later than the start date {dates[0]}: the first part of the period is empty.")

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
        for m in re.finditer(r"^[ \t]*(?!return\b|yield\b)[\w.\[\]'\"]+\.(to_crs|set_crs|make_valid|reproject|reproject_match)\(", code, re.M):
            args, end = call_args(code, m.end() - 1)
            before = strip_strings(code[:m.start()])
            closed = all(before.count(a) <= before.count(b) for a, b in ("()", "[]", "{}"))
            if closed and "inplace" not in args and re.match(r"[ \t]*(\n|;|$)", code[end:]) and not re.search(r"[=\\]\s*$", code[:m.start()]) and "ee." not in m[0]:
                self.add("WARN", m.start() + len(m[0]) - len(m[0].lstrip()), f"{m[1]}() returns a new object and the result is thrown away here: assign it back.")
        self.each(r"points_from_xy\(\s*[^,()]*\blat\w*[^,()]*,\s*[^,()]*\b(?:lon|lng)|\bPoint\(\s*\[?\s*[^,()]*\blat\w*[^,()]*,\s*[^,()]*\b(?:lon|lng)", "ERROR", "Coordinates are given as (lat, lon): the order here is x, y, so longitude comes first.", re.I)
        raster = imports("rasterio") or imports("rioxarray") or imports("osgeo")
        vector = gpd and re.search(r"read_file|read_parquet", code)
        meet = re.search(r"\b(?:rasterio\.)?mask\.mask\(|\.rio\.clip\(|(?<!geemap\.)\bzonal_stats\(|\bexact_extract\(|\brasterize\(", code)
        if vector and meet and not re.search(r"to_crs|\.crs\b", code):
            self.add("WARN", meet.start(), "A raster and a vector are combined but their CRS is never compared. If they differ the result is empty or misplaced: gdf = gdf.to_crs(src.crs) first.")
        for m in re.finditer(r"\brasterize\s*\(", code):
            args = call_args(code, m.end() - 1)[0]
            if raster and args and "transform" not in args and "**" not in args and len(split_args(args)) < 5:
                self.add("WARN", m.start(), "rasterize() without transform=: shapes are read as pixel positions, so the result is empty or wrong.")
        if imports("rasterio"):
            for m in re.finditer(r"\brasterio\.open\s*\(", code):
                args = call_args(code, m.end() - 1)[0]
                if re.search(r"^[^,]+,\s*(?:mode\s*=\s*)?['\"]w['\"]", args) and "**" not in args:
                    gone = [k for k in ("crs", "transform") if not re.search(rf"\b{k}\s*=", args)]
                    if gone:
                        self.add("WARN", m.start(), f"The output is written without {' and '.join(gone)}, so it has no place on the map.")
        if gpd:
            self.each(r"\.iterrows\(\)", "INFO", "Looping over rows is slow: use a vectorised method, or sjoin / sjoin_nearest, which have a spatial index.")
        seeded = re.search(r"random_state|\bseed\b|manual_seed|default_rng\(\s*\d", code)
        draw = re.search(r"train_test_split\(|RandomForest\w*\(|np\.random\.|KFold\(", code)
        if (gpd or raster) and draw and not seeded:
            self.add("INFO", draw.start(), "Random steps have no seed, so the result changes at each run: set random_state.")
        if raster:
            for m in re.finditer(r"\(\s*(\w+)\s*-\s*(\w+)\s*\)\s*/\s*\(\s*\1\s*\+\s*\2\b", code):
                if not re.search(r"astype|float|masked\s*=\s*True|np\.divide", re.sub(r"(?<!as)\bdtype\s*=\s*(?:['\"]\w+['\"]|(?:np\.|rasterio\.)?float\d*)", "", code)):
                    self.add("WARN", m.start(), "Index computed on integer arrays: unsigned values wrap around when the difference is negative. Cast with .astype('float32') first.")
        if imports("rasterio"):
            read = re.search(r"\.read\(", code)
            if read and re.search(r"\.(mean|std|min|max|sum|percentile)\(|np\.(mean|std|min|max|sum|percentile)\(", code) and not re.search(r"nodata|masked|nanmean|nan(min|max|std|sum|percentile)|read_masks|dataset_mask", code):
                self.add("WARN", read.start(), "Statistics on read() output with no nodata handling: use src.read(masked=True).")
        if (gpd or raster) and re.search(r"train_test_split|\bKFold\(", code) and not re.search(r"GroupKFold|GroupShuffleSplit|groups\s*=", code):
            self.add("INFO", re.search(r"train_test_split|\bKFold\(", code).start(), "A random split on spatial samples inflates accuracy. Use GroupKFold on spatial blocks and report both scores.")

        if not re.search(r"\bee\.[A-Z]", code):
            self.python_totals()
        if raster or imports("xarray"):
            self.population()

    def python_totals(self):
        code = self.code
        added = re.search(r"\.(?:resample|groupby)\([^\n]*\)[^\n]*\.sum\(|\.sum\([^()\n]*(?:time|axis\s*=\s*0)[^()\n]*\)", code)
        flux = re.search(r"['\"](?:tp|ssrd|strd|ssr|str|ro|sro|ssro|e|pev|sf|smlt)['\"]|\.tp\b|total_precipitation(?!_hourly)|total_evaporation|runoff|solar_radiation", code)
        if not added:
            return
        days = r"days_?in_?month|monthrange|\*\s*30\b|30\.4"
        if flux and re.search(r"era5", code, re.I) and re.search(r"monthly[-_](?:means|averaged)", code):
            if not re.search(days, code):
                self.add("WARN", added.start(), "ERA5 monthly means give rain, runoff and radiation per day, not per month: multiply each month by its number of days before adding.")
        elif flux and re.search(r"era5[-_]?land(?![\w-]*(?:daily|timeseries))", code, re.I):
            only_midnight = re.search(r"['\"]00:00['\"]", code) and not re.search(r"['\"]0?1:00['\"]|:02d|:00['\"]\s*for\b", code)
            if not only_midnight and not re.search(r"\.diff\(|\bhour\s*==|\.shift\(|de_?accum|at_time\(|T00\b|\btime\(0", code, re.I):
                self.add("WARN", added.start(), "ERA5-Land rain, runoff and radiation are running totals since 00 UTC: adding the hours counts the same amount again and again. Take the 00 UTC value (the total of the day before), or differences between hours.")
        for pattern, factor, done in (
            (r"3IMERGHH|3B-HHR", "0.5, because the files are half an hour apart (mm/hr)", STEPS[0][2]),
            (r"3IMERGM\b|3B-MO", "the hours in its month (mm/hr)", r"\b24\b|\b7[0-4]\d\b"),
            (r"GLDAS_\w+_3H\b", "10800 seconds, because the files are 3 hours apart (kg/m2/s)", SECONDS),
        ):
            if re.search(pattern, code) and not re.search(done, code):
                self.add("WARN", added.start(), f"These files hold a rate, not an amount: multiply each step by {factor}.")

    def population(self):
        """A raster of counts that is put on another grid without a sum."""
        code = self.code
        files = {k for k, v in self.constants.items() if POP_FILE.search(v) and "ensity" not in v}
        held = set()
        for m in re.finditer(r"(?:^|\n)[ \t]*(?:with\s+)?(?:(\w+)\s*=\s*)?[\w.]*(?:open_rasterio|rasterio\.open|open_dataset|open_dataarray|open_mfdataset)\s*\(", code):
            args, end = call_args(code, m.end() - 1)
            text = " ".join(a or b for a, b in re.findall(STRING, args))
            if POP_FILE.search(text) and "ensity" not in text or files & set(re.findall(r"\w+", strip_strings(args))):
                alias = re.compile(r"[^\n]*?\)?\s+as\s+(\w+)").match(code, end)
                held |= {n for n in (m[1], alias and alias[1]) if n}
        for _ in range(3):
            held |= {n for v in held for n in re.findall(rf"(?:^|\n)[ \t]*(\w+)\s*=\s*{v}\b\s*[.\[](?!rio\.(?:crs|bounds|transform|nodata)|crs|bounds|transform|meta|profile|shape|nodata|res\b)", code)}
        if not held or re.search(r"\.sum\([^()]*\)\s*/\s*[\w.]+\.sum\(", code):
            return
        v = "(?:" + "|".join(map(re.escape, held)) + r")\b"
        for m in re.finditer(rf"\b{v}(?:\.(?!rio\b)\w+(?:\([^()\n]*\))?|\[[^\]\n]*\])*\.(?:rio\.(?:reproject|reproject_match)|interp|interp_like|read)\(|\b(?:reproject|WarpedVRT)\((?=\s*(?:source\s*=\s*)?(?:rasterio\.band\(\s*)?{v})|\b{v}(?:\.\w+\([^()\n]*\))*\.coarsen\([^\n]*\)\.mean\(", code):
            args = call_args(code, m.end() - 1)[0]
            if m[0].endswith(".read(") and "out_shape" not in args or "Resampling.sum" in args or re.search(r"resampling\s*=\s*(?!Resampling|rasterio|\d)\w", args) and "Resampling.sum" in code:
                continue
            self.add("WARN", m.start(), "This raster holds people per pixel. On another pixel size the values are averaged or copied, so the total changes: use resampling=Resampling.sum (or coarsen().sum()), then compare the totals.")

    # Data read from open catalogues (STAC)
    def open_data(self):
        code = self.code
        earth_search, planetary = "earth-search.aws.element84.com" in code, "planetarycomputer.microsoft.com" in code
        s2 = re.search(r"['\"]sentinel-2-(c1-)?l2a['\"]", code)
        landsat = re.search(r"['\"]landsat-c2-l2['\"]", code)
        reads = re.search(r"odc\.stac|stackstac|rasterio|rioxarray|open_rasterio|\.load\(", code)
        if not (s2 or landsat or planetary) or not reads:
            return
        if s2:
            offset = re.search(r"-\s*0?\.1\b|-\s*1000\b|offset|BOA_ADD|harmoni[sz]e", code, re.I)
            if s2[1] and not offset:
                self.add("WARN", s2.start(), "sentinel-2-c1-l2a needs its offset at every date: reflectance = DN * 0.0001 - 0.1. Without it NDVI and other ratios come out too low.")
            elif not s2[1] and earth_search and offset and "boa_offset_applied" not in code:
                self.add("WARN", s2.start(), "Earth Search 'sentinel-2-l2a' lists offset -0.1 on every item, but most pixels already include it. Subtract 0.1 only where item.properties['earthsearch:boa_offset_applied'] is false, or use 'sentinel-2-c1-l2a', where it always applies.")
            elif not s2[1] and not earth_search and not offset:
                self.add("WARN", s2.start(), "Sentinel-2 from processing baseline 04.00 (25 January 2022) carries an offset: reflectance = DN * 0.0001 - 0.1. Without it, dates before and after cannot be compared and ratios are wrong.")
        if landsat and not re.search(r"0?\.0000275|2\.75e-0?5|0?\.00341802|raster:bands|\bscale\b.*\boffset\b", code, re.S):
            self.add("WARN", landsat.start(), "Landsat Collection 2 Level 2 needs scale and offset: SR = DN * 0.0000275 - 0.2, ST in kelvin = DN * 0.00341802 + 149. Ratios are wrong without them.")
        if (s2 or landsat) and not re.search(r"\bscl\b|qa_pixel|fmask|cloud_?mask|mask_?cloud|s2cloudless|cloudless|omnicloud", code, re.I):
            self.add("WARN", (s2 or landsat).start(), "No cloud mask: a low eo:cloud_cover still leaves clouds and shadows. Keep scl in (4, 5, 6, 7) for Sentinel-2, or qa_pixel & 31 == 0 for Landsat.")
        web = re.search(r"crs\s*=\s*['\"]?(?:EPSG:)?3857", code, re.I)
        if web and re.search(r"\barea|hectare|_ha\b|km2|sq_?km|/\s*(?:1e4|10000|1e6)\b", code, re.I):
            self.add("WARN", web.start(), "Area is measured on an EPSG:3857 grid, whose pixels are not their stated size: areas come out 1/cos(latitude)^2 too large. Load in the local UTM zone.")
        if planetary and not re.search(r"planetary_computer|/sas/v1/|sign_inplace", code):
            self.add("WARN", code.index("planetarycomputer.microsoft.com"), "Planetary Computer files need signed links, free and without an account: Client.open(url, modifier=planetary_computer.sign_inplace).")
        if earth_search:
            self.each(r"['\"](?:landsat-c2-l2|sentinel-1-grd)['\"]", "WARN", "Reading this collection through Earth Search is billed to your AWS account (requester pays). The same data is free from Planetary Computer.")
