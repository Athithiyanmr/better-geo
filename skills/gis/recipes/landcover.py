#!/usr/bin/env python3
"""Land cover map from Sentinel-2 seasons and your own labels, tested on places the model has not seen.

  landcover.py --at 79.81 12.00 --km 20 --year 2024 --labels fields.gpkg --class-col crop
  landcover.py --at 79.81 12.00 --year 2024 --labels worldcover        practice run, no labels needed

Labels: points or polygons in any vector file, or a CSV with lon, lat and the class column. Aim for 50 or more per class,
spread over the whole area. Writes classes.tif, confidence.tif, map.png and summary.json. For area figures with confidence
intervals continue with accuracy.py.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import eo  # noqa: E402

BANDS = ["blue", "green", "red", "nir", "swir16", "swir22"]


def seasonal(grid, year, seasons, cloud, per_season):
    """Median reflectance and indices for each season. Returns features, valid mask, names, and dates used."""
    import numpy as np
    features, names, dates = [], [], {}
    for season in seasons:
        wanted = eo.months(season)
        start = f"{year}-01-01" if min(wanted) == 1 and max(wanted) == 12 and len(wanted) < 12 else f"{year}-{min(wanted):02d}-01"
        days = eo.s2_scenes(grid.bbox, start, f"{year}-12-31", cloud, season, covers=.3)
        days = sorted(days, key=lambda d: (d["cloud"] - 30 * d["covers"]))[:per_season]
        if not days:
            print(f"! no scene under {cloud}% cloud for months {season}: season left out")
            continue
        dates[season] = sorted(d["date"] for d in days)
        stack = eo.parallel([lambda d=d: eo.read_s2(d, grid, BANDS) for d in days])
        with np.errstate(all="ignore"):
            median = {b: np.nanmedian(np.stack([np.where(clear, bands[b], np.nan) for bands, clear in stack]), 0) for b in BANDS}
            ratio = lambda a, b: (median[a] - median[b]) / (median[a] + median[b])
            layers = [median[b] for b in BANDS] + [ratio("nir", "red"), ratio("green", "nir"), ratio("swir16", "nir")]
        features += layers
        names += [f"{season}:{n}" for n in BANDS + ["ndvi", "ndwi", "ndbi"]]
    if not features:
        raise eo.Unavailable(f"no usable Sentinel-2 scene in {year}: raise --cloud")
    features = np.stack(features).astype("float32")
    return features, np.isfinite(features).all(0), names, dates


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    eo.area_options(p, res=20, km=15)
    p.add_argument("--year", type=int, required=True)
    p.add_argument("--labels", required=True, help="label file, or the word worldcover")
    p.add_argument("--class-col", default="class")
    p.add_argument("--seasons", nargs="+", default=["1-3", "4-6", "10-12"], help="month ranges; choose them to separate your classes (default 1-3 4-6 10-12)")
    p.add_argument("--cloud", type=float, default=40, help="skip scenes cloudier than this percentage")
    p.add_argument("--scenes", type=int, default=5, help="clearest scenes used per season (default 5)")
    p.add_argument("--block", type=float, default=1500, help="size in metres of the blocks held out for testing")
    p.add_argument("--seed", type=int, default=1)
    a = p.parse_args()
    import _learn
    grid = eo.grid_from(a)
    print(f"area {grid.describe()}")
    practice = a.labels == "worldcover"
    labels = _learn.from_worldcover(grid, 300, a.seed) if practice else _learn.from_file(a.labels, a.class_col, grid, a.seed)
    features, valid, names, dates = seasonal(grid, a.year, a.seasons, a.cloud, a.scenes)
    print("scenes: " + "; ".join(f"months {k}: {' '.join(d[5:] for d in v)}" for k, v in dates.items()) + f" | {100 * valid.mean():.0f}% of pixels clear in every season")
    result = _learn.classify(features, valid, labels, grid, a.out, a.block, a.seed, f"Land cover {a.year}", eo.CREDITS["s2"], not practice)
    eo.save_json(os.path.join(a.out, "summary.json"), {"area": grid.bbox, "crs": grid.crs, "res_m": grid.res, "year": a.year, "scenes": dates, "features": names,
                                                       **result, "labels_from": a.labels, "credit": eo.CREDITS["s2"]})
    print(f"wrote classes.tif confidence.tif map.png summary.json in {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(eo.run(main))
