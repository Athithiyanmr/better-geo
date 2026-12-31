"""Run with: python3 -m unittest discover tests   (raster and vector tests are skipped without rasterio/geopandas)"""
import contextlib
import importlib.util
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "skills" / "better-geo" / "scripts"
sys.path[:0] = [str(SCRIPTS), str(SCRIPTS.parent / "recipes")]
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
            "sentinel-2 surface reflectance": "COPERNICUS/S2_SR_HARMONIZED", "daily rainfall": "UCSB-CHC/CHIRPS/V3/DAILY_RNL",
            "sentinel-1": "COPERNICUS/S1_GRD", "population": "WorldPop/GP/100m/R2025A/v1/pop",
            "surface water": "JRC/GSW1_4/GlobalSurfaceWater", "liss-4": "portal:bhoonidhi", "burned area": "MODIS/061/MCD64A1",
        }.items():
            with self.subTest(query):
                self.assertEqual(geo.search(query, "gee" if ":" not in want else None)[0]["id"], want)

    def test_open_sources_come_first(self):
        for query, want in {
            "sentinel-2": "es:sentinel-2-l2a", "landsat surface temperature": "pc:landsat-c2-l2", "sentinel-1 flood": "pc:sentinel-1-grd", "land cover": "open:worldcover",
            "daily rainfall": "open:chirps3", "dem 30m": "es:cop-dem-glo-30", "embeddings": "open:alphaearth", "population": "open:worldpop", "forest loss": "open:forest-change",
        }.items():
            with self.subTest(query):
                self.assertEqual(geo.search(query)[0]["id"], want)
        self.assertIn("ESA/WorldCover/v200", [d["id"] for d in geo.search("land cover 10m", "gee", n=2)])
        self.assertTrue(all(":" in d["id"] for d in geo.search("temperature", "open", n=20)))
        self.assertIn("Earth Engine account needed", run("data", "nighttime", "lights")[1])
        self.assertIn("boa_offset_applied", run("dataset", "es:sentinel-2-l2a")[1])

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
            "import rasterio\nn = (nir - red) / (nir + red)\nrasterio.open('o.tif', 'w', crs=c, transform=t, dtype='float32')": "wrap around",
            "import rasterio\nrasterio.open('o.tif', 'w', driver='GTiff', width=5)": "written without crs and transform",
            "import geopandas as gpd\ng.to_crs(32644)\nprint(g)": "thrown away",
            "import geopandas as gpd\ngpd.points_from_xy(d.lat, d.lon)": "longitude comes first",
            "ee.Geometry.Point([lat, lon])": "longitude comes first",
            "import geopandas as gpd, rasterio\ng = gpd.read_file('a')\nrasterio.mask.mask(src, g.geometry)": "CRS is never compared",
            "ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED').filterDate('2020-01-01', '2021-01-01').median()": "No cloud mask",
            "ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED').filterDate('2015-01-01', '2016-01-01')": "will be empty",
            "A = '2014-01-01'\nee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED').filterDate(A, '2020-01-01')": "first part of the period",
            "c = 'https://earth-search.aws.element84.com/v1'\nx = odc.stac.load(search(['sentinel-2-l2a']))\nr = x.red * 0.0001 - 0.1\nx.scl": "boa_offset_applied",
            "c = 'https://earth-search.aws.element84.com/v1'\nx = odc.stac.load(search(['sentinel-2-c1-l2a']))\nr = x.red * 0.0001\nx.scl": "needs its offset",
            "c = 'https://planetarycomputer.microsoft.com/api/stac/v1'\nx = odc.stac.load(search(['landsat-c2-l2']))\nx.qa_pixel": "signed links",
            "x = odc.stac.load(s(['sentinel-2-c1-l2a']), crs='EPSG:3857')\nr = x.red * 0.0001 - 0.1\nx.scl\narea = n.sum() * 100": "pixels are not their stated size",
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

        for fine in (
            "import geopandas as gpd\nx = (\n    g\n    .to_crs(32644)\n)\ny = f(\n    g.to_crs(4326)\n)", "import geopandas as gpd\ng = g.to_crs(32644)\ng.to_crs(4326, inplace=True)",
            "ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED').first()", "import geopandas as gpd\ngpd.points_from_xy(d.lon, d.lat)",
        ):
            self.assertEqual(problems(fine), "", fine)

    def test_a_bare_request_gets_specifics(self):
        script = "var s = ee.ImageCollection('COPERNICUS/S2_SR').filterDate('2020-01-01','2020-12-31').median();\nvar v = s.normalizedDifference(['B8','B4']).gt(0.4);\nExport.image.toDrive({image: v});\n"
        out = subprocess.run([sys.executable, str(SCRIPTS / "geo.py"), "review", "-"], input=script, capture_output=True, text=True).stdout
        for want in ("Earth Engine JavaScript", "S2_SR_HARMONIZED", "No cloud mask", "without scale", "31 December", "fixed threshold"):
            self.assertIn(want, out)
        self.assertIn("no geospatial library", subprocess.run([sys.executable, str(SCRIPTS / "geo.py"), "review", "-"], input="print(1)", capture_output=True, text=True).stdout)

    def test_totals_and_counts_added_up_wrongly(self):
        land, imerg, pop = "ee.ImageCollection('ECMWF/ERA5_LAND/HOURLY')", "ee.ImageCollection('NASA/GPM_L3/IMERG_V07')", "ee.ImageCollection('WorldPop/GP/100m/R2025A/v1/pop')"
        region = "reduceRegion({reducer: ee.Reducer.sum(), geometry: a, scale: %s, maxPixels: 1e10})"
        nc, tif = "import xarray as xr\nds = xr.open_dataset('era5-land_2023.nc')\n", "import rioxarray\npop = rioxarray.open_rasterio('ind_ppp_2020.tif', masked=True).squeeze()\n"
        warp = "import rasterio\nfrom rasterio.warp import reproject, Resampling\nwith rasterio.open('worldpop_2020.tif') as src:\n    pop = src.read(1, masked=True)\n"
        wrong = {
            f"var r = {land}.filterDate('2023-12-03','2023-12-05').select('total_precipitation').sum();": "running total",
            f"var c = {land}.select(['total_precipitation','runoff']);\nvar y = c.filterDate('2023-01-01','2024-01-01');\nvar t = y.reduce(ee.Reducer.sum());": "running total",
            f"var r = {imerg}.filterDate('2023-12-03','2023-12-05').select('precipitation').sum();": "multiply by 0.5",
            "var r = ee.ImageCollection('NASA/GLDAS/V021/NOAH/G025/T3H').select('Rainf_f_tavg').sum();": "10800 seconds",
            "var r = ee.ImageCollection('TRMM/3B43V7').select('precipitation').sum();": "hours in its month",
            f"var p = {pop}.filter(ee.Filter.eq('country','IND')).mosaic();\nvar e = p.updateMask(flood);\nprint(e.{region % 1000});": "116 times too low",
            f"var SCALE = 10;\nvar p = ee.Image('JRC/GHSL/P2023A/GHS_POP/2020').select('population_count');\nprint(p.{region % 'SCALE'});": "100 times too high",
            f"var p = ee.Image('CIESIN/GPWv411/GPW_Population_Density/gpw_v4_population_density_rev11_2020_30_sec');\nprint(p.{region % 1000});": "people per square km",
        }
        for script, want in wrong.items():
            with self.subTest(script):
                self.assertIn(want, problems(script, "js"))
        for script, want in {
            nc + "rain = ds.tp.sum('valid_time') * 1000": "ERA5-Land rain", nc + "day = ds['tp'].resample(time='1D').sum()": "ERA5-Land rain",
            "import xarray as xr\nds = xr.open_dataset('reanalysis-era5-land-monthly-means.nc')\ny = ds.tp.groupby('time.year').sum()": "number of days",
            "import xarray as xr\nds = xr.open_mfdataset('3B-HHR*.nc4')\nr = ds.precipitation.sum('time')": "0.5",
            tif + "p = pop.rio.reproject_match(landcover)": "Resampling.sum", tif + "p = pop.rio.reproject('EPSG:32644', resolution=10)": "Resampling.sum",
            tif + "p = pop.coarsen(x=10, y=10, boundary='trim').mean()": "Resampling.sum",
            warp + "reproject(pop, out, src_transform=t, dst_transform=u, resampling=Resampling.average)": "Resampling.sum",
            "import rasterio\nwith rasterio.open('hrsl_general.tif') as src:\n    small = src.read(1, out_shape=(100, 100))": "Resampling.sum",
        }.items():
            with self.subTest(script):
                self.assertIn(want, problems(script))
        right_js = [
            f"var r = {land}.select('total_precipitation_hourly').sum();", f"var r = {land}.filter(ee.Filter.calendarRange(0, 0, 'hour')).select('total_precipitation').sum();",
            f"var t = {land}.select('temperature_2m').mean();", f"var r = {imerg}.select('precipitation').sum().multiply(0.5);",
            f"var r = {imerg}.select('precipitation').map(function(i) {{ return i.divide(2); }}).sum();", f"var r = {imerg}.select('precipitation').mean();",
            "var r = ee.ImageCollection('JAXA/GPM_L3/GSMaP/v8/operational').select('hourlyPrecipRateGC').sum();", "var r = ee.ImageCollection('UCSB-CHG/CHIRPS/DAILY').select('precipitation').sum();",
            "var r = ee.ImageCollection('ECMWF/ERA5/HOURLY').select('total_precipitation').sum();", "var r = ee.ImageCollection('ECMWF/ERA5_LAND/DAILY_AGGR').select('total_precipitation_sum').sum();",
            f"var p = {pop}.mosaic();\nprint(p.{region % 100});", f"var p = {pop}.mosaic();\nprint(p.{region % '92.77'});",
            f"var p = {pop}.mosaic();\nvar big = p.reduceResolution({{reducer: ee.Reducer.sum(), maxPixels: 1024}}).reproject({{crs: 'EPSG:4326', scale: 1000}});\nprint(big.{region % 1000});",
            f"var p = {pop}.mosaic();\nvar lived = p.gt(0).multiply(ee.Image.pixelArea());\nprint(lived.{region % 1000});",
            f"var p = ee.Image('CIESIN/GPWv411/GPW_Population_Density/x');\nvar n = p.multiply(ee.Image.pixelArea().divide(1e6));\nprint(n.{region % 1000});",
            f"var p = {pop}.mosaic();\nvar w = ee.Image('JRC/GSW1_4/GlobalSurfaceWater').select('occurrence').gt(50).multiply(ee.Image.pixelArea());\nprint(w.{region % 1000});",
        ]
        for script in right_js:
            with self.subTest(script):
                self.assertNotRegex(problems(script, "js"), "running total|is a rate|count per pixel|square km")
        for script in (
            nc + "rain = ds.tp.diff('time').sum('time')", nc + "rain = ds.tp.sel(time=ds.time.dt.hour == 0).sum('time')", nc + "t = ds.t2m.resample(time='1D').mean()",
            "import xarray as xr\nds = xr.open_dataset('era5_2023.nc')\nr = ds.tp.resample(time='1D').sum()",
            "import xarray as xr\nds = xr.open_mfdataset('3B-HHR*.nc4')\nr = (ds.precipitation * 0.5).sum('time')",
            tif + "from rasterio.enums import Resampling\np = pop.rio.reproject_match(landcover, resampling=Resampling.sum)", tif + "rain = rain.rio.reproject_match(pop)",
            tif + "p = pop.coarsen(x=10, y=10, boundary='trim').sum()", warp + "reproject(rain, out, src_transform=t, dst_transform=src.transform, resampling=Resampling.bilinear)",
            "import rioxarray\nd = rioxarray.open_rasterio('ind_pop_density_2020.tif')\nd = d.rio.reproject('EPSG:32644')",
        ):
            with self.subTest(script):
                self.assertNotRegex(problems(script), "running totals|hold a rate|people per pixel|number of days")

    def test_a_review_leads_to_a_check_that_can_be_quoted(self):
        run = lambda *args, code: subprocess.run([sys.executable, str(SCRIPTS / "geo.py"), *args], input=code, capture_output=True, text=True, encoding="utf-8").stdout.strip().splitlines()[-1]
        good, bad = "import geopandas as gpd\ng = g.to_crs(32644)", "import geopandas as gpd\ng.to_crs(32644)"
        self.assertTrue(run("review", "-", code=good).startswith("NEXT: "))
        self.assertRegex(run("check", "-", code=good), r"^Better Geo \d+\.\d+\.\d+ check: 1 file, 0 to fix, 0 notes\.")
        self.assertIn("1 to fix", run("check", "-", code=bad))

    def test_one_version_everywhere(self):
        root = SCRIPTS.parents[2]
        for name in (".claude-plugin/plugin.json", "skills/better-geo/SKILL.md"):
            self.assertIn(f'"{geo.VERSION}"', (root / name).read_text(encoding="utf-8"), name)

    def test_the_skill_keeps_to_the_rules_of_every_platform(self):
        import re
        skill = SCRIPTS.parent
        head, body = re.match(r"---\n(.*?)\n---\n(.*)", (skill / "SKILL.md").read_text(encoding="utf-8"), re.S).groups()
        field = {k: v for k, v in re.findall(r"^([\w-]+): (.*)$", head, re.M)}
        self.assertEqual(field["name"], skill.name)
        self.assertLessEqual(len(field["description"]), 1024)
        self.assertLessEqual(len(field["compatibility"]), 500)
        self.assertNotIn(": ", field["description"])  # would need quotes in YAML
        inside = [p for p in skill.rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.name != ".DS_Store"]
        self.assertLess(len(inside), 100)
        self.assertLessEqual({p.suffix for p in inside}, {".md", ".py", ".json", ".csv", ".txt", ".yaml"})
        for text in [body] + [p.read_text(encoding="utf-8") for p in skill.glob("references/*.md")]:
            self.assertNotIn("CLAUDE_", text)
            for path in re.findall(r"`((?:references|scripts|recipes)/[\w./-]+\.\w+)`", text):
                self.assertTrue((skill / path).exists(), path)

    def test_downloads_match_the_skill(self):
        import zipfile
        root, skill = SCRIPTS.parents[2], SCRIPTS.parent
        spec = importlib.util.spec_from_file_location("package", root / "tools" / "package.py")
        package = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(package)
        for name, inside in (("better-geo-skill.zip", "better-geo/"), ("better-geo-skill-gemini.zip", "")):
            with zipfile.ZipFile(root / "dist" / name) as z:
                self.assertEqual({n: z.read(n) for n in z.namelist()}, {inside + p.relative_to(skill).as_posix(): p.read_bytes() for p in package.files()}, name)
        self.assertEqual((root / "dist" / "better-geo-one-file.md").read_text(encoding="utf-8"), package.one_file())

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


    def test_scripts_saved_through_the_shell(self):
        with tempfile.TemporaryDirectory() as d:
            (pathlib.Path(d) / "my work").mkdir()
            path = pathlib.Path(d) / "my work" / "a.py"
            path.write_text("import ee\nee.Reducer.average()\n")
            for command in ("cat > 'my work/a.py' <<'E'\nx\nE", f"cd '{d}/my work' && python3 a.py", f'python3 "{path}"'):
                event = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": d})
                r = subprocess.run([sys.executable, str(SCRIPTS / "geo.py"), "hook"], input=event, capture_output=True, text=True)
                self.assertIn("does not exist", r.stdout, command)
            os.utime(path, (1, 1))  # an old file was not saved by this command
            r = subprocess.run([sys.executable, str(SCRIPTS / "geo.py"), "hook"], input=event, capture_output=True, text=True)
            self.assertEqual(r.stdout, "")


class Recipes(unittest.TestCase):
    def test_sentinel_2_offset_depends_on_the_source(self):
        import eo
        item = lambda collection, **p: {"collection": collection, "properties": {k.replace("__", ":"): v for k, v in p.items()}}
        self.assertEqual(eo.s2_offset(item("sentinel-2-c1-l2a", s2__processing_baseline="05.00")), -0.1)
        self.assertEqual(eo.s2_offset(item("sentinel-2-l2a", s2__processing_baseline="05.10", earthsearch__boa_offset_applied=True)), 0)
        self.assertEqual(eo.s2_offset(item("sentinel-2-l2a", s2__processing_baseline="04.00", earthsearch__boa_offset_applied=False)), -0.1)
        self.assertEqual(eo.s2_offset(item("sentinel-2-l2a", s2__processing_baseline="02.14")), 0)

    def test_months_and_tile_names(self):
        import eo
        self.assertEqual(eo.months("11-2"), {11, 12, 1, 2})
        self.assertEqual(eo.tiles([76.1, 9.2, 76.9, 9.8], 3), [(75, 9)])
        self.assertEqual(eo.tiles([-0.5, -0.5, 0.5, 0.5], 1), [(-1, -1), (0, -1), (-1, 0), (0, 0)])
        self.assertEqual(eo.corner(-61, -4), ("S04", "W061"))

    def test_accuracy_matches_the_published_example(self):
        """Olofsson et al. 2014, section 5: deforestation covers 21,158 ± 6,158 ha."""
        import accuracy
        r = accuracy.estimate([[66, 0, 5, 4], [0, 55, 8, 12], [1, 0, 153, 11], [2, 1, 9, 313]], [200000, 150000, 3200000, 6450000])
        self.assertEqual([round(900000 * v) for v in r["classes"][0]["area_share"]], [21158, 6158])
        self.assertAlmostEqual(r["overall"][0], 0.947, 3)
        self.assertEqual([round(c["producer"][0], 2) for c in r["classes"]], [0.75, 0.85, 0.93, 0.96])

    def test_a_recipe_can_be_taken_away(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(run("recipe", "geoai", "--to", d)[0], 0)
            self.assertEqual({p.name for p in pathlib.Path(d).glob("*.py")}, {"geoai.py", "_learn.py", "eo.py"})
            self.assertTrue((pathlib.Path(d) / "egm96_1deg.csv").exists())
        self.assertIn("urban_heat", run("recipe")[1])

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "needs numpy")
    def test_season_counter(self):
        import crops
        import numpy as np
        one, two = [.2, .2, .3, .5, .7, .6, .3, .2, .2, .2, .2, .2], [.2, .4, .7, .4, .2, .2, .4, .7, .5, .2, .2, .2]
        flat, late = [.5] * 12, [.2] * 9 + [.3, .5, .7]
        self.assertEqual(crops.seasons(np.array([one, two, flat, late]).T[:, :, None], .2)[:, 0].tolist(), [1, 2, 0, 1])

    @unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("scipy"), "needs scipy")
    def test_geoid(self):
        import eo
        self.assertLess(abs(float(eo.geoid([76.4], [9.55])[0]) + 95.3), 2)  # EGM96, off Kerala
        self.assertLess(abs(float(eo.geoid([12.3], [45.4])[0]) - 43.7), 2)  # Venice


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
