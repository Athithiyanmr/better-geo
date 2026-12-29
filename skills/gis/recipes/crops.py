#!/usr/bin/env python3
"""Cropping activity from monthly Sentinel-2 greenness: where crops grew, when they peaked, how many seasons, and change between two years.

  crops.py --at 79.35 11.95 --km 15 --year 2024
  crops.py --aoi village.geojson --year 2024 --compare 2023

The year can start in any month (--start 6 for the Indian kharif to rabi cycle). It does not name crops: for that, use landcover.py with field
labels. Needs scipy and matplotlib. Writes crops.tif, ndvi.tif, months.csv, map.png and summary.json.
"""
import argparse
import csv
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import eo  # noqa: E402

NAMES = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def monthly(grid, year, start, cloud, per_month):
    """Highest clear NDVI of each month, NaN where never clear. Returns (12, rows, cols), month labels and dates."""
    import calendar
    import numpy as np
    order = [(year + (start + i - 1) // 12, (start + i - 1) % 12 + 1) for i in range(12)]
    end = order[-1]
    found = eo.s2_scenes(grid.bbox, f"{order[0][0]}-{order[0][1]:02d}-01", f"{end[0]}-{end[1]:02d}-{calendar.monthrange(*end)[1]}", cloud, covers=.2)
    chosen = []
    for y, m in order:
        here = [s for s in found if s["date"].startswith(f"{y}-{m:02d}")]
        chosen.append(sorted(here, key=lambda s: s["cloud"] - 40 * s["covers"])[:per_month])
    flat = [s for group in chosen for s in group]
    if not flat:
        raise eo.Unavailable(f"no Sentinel-2 scene under {cloud}% cloud in that year")

    def one(day):
        bands, clear = eo.read_s2(day, grid, ["red", "nir"])
        with np.errstate(all="ignore"):
            return np.where(clear, (bands["nir"] - bands["red"]) / (bands["nir"] + bands["red"]), np.nan).astype("float32")

    layers, cube = iter(eo.parallel([lambda d=d: one(d) for d in flat])), np.full((12, *grid.shape), np.nan, "float32")
    for i, group in enumerate(chosen):
        for _ in group:
            cube[i] = np.fmax(cube[i], next(layers))
    return cube, [f"{NAMES[m - 1]} {y}" for y, m in order], [[s["date"] for s in g] for g in chosen]


def fill(cube):
    """Straight line over months without a clear view, so that peaks can be counted."""
    import numpy as np
    flat = cube.reshape(12, -1).copy()
    good = np.isfinite(flat)
    before, after = np.maximum.accumulate(np.where(good, np.arange(12)[:, None], -1), 0), np.minimum.accumulate(np.where(good, np.arange(12)[:, None], 99)[::-1], 0)[::-1]
    lo, hi = np.where(before < 0, after, before), np.where(after > 11, before, after)
    column = np.arange(flat.shape[1])
    ok = good.any(0)
    lo, hi = np.clip(lo, 0, 11), np.clip(hi, 0, 11)
    a, b = flat[lo, column], flat[hi, column]
    share = np.where(hi > lo, (np.arange(12)[:, None] - lo) / np.maximum(hi - lo, 1), 0)
    return np.where(ok, a + (b - a) * share, np.nan).reshape(cube.shape)


def seasons(series, rise):
    """Number of separate green-ups: each must climb by `rise` from the low before it and fall back by as much, unless the year ends."""
    import numpy as np
    count = np.zeros(series.shape[1:], "uint8")
    low, high, up = series[0].copy(), series[0].copy(), np.zeros(series.shape[1:], bool)
    for v in series[1:]:
        low = np.where(up, low, np.fmin(low, v))
        start = ~up & (v - low >= rise)
        count += start.astype("uint8")
        up |= start
        high = np.where(start, v, np.where(up, np.fmax(high, v), v))
        ended = up & (high - v >= rise)
        up &= ~ended
        low = np.where(ended, v, low)
    return count


def describe(cube, crop, peak_min, rise):
    import numpy as np
    full = fill(cube)
    peak, low = np.nanmax(full, 0), np.nanmin(full, 0)
    enough = np.isfinite(cube).sum(0) >= 6
    active = crop & enough & (peak >= peak_min) & (peak - low >= rise)
    when = np.where(np.isfinite(peak), np.nanargmax(np.where(np.isfinite(full), full, -9), 0), 0)
    return {"full": full, "peak": peak, "enough": enough, "active": active, "when": when, "count": np.where(active, np.maximum(1, seasons(np.nan_to_num(full), rise)), 0)}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    eo.area_options(p, res=20, km=15)
    p.add_argument("--year", type=int, required=True)
    p.add_argument("--start", type=int, default=1, choices=range(1, 13), metavar="MONTH", help="first month of the 12 (default 1)")
    p.add_argument("--compare", type=int, metavar="YEAR", help="also measure this year and give the difference")
    p.add_argument("--peak", type=float, default=.45, help="NDVI a crop must reach (default 0.45)")
    p.add_argument("--rise", type=float, default=.2, help="NDVI a crop must gain over the year's low (default 0.2)")
    p.add_argument("--cloud", type=float, default=60, help="skip scenes cloudier than this percentage")
    p.add_argument("--scenes", type=int, default=3, help="clearest scenes used per month (default 3)")
    a = p.parse_args()
    import numpy as np
    grid = eo.grid_from(a)
    crop = eo.worldcover(grid) == 40
    if grid.mask is not None:
        crop &= grid.mask
    ha = lambda m: float(m.sum() * grid.pixel_ha)
    print(f"area {grid.describe()}; cropland in WorldCover 2021: {ha(crop):,.0f} ha")
    if ha(crop) < 20:
        raise eo.Unavailable("hardly any cropland in WorldCover here")
    results, cubes = {}, {}
    for year in [a.year] + ([a.compare] if a.compare else []):
        cube, labels, dates = monthly(grid, year, a.start, a.cloud, a.scenes)
        r = describe(cube, crop, a.peak, a.rise)
        seen = np.array([np.isfinite(m[crop]).mean() for m in cube])
        bounds = [ha(describe(cube, crop, a.peak + d, a.rise + d)["active"]) for d in (.05, -.05)]
        months = np.bincount(r["when"][r["active"]], minlength=12)
        double = 100 * (r["count"][r["active"]] >= 2).mean() if r["active"].any() else 0
        results[year] = {"active_ha": ha(r["active"]), "range_ha": bounds, "two_or_more_seasons_percent": float(double), "peak_months_ha": {l: float(n * grid.pixel_ha) for l, n in zip(labels, months)},
                         "median_ndvi": {l: (float(np.nanmedian(m[crop])) if s > .05 else None) for l, m, s in zip(labels, cube, seen)}, "clear_share": dict(zip(labels, seen.round(2).tolist())), "scenes": dates}
        cubes[year] = (cube, r, labels)
        top = sorted(range(12), key=lambda i: -months[i])[:3]
        print(f"{labels[0]} to {labels[-1]}: {ha(r['active']):,.0f} ha cropped at least once ({100 * ha(r['active']) / ha(crop):.0f}% of cropland); with thresholds 0.05 stricter or looser {bounds[0]:,.0f} to {bounds[1]:,.0f} ha")
        print(f"  greenest in {', '.join(f'{labels[i]} ({100 * months[i] / max(1, months.sum()):.0f}%)' for i in top)}; two or more seasons on {double:.0f}% of it")
        poor = [l for l, s in zip(labels, seen) if s < .3]
        if poor:
            print(f"  ! under 30% of cropland seen clearly in {', '.join(poor)}: a season that peaked then can be missed or misdated")
        if (~r["enough"][crop]).mean() > .1:
            print(f"  ! {100 * (~r['enough'][crop]).mean():.0f}% of cropland has under 6 clear months and is left out")
    cube, r, labels = cubes[a.year]
    credit = eo.CREDITS["s2"] + ". Cropland: " + eo.CREDITS["worldcover"]
    out = lambda name: os.path.join(a.out, name)
    layers = np.stack([r["count"], np.where(r["active"], r["when"] + 1, 0), crop]).astype("uint8")
    names = ["seasons counted", f"peak month, 1 = {labels[0]}", "cropland in WorldCover 2021"]
    if a.compare:
        both = r["enough"] & cubes[a.compare][1]["enough"] & crop
        now, then = r["active"] & both, cubes[a.compare][1]["active"] & both
        gained, lost = ha(now & ~then), ha(then & ~now)
        results["change"] = {"compared_ha": ha(both), "gained_ha": gained, "lost_ha": lost}
        print(f"{a.year} against {a.compare}, on {ha(both):,.0f} ha seen well in both: {ha(now) - ha(then):+,.0f} ha cropped ({gained:,.0f} ha gained, {lost:,.0f} ha lost)")
        layers, names = np.concatenate([layers, np.where(both, now * 2 + then * 1, 0)[None].astype("uint8")]), names + [f"1 = only {a.compare}, 2 = only {a.year}, 3 = both"]
    print("limits: does not say which crop. Orchards and plantations mapped as cropland can count as one long season; WorldCover's cropland is from 2021 and has errors of its own")
    eo.save_tif(out("crops.tif"), layers, grid, None, names, {"credit": credit})
    eo.save_tif(out("ndvi.tif"), cube, grid, np.nan, labels, {"credit": credit})
    with open(out("months.csv"), "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["month", "median_ndvi_of_cropland", "share_seen_clearly", "area_peaking_ha"])
        q = results[a.year]
        writer.writerows([[l, "" if q["median_ndvi"][l] is None else round(q["median_ndvi"][l], 3), q["clear_share"][l], round(q["peak_months_ha"][l], 1)] for l in labels])
    colours = {0: ("Cropland, not cropped or unclear", "#d9d9d9"), 1: ("One season", "#a6d96a"), 2: ("Two seasons", "#1b7837"), 3: ("Three or more", "#542788")}
    eo.save_maps(out("map.png"), [
        {"data": np.where(crop, np.minimum(r["count"], 3), np.nan), "title": "Seasons counted", "classes": colours},
        {"data": np.where(r["active"], r["when"] + 1, np.nan), "title": f"Month of peak greenness (1 = {labels[0]})", "unit": "month", "cmap": "viridis", "vmin": 1, "vmax": 12}],
        grid, f"Cropping {labels[0]} to {labels[-1]}: {results[a.year]['active_ha']:,.0f} ha", credit)
    eo.save_json(out("summary.json"), {"area": grid.bbox, "crs": grid.crs, "res_m": grid.res, "cropland_ha": ha(crop), "results": results, "settings": vars(a), "credit": credit})
    print(f"wrote crops.tif ndvi.tif months.csv map.png summary.json in {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(eo.run(main))
