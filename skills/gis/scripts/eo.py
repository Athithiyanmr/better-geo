"""Open satellite data on a common grid, with no account and no Earth Engine.

Reads only the pixels of the area asked for, straight from cloud-optimised files:
  Sentinel-2 L2A          Earth Search (AWS)                Landsat 8/9 C2 L2, Sentinel-1 GRD   Planetary Computer
  ESA WorldCover 2021     AWS                               Copernicus DEM 30 m                 AWS
  JRC surface water       Google Cloud Storage              AlphaEarth embeddings 2017-2025     Source Cooperative (AWS)

Searching needs only the standard library. Reading needs numpy and rasterio. Example:
  from eo import Grid, s2_scenes, read_s2
  grid = Grid.around(79.81, 12.00, km=10, res=20)
  days = s2_scenes(grid.bbox, "2024-01-01", "2024-03-31", cloud=20)
  bands, clear = read_s2(days[0], grid, ["red", "nir"])      # reflectance 0-1, and a clear-sky mask
"""
import concurrent.futures
import datetime
import json
import math
import os
import pathlib
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import warnings

EARTH_SEARCH = "https://earth-search.aws.element84.com/v1"
PLANETARY = "https://planetarycomputer.microsoft.com/api/stac/v1"
PLANETARY_TOKEN = "https://planetarycomputer.microsoft.com/api/sas/v1/token/"
AEF = "https://s3.us-west-2.amazonaws.com/us-west-2.opendata.source.coop/tge-labs/aef/v1/annual/"
AGENT = {"User-Agent": "better-geo-plugin"}
THREADS = 12

CREDITS = {
    "s2": "Contains modified Copernicus Sentinel-2 data, read from Earth Search on AWS",
    "s1": "Contains modified Copernicus Sentinel-1 data, read from Microsoft Planetary Computer",
    "landsat": "Landsat Collection 2 Level-2, U.S. Geological Survey, read from Microsoft Planetary Computer",
    "worldcover": "ESA WorldCover 10 m 2021 v200, CC-BY 4.0",
    "dem": "Copernicus DEM GLO-30, (c) DLR e.V. 2010-2014 and (c) Airbus Defence and Space GmbH 2014-2018",
    "water": "JRC Global Surface Water 1984-2021, Pekel et al. 2016, doi:10.1038/nature20584",
    "aef": "The AlphaEarth Foundations Satellite Embedding dataset is produced by Google and Google DeepMind. (CC-BY 4.0)",
}


class Unavailable(RuntimeError):
    """A service could not be reached, or has nothing for this area."""


# ------------------------------------------------------------------- searching
def fetch(url, body=None, tries=4, timeout=60):
    data = json.dumps(body).encode() if body is not None else None
    headers = dict(AGENT, **({"Content-Type": "application/json"} if data else {}))
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data, headers), timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code not in (408, 429, 500, 502, 503, 504) or attempt == tries - 1:
                raise Unavailable(f"{urllib.parse.urlsplit(url).netloc} answered {e.code}: {e.read()[:200].decode('utf-8', 'replace')}") from None
        except OSError as e:
            if attempt == tries - 1 or "403" in str(e):  # a proxy that says no will not change its mind
                raise Unavailable(f"cannot reach {urllib.parse.urlsplit(url).netloc}: {getattr(e, 'reason', e)}") from None
        time.sleep(2 ** attempt)


def stac(api, collection, bbox, start, end, query=None, limit=2000):
    """All items that match, oldest first. Follows result pages."""
    body = {"collections": [collection], "bbox": list(bbox), "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z", "limit": 200}
    if query:
        body["query"] = query
    url, items = api + "/search", []
    while url and len(items) < limit:
        page = json.loads(fetch(url, body))
        items += page["features"]
        following = next((x for x in page.get("links", []) if x["rel"] == "next"), None)
        if not page["features"] or not following:
            break
        url = following["href"]
        body = {**body, **following["body"]} if following.get("body") else (None if following.get("method", "GET") == "GET" else body)
    unique = {i["id"]: i for i in items}
    return sorted(unique.values(), key=lambda i: i["properties"]["datetime"])


def months(text):
    """'3-5' or '11-2' or '6,7,8' to a set of month numbers."""
    if not text:
        return set(range(1, 13))
    out = set()
    for part in str(text).split(","):
        a, _, b = part.partition("-")
        a, b = int(a), int(b or a)
        if not (1 <= a <= 12 and 1 <= b <= 12):
            raise ValueError(f"months must be 1-12, got '{text}'")
        out |= set(range(a, b + 1)) if a <= b else set(range(a, 13)) | set(range(1, b + 1))
    return out


def by_pass(items, bbox, key):
    """Group items of one satellite pass, and note how much of the area each pass covers (box estimate)."""
    groups = {}
    for i in items:
        groups.setdefault(key(i), []).append(i)
    out = []
    for name, members in sorted(groups.items()):
        cells = [(bbox[0] + (bbox[2] - bbox[0]) * (x + .5) / 12, bbox[1] + (bbox[3] - bbox[1]) * (y + .5) / 12) for x in range(12) for y in range(12)]
        covered = sum(any(inside(p, m.get("geometry")) for m in members) for p in cells) / len(cells)
        cloud = [m["properties"].get("eo:cloud_cover") for m in members]
        cloud = [c for c in cloud if c is not None]
        out.append({"date": members[0]["properties"]["datetime"][:10], "key": name, "items": members, "covers": covered,
                    "cloud": sum(cloud) / len(cloud) if cloud else None})
    return [g for g in out if g["covers"] > 0]


def inside(point, geometry):
    if not geometry:
        return True
    polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
    x, y = point
    for rings in polygons:
        ring, odd = rings[0], False
        for (x1, y1), (x2, y2) in zip((p[:2] for p in ring), (p[:2] for p in ring[1:])):
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                odd = not odd
        if odd:
            return True
    return False


def in_months(items, wanted):
    return [i for i in items if int(i["properties"]["datetime"][5:7]) in wanted]


def s2_scenes(bbox, start, end, cloud=40, month=None, covers=0.0):
    """Sentinel-2 L2A, one entry per day and orbit."""
    items = in_months(stac(EARTH_SEARCH, "sentinel-2-l2a", bbox, start, end, {"eo:cloud_cover": {"lt": cloud}}), months(month))
    newest = {}  # a scene that was processed twice appears twice: keep the later processing
    for i in items:
        p = i["properties"]
        k = (p["datetime"][:10], p.get("grid:code") or i["id"].split("_")[1], p.get("platform"))
        rank = (float(p.get("s2:processing_baseline") or 0), i["id"])
        if k not in newest or rank > newest[k][0]:
            newest[k] = (rank, i)
    items = [i for _, i in newest.values()]
    return [g for g in by_pass(items, bbox, lambda i: i["properties"]["datetime"][:10]) if g["covers"] >= covers]


def landsat_scenes(bbox, start, end, cloud=40, month=None, covers=0.0, platforms=("landsat-8", "landsat-9")):
    """Landsat Collection 2 Level-2, Tier 1, one entry per overpass (date and path)."""
    query = {"eo:cloud_cover": {"lt": cloud}, "platform": {"in": list(platforms)}, "landsat:collection_category": {"eq": "T1"}}
    items = in_months(stac(PLANETARY, "landsat-c2-l2", bbox, start, end, query), months(month))
    key = lambda i: i["properties"]["datetime"][:10] + " path " + str(i["properties"].get("landsat:wrs_path"))
    return [g for g in by_pass(items, bbox, key) if g["covers"] >= covers]


def s1_scenes(bbox, start, end, month=None, covers=0.0):
    """Sentinel-1 GRD (IW, VV+VH), one entry per pass. Compare only passes with the same 'orbit'."""
    items = in_months(stac(PLANETARY, "sentinel-1-grd", bbox, start, end, {"sar:instrument_mode": {"eq": "IW"}}), months(month))
    items = [i for i in items if "vv" in i["assets"]]
    orbit = lambda i: f"{i['properties']['sat:relative_orbit']} {i['properties']['sat:orbit_state']}"
    passes = by_pass(items, bbox, lambda i: i["properties"]["datetime"][:10] + " orbit " + orbit(i))
    for p in passes:
        p["orbit"] = orbit(p["items"][0])
    return [g for g in passes if g["covers"] >= covers]


_tokens = {}


def signed(href, collection):
    """Planetary Computer files need a short-lived key, which anyone can fetch without an account."""
    token, until = _tokens.get(collection, ("", 0))
    if time.time() > until - 300:
        answer = json.loads(fetch(PLANETARY_TOKEN + collection))
        expiry = datetime.datetime.fromisoformat(answer["msft:expiry"].replace("Z", "+00:00")).timestamp()
        token, until = _tokens[collection] = (answer["token"], expiry)
    return href + "?" + token


# --------------------------------------------------------------------- reading
def gdal_env():
    import rasterio
    return rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MULTIRANGE="YES", GDAL_HTTP_MERGE_CONSECUTIVE_RANGES="YES",
                        VSI_CACHE=True, GDAL_HTTP_MAX_RETRY=5, GDAL_HTTP_RETRY_DELAY=1, GDAL_HTTP_TIMEOUT=60, AWS_NO_SIGN_REQUEST="YES",
                        GDAL_HTTP_USERAGENT=AGENT["User-Agent"], GDAL_CACHEMAX=512)


class Grid:
    """A north-up pixel grid in the local UTM zone, snapped to whole pixels."""

    def __init__(self, bbox, res):
        from rasterio.transform import from_origin
        from rasterio.warp import transform_bounds
        w, s, e, n = bbox
        if not (-180 <= w < e <= 180 and -80 <= s < n <= 84):
            raise ValueError("the box must be W S E N in degrees, with W < E and S < N")
        zone = min(int(((w + e) / 2 + 180) // 6) + 1, 60)
        self.bbox, self.res = [w, s, e, n], res
        self.crs = f"EPSG:{(32600 if (s + n) / 2 >= 0 else 32700) + zone}"
        x0, y0, x1, y1 = transform_bounds("EPSG:4326", self.crs, w, s, e, n)
        step = max(res, 10)
        x0, y0, x1, y1 = (math.floor(x0 / step) * step, math.floor(y0 / step) * step, math.ceil(x1 / step) * step, math.ceil(y1 / step) * step)
        self.transform = from_origin(x0, y1, res, res)
        self.shape = (int(round((y1 - y0) / res)), int(round((x1 - x0) / res)))
        self.mask = None  # True inside the study area, when a polygon was given
        self.ground = None  # elevation, kept once read

    @classmethod
    def around(cls, lon, lat, km, res):
        dy = km / 2 / 111.0
        dx = dy / math.cos(math.radians(lat))
        return cls([lon - dx, lat - dy, lon + dx, lat + dy], res)

    @classmethod
    def from_file(cls, path, res):
        try:
            import geopandas
        except ImportError:
            raise SystemExit("--aoi needs geopandas: pip install geopandas") from None
        from rasterio.features import geometry_mask
        shape = geopandas.read_file(path)
        if shape.crs is None:
            raise SystemExit(f"{path} has no coordinate system: set it first")
        grid = cls([float(v) for v in shape.to_crs(4326).total_bounds], res)
        grid.mask = geometry_mask(shape.to_crs(grid.crs).geometry, grid.shape, grid.transform, invert=True)
        return grid

    @property
    def pixel_ha(self):
        return self.res ** 2 / 1e4

    def xy(self, lon, lat):
        """Row and column of a point, or None outside the grid."""
        from rasterio.warp import transform
        (x,), (y,) = transform("EPSG:4326", self.crs, [lon], [lat])
        col, row = ~self.transform * (x, y)
        row, col = int(row), int(col)
        return (row, col) if 0 <= row < self.shape[0] and 0 <= col < self.shape[1] else None

    def describe(self):
        return f"{self.shape[1] * self.res / 1000:.0f} x {self.shape[0] * self.res / 1000:.0f} km at {self.res:g} m, {self.crs}"


def read(href, grid, resampling="nearest", band=1, nodata=None):
    """One file onto the grid. Returns the array; pixels outside the file hold `nodata`."""
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.vrt import WarpedVRT
    path = href if "://" not in href or href.startswith("/vsi") else "/vsicurl/" + href
    last = None
    for attempt in range(3):
        try:
            with gdal_env(), rasterio.open(path) as probe:
                src_res = probe.res[0] * (111_320 if probe.crs and probe.crs.is_geographic else 1)
                smooth = resampling not in ("nearest", "mode")  # overviews of a class or bit layer may be averages, which mean nothing
                usable = [i for i, f in enumerate(probe.overviews(1)) if smooth and f * src_res <= grid.res * 1.01]
                options = {"overview_level": usable[-1]} if usable else {}
                with rasterio.open(path, **options) as src:
                    nodata = src.nodata if nodata is None else nodata
                    with WarpedVRT(src, crs=grid.crs, transform=grid.transform, width=grid.shape[1], height=grid.shape[0], src_nodata=nodata,
                                   nodata=nodata, resampling=Resampling[resampling], warp_mem_limit=256) as vrt:
                        return vrt.read(band)
        except rasterio.errors.RasterioError as e:
            last = e
            if "404" in str(e) or "does not exist" in str(e):
                break
            time.sleep(1 + attempt)
    raise Unavailable(f"could not read {path.split('?')[0].replace('/vsicurl/', '')}: {last}")


def parallel(jobs, threads=THREADS):
    """Run zero-argument functions together, results in order."""
    with concurrent.futures.ThreadPoolExecutor(threads) as pool:
        return [f.result() for f in [pool.submit(j) for j in jobs]]


def s2_offset(item):
    """Reflectance offset still to be added. Earth Search lists -0.1 on every asset, also where the pixels already include it."""
    p = item["properties"]
    if item.get("collection") == "sentinel-2-c1-l2a":
        return -0.1
    if float(p.get("s2:processing_baseline") or 0) < 4 or p.get("earthsearch:boa_offset_applied"):
        return 0.0
    return -0.1


def read_s2(day, grid, bands, clear_classes=(4, 5, 6, 7, 11)):
    """Reflectance (0-1, NaN where missing) for each band, and a clear-sky mask from the scene classification."""
    import numpy as np
    out = {b: np.full(grid.shape, np.nan, "float32") for b in bands}
    scl = np.zeros(grid.shape, "uint8")
    for item in day["items"]:
        add, assets = s2_offset(item), item["assets"]
        got = [read(assets["scl"]["href"], grid, "nearest", nodata=0)]
        got += [read(assets[b]["href"], grid, "bilinear" if grid.res <= 20 else "average", nodata=0) for b in bands]
        fill = (scl == 0) & (got[0] > 0)
        scl[fill] = got[0][fill]
        for b, arr in zip(bands, got[1:]):
            use = fill & (arr > 0)
            out[b][use] = np.clip(arr[use] * 0.0001 + add, 0.0001, 1.5)
    clear = np.isin(scl, clear_classes)
    from scipy.ndimage import binary_dilation
    clouds = np.isin(scl, (3, 8, 9))
    return out, clear & ~binary_dilation(clouds, iterations=max(1, round(60 / grid.res)))


def read_landsat(scene, grid, bands=("lwir11",)):
    """Collection 2 Level-2 in physical units (reflectance; kelvin for lwir11) and a clear-sky mask."""
    import numpy as np
    out = {b: np.full(grid.shape, np.nan, "float32") for b in bands}
    clear = np.zeros(grid.shape, bool)
    for item in scene["items"]:
        link = lambda name: signed(item["assets"][name]["href"], "landsat-c2-l2")
        qa = read(link("qa_pixel"), grid, "nearest", nodata=1)
        good = (qa & 0b11111) == 0  # fill, dilated cloud, cirrus, cloud, cloud shadow
        clear |= good
        for b in bands:
            raw = read(link(b), grid, "bilinear" if grid.res <= 30 else "average", nodata=0)
            scale, offset = (0.00341802, 149.0) if b.startswith("lwir") else (0.0000275, -0.2)
            use = (raw > 0) & np.isnan(out[b])
            out[b][use] = raw[use] * scale + offset
    return out, clear


def s1_calibration(url):
    """Interpolators over (line, pixel) for the sigma-nought factor and the incidence angle, from a scene's calibration file."""
    import numpy as np
    import xml.etree.ElementTree as ET
    from scipy.interpolate import RegularGridInterpolator
    vectors = ET.fromstring(fetch(url)).findall(".//calibrationVector")
    numbers = lambda v, name: np.array(v.find(name).text.split(), float)
    lines, pixels = np.array([int(v.find("line").text) for v in vectors]), numbers(vectors[0], "pixel")
    table = lambda name: np.array([np.interp(pixels, numbers(v, "pixel"), numbers(v, name)) for v in vectors])
    sigma, beta = table("sigmaNought"), table("betaNought")
    angle = np.arcsin(np.clip((beta / sigma) ** 2, 0, 1))  # sigma = beta * sin(incidence)
    lines, first = np.unique(lines, return_index=True)
    make = lambda t: RegularGridInterpolator((lines, pixels), t[first], bounds_error=False, fill_value=None)
    return make(sigma), make(angle)


def geoid(lon, lat):
    """Height of sea level above the WGS 84 ellipsoid in metres (EGM96, 1 degree table, good to a metre or two)."""
    import numpy as np
    from scipy.ndimage import map_coordinates
    table = np.fromfile(pathlib.Path(__file__).with_name("egm96_1deg.bin"), "int8").reshape(181, 361).astype("float32")
    return map_coordinates(table, [90 - np.asarray(lat), np.asarray(lon) + 180], order=1, mode="nearest")


def read_s1(scene, grid, polarisation="vv"):
    """Sigma nought in linear power on the grid, NaN outside. Averages the full-resolution pixels of a cell, which also cuts speckle.

    Range position is corrected for terrain height, which would otherwise shift the image: about 100 m in southern India, where sea level
    lies 90 m below the ellipsoid. Brightness is not corrected for slope, and nothing recovers layover or shadow in steep hills.
    """
    import numpy as np
    import rasterio
    from rasterio.warp import transform
    from rasterio.windows import Window
    from scipy.interpolate import RBFInterpolator
    from scipy.ndimage import map_coordinates, uniform_filter
    if grid.ground is None:
        grid.ground = elevation(grid)
    ground, (rows, cols) = grid.ground, grid.shape
    knots_r, knots_c = np.linspace(0, rows - 1, 20), np.linspace(0, cols - 1, 20)
    cc, rr = np.meshgrid(knots_c, knots_r)
    lon, lat = transform(grid.crs, "EPSG:4326", (grid.transform.c + (cc.ravel() + .5) * grid.res).tolist(), (grid.transform.f - (rr.ravel() + .5) * grid.res).tolist())
    lon, lat = np.array(lon), np.array(lat)
    spread = lambda knots: map_coordinates(knots.reshape(20, 20), np.meshgrid(np.linspace(0, 19, rows), np.linspace(0, 19, cols), indexing="ij"), order=1)
    height = np.nan_to_num(ground) + spread(geoid(lon, lat))
    out, k = np.full(grid.shape, np.nan, "float32"), max(1, round(grid.res / 10))
    for item in scene["items"]:
        assets = item["assets"]
        url = "/vsicurl/" + signed(assets[polarisation]["href"], "sentinel-1-grd")
        sigma, angle = s1_calibration(signed(assets["schema-calibration-" + polarisation]["href"], "sentinel-1-grd"))
        with gdal_env(), rasterio.open(url) as src:
            points = src.gcps[0]
            where, spot = np.array([(p.x, p.y) for p in points]), np.array([(p.row, p.col, p.z) for p in points])
            fitted = RBFInterpolator(where, spot, kernel="thin_plate_spline")(np.stack([lon, lat], 1))
            row, col = spread(fitted[:, 0]), spread(fitted[:, 1])
            tilt = spread(angle(np.stack([np.clip(fitted[:, 0], 0, src.height), np.clip(fitted[:, 1], 0, src.width)], 1)))
            col = col + (spread(fitted[:, 2]) - height) / np.tan(tilt) / 10  # lower ground answers later, so it sits further along the line
            within = (row >= 0) & (row < src.height) & (col >= 0) & (col < src.width)
            if within.sum() < 10:
                continue
            r0, r1 = max(0, int(row[within].min()) - k), min(src.height, int(row[within].max()) + k + 2)
            c0, c1 = max(0, int(col[within].min()) - k), min(src.width, int(col[within].max()) + k + 2)
            dn = src.read(1, window=Window(c0, r0, c1 - c0, r1 - r0)).astype("float32")
        good = dn > 0
        total = uniform_filter(dn * dn, k, mode="constant")
        weight = uniform_filter(good.astype("float32"), k, mode="constant")
        at = [row - r0, col - c0]
        power, seen = map_coordinates(total, at, order=1, cval=0), map_coordinates(weight, at, order=1, cval=0)
        factor = spread(sigma(np.stack([np.clip(fitted[:, 0], 0, 1e9), np.clip(fitted[:, 1], 0, 1e9)], 1)))
        part = np.where(within & (seen > .5), power / np.maximum(seen, 1e-3) / factor ** 2, np.nan)
        out = np.where(np.isnan(out), part, out).astype("float32")
    return out


# --------------------------------------------------------------- fixed layers
def tiles(bbox, step):
    w, s, e, n = bbox
    return [(x, y) for y in range(math.floor(s / step) * step, math.ceil(n / step) * step, step)
            for x in range(math.floor(w / step) * step, math.ceil(e / step) * step, step)]


def corner(x, y):
    return f"{'N' if y >= 0 else 'S'}{abs(y):02d}", f"{'E' if x >= 0 else 'W'}{abs(x):03d}"


def existing(hrefs, grid, resampling, nodata, what):
    """Mosaic of the tiles that exist (none are published for open sea)."""
    import numpy as np
    parts = []
    for h in hrefs:
        try:
            parts.append(read(h, grid, resampling, nodata=nodata))
        except Unavailable as e:
            if "404" not in str(e) and "does not exist" not in str(e):
                raise
    if not parts:
        raise Unavailable(f"{what} has no tile for this area")
    out = parts[0]
    for p in parts[1:]:
        out = np.where(out == nodata, p, out)
    return out


WORLDCOVER = {10: "Tree cover", 20: "Shrubland", 30: "Grassland", 40: "Cropland", 50: "Built-up", 60: "Bare or sparse", 70: "Snow and ice",
              80: "Water", 90: "Herbaceous wetland", 95: "Mangroves", 100: "Moss and lichen"}


def worldcover(grid):
    """ESA WorldCover 2021 class codes (see WORLDCOVER), 0 where missing."""
    urls = [f"https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{''.join(corner(x, y))}_Map.tif" for x, y in tiles(grid.bbox, 3)]
    return existing(urls, grid, "nearest" if grid.res <= 10 else "mode", 0, "ESA WorldCover")


def share_of(grid, classes, fine=20):
    """Share (0-1) of each cell covered by the given WorldCover classes, counted on a finer grid."""
    import numpy as np
    k = max(1, int(grid.res // fine))
    small = Grid.__new__(Grid)
    small.__dict__.update(grid.__dict__)
    small.res = grid.res / k
    small.shape = (grid.shape[0] * k, grid.shape[1] * k)
    small.transform = grid.transform * grid.transform.scale(1 / k, 1 / k)
    hit = np.isin(worldcover(small), classes).astype("float32")
    return hit.reshape(grid.shape[0], k, grid.shape[1], k).mean((1, 3))


def elevation(grid):
    """Copernicus DEM surface height in metres, NaN over open sea."""
    import numpy as np
    base = "https://copernicus-dem-30m.s3.amazonaws.com/"
    names = ["Copernicus_DSM_COG_10_{}_00_{}_00_DEM".format(*corner(x, y)) for x, y in tiles(grid.bbox, 1)]
    out = existing([f"{base}{n}/{n}.tif" for n in names], grid, "bilinear" if grid.res <= 30 else "average", -32767, "Copernicus DEM").astype("float32")
    return np.where(out <= -32767, np.nan, out)


def slope(grid):
    """Slope in degrees."""
    import numpy as np
    dy, dx = np.gradient(np.nan_to_num(elevation(grid)), grid.res)
    return np.degrees(np.arctan(np.hypot(dx, dy)))


def water_occurrence(grid):
    """Share of the time (0-100) a pixel was water in 1984-2021."""
    import numpy as np
    name = lambda x, y: f"{abs(x)}{'E' if x >= 0 else 'W'}_{abs(y + 10)}{'N' if y + 10 >= 0 else 'S'}"
    urls = [f"https://storage.googleapis.com/global-surface-water/downloads2021/occurrence/occurrence_{name(x, y)}v1_4_2021.tif" for x, y in tiles(grid.bbox, 10)]
    out = existing(urls, grid, "nearest" if grid.res <= 30 else "average", 255, "JRC Global Surface Water")
    return np.where(out == 255, 0, out)


# ------------------------------------------------------------------ embeddings
def aef_files(bbox, years):
    """Embedding files over the box for each year. The index (5 MB) is downloaded once and kept in the temporary folder."""
    try:
        import pyarrow.compute as pc
        import pyarrow.parquet as pq
    except ImportError:
        raise SystemExit("the embedding index needs pyarrow: pip install pyarrow") from None
    folder = pathlib.Path(tempfile.gettempdir()) / f"better-geo-{os.getuid() if hasattr(os, 'getuid') else 'user'}"
    folder.mkdir(mode=0o700, exist_ok=True)
    index = folder / "aef_index.parquet"
    if not index.exists() or time.time() - index.stat().st_mtime > 30 * 86400:
        part = folder / f"aef_index.{os.getpid()}.part"
        part.write_bytes(fetch(AEF + "aef_index_stac_geoparquet.parquet", timeout=180))
        part.replace(index)
    t = pq.read_table(index, columns=["datetime", "bbox", "assets", "proj:epsg"])
    box = lambda k: pc.struct_field(t["bbox"], k)
    w, s, e, n = bbox
    keep = pc.and_(pc.and_(pc.less(box("xmin"), e), pc.greater(box("xmax"), w)), pc.and_(pc.less(box("ymin"), n), pc.greater(box("ymax"), s)))
    out = {int(y): [] for y in years}
    for r in t.filter(keep).to_pylist():
        if r["datetime"].year in out:
            href = r["assets"]["data"]["href"].split("/annual/")[1]
            out[r["datetime"].year].append((r["proj:epsg"], AEF + href))
    missing = [y for y, files in out.items() if not files]
    if missing:
        raise Unavailable(f"no AlphaEarth embeddings here for {missing}; they cover land, 2017 to 2025")
    return out


def embeddings(grid, year):
    """AlphaEarth annual embedding: float32 (64, rows, cols) of unit length, NaN where missing.

    The files are stored bottom row first, which confuses GDAL's warper, so rows are worked out here from the file's own transform.
    """
    import numpy as np
    import rasterio
    from rasterio.warp import transform
    from rasterio.windows import Window
    files = sorted(aef_files(grid.bbox, [year])[year], key=lambda f: f[0] != grid.crs)
    raw = np.full((64, *grid.shape), -128, "int8")
    cols, rows_ = np.meshgrid(np.arange(grid.shape[1]) + .5, np.arange(grid.shape[0]) + .5)
    x0, y0 = grid.transform.c + cols * grid.res, grid.transform.f - rows_ * grid.res

    def bands(url, level, window, wanted):
        for attempt in range(4):
            try:
                with gdal_env(), rasterio.open("/vsicurl/" + url, **level) as src:
                    return src.read(wanted, window=window)
            except rasterio.errors.RasterioError as e:
                last = e
                time.sleep(1 + attempt)
        raise Unavailable(f"could not read {url}: {last}")

    for crs, url in files:
        empty = raw[0] == -128
        if not empty.any():
            break
        x, y = (x0, y0) if crs == grid.crs else (np.array(v).reshape(grid.shape) for v in transform(grid.crs, crs, x0.ravel(), y0.ravel()))
        power = int(math.log2(max(1, grid.res / 10)))  # overviews hold the mean vector of 2, 4, 8 … pixels
        level = {"overview_level": power - 1} if power else {}
        with gdal_env(), rasterio.open("/vsicurl/" + url, **level) as src:
            t, height, width = src.transform, src.height, src.width
        col, row = np.floor((x - t.c) / t.a).astype(int), np.floor((y - t.f) / t.e).astype(int)
        use = empty & (col >= 0) & (col < width) & (row >= 0) & (row < height)
        if not use.any():
            continue
        c, r = col[use], row[use]
        window = Window(c.min(), r.min(), c.max() - c.min() + 1, r.max() - r.min() + 1)
        groups = [list(range(i, min(i + 6, 65))) for i in range(1, 65, 6)]
        for wanted, part in zip(groups, parallel([lambda g=g: bands(url, level, window, g) for g in groups])):
            for b, layer in zip(wanted, part):
                raw[b - 1][use] = layer[r - r.min(), c - c.min()]
    v = raw.astype("float32") / 127.5
    v *= np.abs(v)
    v[:, raw[0] == -128] = np.nan
    return v / np.sqrt((v ** 2).sum(0))


# --------------------------------------------------------------------- outputs
def save_tif(path, arr, grid, nodata=None, names=None, tags=None, colors=None):
    import numpy as np
    import rasterio
    arr = arr if arr.ndim == 3 else arr[None]
    arr = arr.astype("uint8") if arr.dtype == bool else arr
    options = dict(driver="GTiff", height=arr.shape[1], width=arr.shape[2], count=arr.shape[0], dtype=arr.dtype, crs=grid.crs, transform=grid.transform,
                   nodata=nodata, compress="deflate", predictor=3 if np.issubdtype(arr.dtype, np.floating) else 2, tiled=True, blockxsize=256, blockysize=256)
    with rasterio.open(path, "w", **options) as dst:
        dst.write(arr)
        for i, name in enumerate(names or [], 1):
            dst.set_band_description(i, name)
        if tags:
            dst.update_tags(**{k: str(v) for k, v in tags.items()})
        if colors:
            dst.write_colormap(1, colors)
    return str(path)


def save_json(path, data):
    pathlib.Path(path).write_text(json.dumps(data, indent=1, default=lambda v: v.item() if hasattr(v, "item") else str(v)))


def save_maps(path, panels, grid, title, credit):
    """One row of maps. Each panel: dict(data, title, unit, cmap, vmin, vmax) or, for classes, dict(data, title, classes={code: (name, colour)})."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.colors import BoundaryNorm, ListedColormap
    from matplotlib.patches import Patch
    km_w, km_h = grid.shape[1] * grid.res / 1000, grid.shape[0] * grid.res / 1000
    legend = any("classes" in p for p in panels)
    fig, axes = plt.subplots(1, len(panels), figsize=(4.6 * len(panels), 4.0 * min(1.6, km_h / km_w) + (1.9 if legend else 1.1)), squeeze=False, layout="constrained")
    step = max(1, max(grid.shape) // 900)
    for ax, p in zip(axes[0], panels):
        data = np.ma.masked_invalid(np.asarray(p["data"], "float32")[::step, ::step])
        ax.set_facecolor("#e6e6e6")
        box = dict(extent=(0, km_w, 0, km_h), interpolation="nearest")
        if "classes" in p:
            codes = [c for c in sorted(p["classes"]) if (data == c).any()]
            if codes:
                edges = [codes[0] - .5] + [(a + b) / 2 for a, b in zip(codes, codes[1:])] + [codes[-1] + .5]
                shown = np.ma.masked_where(~np.isin(data.filled(-1), codes), data)
                ax.imshow(shown, cmap=ListedColormap([p["classes"][c][1] for c in codes]), norm=BoundaryNorm(edges, len(codes)), **box)
                ax.legend(handles=[Patch(color=p["classes"][c][1], label=p["classes"][c][0]) for c in codes], loc="upper center", bbox_to_anchor=(.5, -.12),
                          ncols=2, fontsize=8, frameon=False)
        else:
            im = ax.imshow(data, cmap=p.get("cmap", "viridis"), vmin=p.get("vmin"), vmax=p.get("vmax"), **box)
            fig.colorbar(im, ax=ax, shrink=.8, pad=.02).set_label(p.get("unit", ""), fontsize=8)
        ax.set_title(p["title"], fontsize=10, loc="left")
        ax.set_xlabel("km", fontsize=8)
        ax.tick_params(labelsize=8)
    fig.suptitle(title, x=.01, ha="left", fontsize=12, fontweight="bold")
    fig.supxlabel(credit, x=.01, ha="left", fontsize=6.5, color="#555555")
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return str(path)


# --------------------------------------------------------- shared by the recipes
def area_options(parser, res, km=20):
    g = parser.add_argument_group("area (one of these)")
    g.add_argument("--bbox", nargs=4, type=float, metavar=("W", "S", "E", "N"), help="box in degrees")
    g.add_argument("--at", nargs=2, type=float, metavar=("LON", "LAT"), help="centre point, with --km")
    g.add_argument("--aoi", help="polygon file: results are kept inside it")
    parser.add_argument("--km", type=float, default=km, help=f"side of the square around --at (default {km})")
    parser.add_argument("--res", type=float, default=res, help=f"output pixel in metres (default {res})")
    parser.add_argument("--out", default="out", help="output folder (default out)")


def grid_from(a, max_pixels=30e6):
    if a.aoi:
        grid = Grid.from_file(a.aoi, a.res)
    elif a.bbox:
        grid = Grid(a.bbox, a.res)
    elif a.at:
        grid = Grid.around(*a.at, a.km, a.res)
    else:
        raise SystemExit("give the area: --at LON LAT --km 20, or --bbox W S E N, or --aoi file.geojson")
    if grid.shape[0] * grid.shape[1] > max_pixels:
        raise SystemExit(f"{grid.describe()} is too large to hold in memory: use a coarser --res, or split the area")
    pathlib.Path(a.out).mkdir(parents=True, exist_ok=True)
    return grid


HOSTS = ["earth-search.aws.element84.com", "sentinel-cogs.s3.us-west-2.amazonaws.com", "planetarycomputer.microsoft.com", "landsateuwest.blob.core.windows.net",
         "sentinel1euwest.blob.core.windows.net", "esa-worldcover.s3.eu-central-1.amazonaws.com", "copernicus-dem-30m.s3.amazonaws.com", "storage.googleapis.com",
         "s3.us-west-2.amazonaws.com"]


def run(main):
    """Run a recipe: a service that is down or an empty search ends in one clear line, not a traceback."""
    warnings.filterwarnings("ignore", "(All-NaN|Mean of empty)", RuntimeWarning)  # pixels never seen clearly are expected
    try:
        return main()
    except Unavailable as e:
        print(f"STOPPED: {e}")
        if re.search("cannot reach|could not read|answered 403", str(e)):
            print("If this runs inside Claude chat or a cloud session, its network may block these sites. Run it on your own computer or in a free notebook service, "
                  "or allow them (claude.ai: Settings > Capabilities): " + " ".join(HOSTS))
        return 1
    except BrokenPipeError:  # output piped to head
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
        return 0
    except ImportError as e:
        print(f"STOPPED: {e.name} is missing. Install: pip install numpy rasterio scipy scikit-learn matplotlib")
        return 2


if __name__ == "__main__":
    sys.exit(__doc__)
