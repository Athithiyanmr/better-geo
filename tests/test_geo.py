"""Run with: python3 -m unittest discover tests   (raster and vector tests are skipped without rasterio/geopandas)"""
import contextlib
import importlib.util
import io
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "skills" / "gis" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import geo  # noqa: E402

CHECK = geo.checker()


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = geo.main(list(argv))
    return code, out.getvalue()


def problems(code, lang="py"):
    return " | ".join(f"{level} {msg}" for _, level, msg in CHECK.run(code, lang))


class Search(unittest.TestCase):
    def test_best_answer_comes_first(self):
        for query, want in {
            "sentinel-2 surface reflectance": "COPERNICUS/S2_SR_HARMONIZED", "daily rainfall": "UCSB-CHG/CHIRPS/DAILY",
            "land cover 10m": "ESA/WorldCover/v200", "sentinel-1": "COPERNICUS/S1_GRD", "population": "WorldPop/GP/100m/R2025A/v1/pop",
            "surface water": "JRC/GSW1_4/GlobalSurfaceWater", "liss-4": "portal:bhoonidhi", "burned area": "MODIS/061/MCD64A1",
        }.items():
            with self.subTest(query):
                self.assertEqual(geo.search(query)[0]["id"], want)

    def test_never_leads_with_a_deprecated_dataset(self):
        for query in ("dem 30m", "forest loss", "sentinel-2", "no2", "land surface temperature"):
            self.assertNotEqual(geo.search(query)[0].get("st"), "deprecated", query)

    def test_filters(self):
        self.assertTrue(all(d["gsd"] <= 30 for d in geo.search("land cover", max_gsd=30)))
        self.assertTrue(all("NLCD" not in d["id"] for d in geo.search("land cover", at=[76.3, 9.9], n=20)))
        self.assertEqual(run("data", "rainfall", "--at", "-74,40", "-n", "1")[0], 0)


class Lookup(unittest.TestCase):
    def test_band_scale_and_bits(self):
        self.assertIn("SR_B4: Band 4 (red) surface reflectance x2.75e-05 -0.2", run("dataset", "LANDSAT/LC08/C02/T1_L2")[1])
        self.assertIn("bit 3 Cloud", run("dataset", "LANDSAT/LC08/C02/T1_L2", "--band", "QA_PIXEL")[1])

    def test_unknown_id_suggests(self):
        code, out = run("dataset", "COPERNICUS/S2_SR_HARMONISED")
        self.assertEqual(code, 1)
        self.assertIn("COPERNICUS/S2_SR_HARMONIZED", out)

    def test_function(self):
        self.assertIn("tileScale=1.0", run("fn", "ee.Image.reduceRegion")[1])
        self.assertEqual(run("fn", "notAFunction")[0], 1)

    def test_crs(self):
        self.assertIn("EPSG:32643", run("crs", "76.27", "9.93")[1])
        self.assertIn("EPSG:32756", run("crs", "151.2", "-33.9")[1])
        self.assertIn("EPSG:32632", run("crs", "5.3", "60.4")[1])  # Norway's widened zone
        self.assertIn("EPSG:7755", run("crs", "68", "6", "97", "35")[1])
        self.assertEqual(run("crs", "9.93", "176")[0], 1)


class Check(unittest.TestCase):
    def test_finds(self):
        cases = {
            "ee.ImageCollection('COPERNICUS/S2_SR')": "deprecated: use COPERNICUS/S2_SR_HARMONIZED",
            "ee.ImageCollection('LANDSAT/LC08/C01/T1_SR')": "Collection 1 is retired",
            "ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED').median().select('NIR')": "has no band NIR",
            "ee.Reducer.average()": "ee.Reducer.average does not exist",
            "x = ee.Image(1).reduceRegion(ee.Reducer.mean(), g)": "without scale",
            "ee.Filter.and(a, b)": "Python reserves",
            "for i in x:\n    ee.Image(i).getInfo()": "inside a loop",
            "import geopandas as gpd, rasterio\ngpd.sjoin(a, b, op='within')": "use predicate=",
            "import geopandas as gpd\ng['a'] = g.area": "unit is degrees",
            "Transformer.from_crs(4326, 32643)": "always_xy",
            "import rasterio\nn = (nir - red) / (nir + red)": "wrap around",
        }
        for code, want in cases.items():
            with self.subTest(code):
                self.assertIn(want, problems(code))

    def test_quiet_on_correct_code(self):
        good = (
            "import ee\nee.Initialize(project='p')\n# ee.Reducer.average() in a comment\n"
            "s = (ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED').filterBounds(a)\n"
            "     .linkCollection(ee.ImageCollection('GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED'), ['cs_cdf']).select(['B4', 'cs_cdf']))\n"
            "s.median().reduceRegion(reducer=ee.Reducer.mean(), geometry=a, scale=10)\n"
            "ee.FeatureCollection('projects/p/assets/mine')\n"
        )
        self.assertEqual(problems(good), "")
        self.assertEqual(problems("var f = ee.Filter.and(a, b);", "js"), "")

    def test_the_guides_follow_their_own_rules(self):
        import re
        for guide in (SCRIPTS.parent / "references").glob("*.md"):
            for block in re.findall(r"```python\n(.*?)```", guide.read_text(encoding="utf-8"), re.S):
                self.assertEqual(problems(block), "", guide.name)


class Hook(unittest.TestCase):
    def hook(self, name, text):
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / name
            path.write_text(text)
            event = json.dumps({"tool_input": {"file_path": str(path)}})
            return subprocess.run([sys.executable, str(SCRIPTS / "geo.py"), "hook"], input=event, capture_output=True, text=True)

    def test_speaks_only_when_needed(self):
        bad = self.hook("a.py", "import ee\nee.ImageCollection('COPERNICUS/S2_SR')\n")
        self.assertIn("deprecated", json.loads(bad.stdout)["hookSpecificOutput"]["additionalContext"])
        for name, text in (("a.py", "print('hello')"), ("a.txt", "ee.Reducer.average()"), ("a.ipynb", "not json ee.x")):
            r = self.hook(name, text)
            self.assertEqual((r.returncode, r.stdout), (0, ""), name)


class Inspect(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = lambda n: str(pathlib.Path(self.dir.name) / n)

    def test_geojson_and_csv(self):
        gj = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"a": 1}, "geometry": {"type": "Point", "coordinates": [500000, 1100000]}}]}
        pathlib.Path(self.path("a.geojson")).write_text(json.dumps(gj))
        self.assertIn("not degrees", run("inspect", self.path("a.geojson"))[1])
        pathlib.Path(self.path("a.csv")).write_text("lat,lon\n9.9,76.2\n0,0\n,\n")
        out = run("inspect", self.path("a.csv"))[1]
        self.assertIn("1 rows have no usable coordinates", out)
        self.assertIn("1 points at 0,0", out)

    @unittest.skipUnless(importlib.util.find_spec("rasterio"), "needs rasterio")
    def test_raster(self):
        import numpy as np
        import rasterio
        from rasterio.transform import from_origin
        data = np.full((50, 50), 7, "float32")
        data[:10] = -9999
        with rasterio.open(self.path("a.tif"), "w", driver="GTiff", width=50, height=50, count=1, dtype="float32", crs="EPSG:4326", transform=from_origin(76, 10, 0.01, 0.01)) as dst:
            dst.write(data, 1)
        out = run("inspect", self.path("a.tif"))[1]
        self.assertIn("holds -9999 but nodata is not set", out)
        self.assertIn("geographic CRS", out)

    @unittest.skipUnless(importlib.util.find_spec("geopandas"), "needs geopandas")
    def test_vector(self):
        import geopandas as gpd
        from shapely.geometry import Polygon
        bow = Polygon([(76, 10), (76.1, 10.1), (76.1, 10), (76, 10.1)])
        gpd.GeoDataFrame({"n": [1, 2]}, geometry=[bow, bow], crs=4326).to_file(self.path("a.gpkg"))
        out = run("inspect", self.path("a.gpkg"))[1]
        for want in ("2 invalid", "1 duplicate", "EPSG:32643"):
            self.assertIn(want, out)


class Mcp(unittest.TestCase):
    def test_round_trip(self):
        calls = [{"id": 1, "method": "initialize", "params": {}}, {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list"},
                 {"id": 3, "method": "tools/call", "params": {"name": "geo", "arguments": {"command": "crs 76.27 9.93"}}},
                 {"id": 4, "method": "tools/call", "params": {"name": "geo", "arguments": {"command": "nonsense"}}}]
        text = "".join(json.dumps({"jsonrpc": "2.0", **c}) + "\n" for c in calls)
        r = subprocess.run([sys.executable, str(SCRIPTS / "mcp_server.py")], input=text, capture_output=True, text=True)
        replies = {m["id"]: m["result"] for m in map(json.loads, r.stdout.splitlines())}
        self.assertEqual(len(replies), 4)
        self.assertIn("EPSG:32643", replies[3]["content"][0]["text"])
        self.assertTrue(replies[4]["isError"])


if __name__ == "__main__":
    unittest.main()
