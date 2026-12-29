#!/usr/bin/env python3
"""Urban heat island from Landsat 8 and 9 surface temperature: how much warmer the city is than the land around it, by date and year.

  urban_heat.py --at 80.24 13.05 --km 50 --years 2018 2024 --months 3-5

City: the densely built-up area. Surroundings: hardly any buildings, at least 2 km away, similar height, no water. Each date is compared with
itself, so weather cancels out. Needs scipy and matplotlib. Writes temperature.tif, zones.tif, dates.csv, map.png and summary.json.
"""
import argparse
import csv
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import eo  # noqa: E402

CITY, COUNTRY, GREEN = 1, 2, 3  # zone codes: GREEN is the part of the surroundings that is mostly trees, shrubs or crops


def zones(grid, dense, gap_km, height):
    """City and surroundings on the grid, from land cover and elevation."""
    import numpy as np
    from scipy import ndimage as nd
    built = eo.share_of(grid, [50])
    wet = eo.share_of(grid, [80, 90, 95])
    green = eo.share_of(grid, [10, 20, 40])
    around = nd.uniform_filter(built, max(1, round(500 / grid.res)))
    patches, count = nd.label(around >= dense)
    if not count:
        raise eo.Unavailable(f"no area is {dense:.0%} built-up here: lower --dense, or move the centre")
    sizes = np.bincount(patches.ravel())[1:]
    city = (patches == sizes.argmax() + 1) & (built >= dense) & (wet < .1)
    towns = np.isin(patches, np.nonzero(sizes * grid.res ** 2 >= 5e5)[0] + 1)
    far = nd.distance_transform_edt(~towns) * grid.res >= gap_km * 1000
    level = eo.elevation(grid)
    country = far & (built <= .05) & (wet < .05) & (np.abs(level - np.nanmedian(level[city])) <= height)
    out = np.zeros(grid.shape, "uint8")
    out[country], out[country & (green >= .6)], out[city] = COUNTRY, GREEN, CITY
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    eo.area_options(p, res=100, km=50)
    p.add_argument("--years", nargs=2, type=int, required=True, metavar=("FIRST", "LAST"), help="2013 or later")
    p.add_argument("--months", default="3-5", help="season to compare (default 3-5)")
    p.add_argument("--cloud", type=float, default=30, help="skip scenes cloudier than this percentage")
    p.add_argument("--scenes", type=int, default=5, help="clearest scenes used per year (default 5)")
    p.add_argument("--clear", type=float, default=.6, help="share of city and of surroundings that must be clear on a date")
    p.add_argument("--dense", type=float, default=.5, help="built-up share that makes a cell city")
    p.add_argument("--gap", type=float, default=2, help="km between towns and the surroundings used")
    p.add_argument("--height", type=float, default=50, help="largest height difference in metres")
    a = p.parse_args()
    import numpy as np
    from scipy.stats import kendalltau, theilslopes
    grid = eo.grid_from(a)
    zone = zones(grid, a.dense, a.gap, a.height)
    if grid.mask is not None:
        zone[~grid.mask] = 0
    city, country, green = zone == CITY, zone >= COUNTRY, zone == GREEN
    km2 = lambda m: m.sum() * grid.res ** 2 / 1e6
    print(f"area {grid.describe()}\ncity {km2(city):.0f} km2, surroundings {km2(country):.0f} km2, of which green {km2(green):.0f} km2")
    if km2(city) < 2 or km2(country) < 10:
        raise eo.Unavailable("too little city or surroundings for a comparison: widen --km, or relax --dense, --gap or --height")
    picked = []
    first, last = f"{a.years[0]}-01-01", f"{a.years[1]}-12-31"
    found = eo.landsat_scenes(grid.bbox, first, last, a.cloud, a.months, covers=.7)
    for year in range(a.years[0], a.years[1] + 1):
        picked += sorted((s for s in found if s["date"].startswith(str(year))), key=lambda s: s["cloud"])[:a.scenes]
    if not picked:
        raise eo.Unavailable("no Landsat scene matches: raise --cloud, or use a smaller --km so that one scene covers the area")

    def one(scene):
        bands, clear = eo.read_landsat(scene, grid, ("lwir11",))
        return np.where(clear, bands["lwir11"] - 273.15, np.nan).astype("float32")

    table, kept = [], []
    for scene, heat in zip(picked, eo.parallel([lambda s=s: one(s) for s in picked])):
        seen = np.isfinite(heat)
        if seen[city].mean() < a.clear or seen[country].mean() < a.clear:
            continue
        middle = lambda m: float(np.nanmedian(heat[m]))
        lush = middle(green) if km2(green) >= 5 and seen[green].mean() >= a.clear else float("nan")
        table.append({"date": scene["date"], "pass": scene["key"].split(" ", 1)[1], "city_c": middle(city), "surroundings_c": middle(country), "green_c": lush,
                      "difference": middle(city) - middle(country), "difference_green": middle(city) - lush})
        kept.append(heat)
    if not kept:
        raise eo.Unavailable(f"{len(picked)} scenes read, none clear enough over both city and surroundings: raise --scenes or --cloud")
    typical = np.nanmedian(np.stack(kept), 0)
    years = sorted({r["date"][:4] for r in table})
    of = lambda key, y: [r[key] for r in table if r["date"].startswith(y) and np.isfinite(r[key])]
    yearly = {y: {"dates": len(of("difference", y)), "difference": float(np.median(of("difference", y))),
                  "difference_green": float(np.median(of("difference_green", y))) if of("difference_green", y) else None} for y in years}
    print(f"{len(table)} clear dates of {len(picked)} read, months {a.months}")
    print("year: dates, city minus surroundings, city minus green surroundings (degrees C)")
    for y, v in yearly.items():
        print(f"  {y}: {v['dates']}, {v['difference']:+.1f}, " + (f"{v['difference_green']:+.1f}" if v["difference_green"] is not None else "-"))
    diffs = np.array([r["difference"] for r in table])
    low, high = np.percentile(diffs, [10, 90])
    print(f"all dates: median {np.median(diffs):+.1f} C, 80% of dates between {low:+.1f} and {high:+.1f}")
    trend = None
    if len(years) >= 8:
        x, y = np.array([int(v) for v in years]), np.array([yearly[v]["difference"] for v in years])
        slope, _, lo, hi = theilslopes(y, x)
        trend = {"per_decade": slope * 10, "low": lo * 10, "high": hi * 10, "p": float(kendalltau(x, y).pvalue)}
        print(f"trend {trend['per_decade']:+.2f} C per decade (95% interval {trend['low']:+.2f} to {trend['high']:+.2f}, Mann-Kendall p {trend['p']:.2f})")
    else:
        print(f"no trend given: {len(years)} years with data, at least 8 are needed")
    if np.median(diffs) < 0:
        print("! the city is cooler than its surroundings here. That is common in the Indian dry season by day, when bare fields outside heat up more (Shastri et al. 2017, doi:10.1038/srep40178). Compare with green surroundings too")
    print("limits: skin temperature around 10:30 local time, not air temperature or night. City outline is fixed at 2021, so growth of the city is not in the trend")
    credit = eo.CREDITS["landsat"] + ". Zones: " + eo.CREDITS["worldcover"]
    out = lambda name: os.path.join(a.out, name)
    eo.save_tif(out("temperature.tif"), typical, grid, np.nan, ["median surface temperature, C"], {"credit": credit})
    eo.save_tif(out("zones.tif"), zone, grid, 0, ["zone"], {"classes": '{"1": "city", "2": "surroundings", "3": "green surroundings"}'})
    with open(out("dates.csv"), "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, list(table[0]))
        writer.writeheader()
        writer.writerows([{k: round(v, 2) if isinstance(v, float) else v for k, v in r.items()} for r in table])
    lo, hi = np.nanpercentile(typical, [2, 98])
    eo.save_maps(out("map.png"), [
        {"data": typical, "title": f"Median surface temperature, months {a.months}", "unit": "degrees C", "cmap": "inferno", "vmin": lo, "vmax": hi},
        {"data": np.where(zone > 0, zone, np.nan), "title": "What was compared", "classes": {1: ("City", "#d6604d"), 2: ("Surroundings, sparse or bare", "#c2a13a"), 3: ("Surroundings, green", "#1b7837")}}],
        grid, f"Urban heat, {years[0]}-{years[-1]}: city {np.median(diffs):+.1f} °C against its surroundings", credit)
    eo.save_json(out("summary.json"), {"area": grid.bbox, "crs": grid.crs, "res_m": grid.res, "months": a.months, "dates": len(table), "median_difference_c": float(np.median(diffs)),
                                      "yearly": yearly, "trend": trend, "settings": vars(a), "credit": credit})
    print(f"wrote temperature.tif zones.tif dates.csv map.png summary.json in {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(eo.run(main))
