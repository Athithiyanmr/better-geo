#!/usr/bin/env python3
"""Flood extent from Sentinel-1 radar, which sees through cloud: water that appeared between two periods.

  flood.py --at 76.45 9.45 --km 40 --before 2018-07-01 2018-08-05 --during 2018-08-15 2018-08-25

Compares passes of the same orbit, so terrain and viewing angle cancel out, then removes permanent water, steep slopes and tiny patches.
Needs scipy and matplotlib. Writes flood.tif, change.tif, map.png and summary.json.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import eo  # noqa: E402


def split_point(values, low, high):
    """Otsu's threshold inside plausible bounds, and how well it separates two groups (0-1)."""
    import numpy as np
    counts, edges = np.histogram(values, 256)
    centre = (edges[1:] + edges[:-1]) / 2
    w = np.cumsum(counts) / counts.sum()
    mean = np.cumsum(counts * centre) / counts.sum()
    with np.errstate(all="ignore"):
        between = (mean[-1] * w - mean) ** 2 / (w * (1 - w))
    between[(centre < low) | (centre > high) | ~np.isfinite(between)] = 0
    best = int(between.argmax())
    return float(np.clip(centre[best], low, high)), float(between[best] / values.var())


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    eo.area_options(p, res=30, km=30)
    p.add_argument("--before", nargs=2, required=True, metavar=("FROM", "TO"), help="dry period, close in season")
    p.add_argument("--during", nargs=2, required=True, metavar=("FROM", "TO"), help="flood period")
    p.add_argument("--pol", default="vv", choices=["vv", "vh"])
    p.add_argument("--orbit", help="relative orbit to use, e.g. 165 (default: the one that covers the area best)")
    p.add_argument("--drop", type=float, default=3, help="least fall in backscatter, in dB, to call a pixel flooded (default 3)")
    p.add_argument("--permanent", type=float, default=50, help="JRC water occurrence, in percent, that counts as permanent water")
    p.add_argument("--patch", type=float, default=1, help="smallest flood patch kept, in hectares")
    a = p.parse_args()
    import numpy as np
    from scipy import ndimage as nd
    grid = eo.grid_from(a)
    print(f"area {grid.describe()}")
    before, during = (eo.s1_scenes(grid.bbox, *period, covers=.2) for period in (a.before, a.during))
    shared = {}
    for orbit in {s["orbit"] for s in before} & {s["orbit"] for s in during}:
        if not a.orbit or orbit.split()[0] == a.orbit:
            shared[orbit] = min(max(s["covers"] for s in before if s["orbit"] == orbit), max(s["covers"] for s in during if s["orbit"] == orbit))
    if not shared:
        listing = lambda scenes: ", ".join(s["key"] for s in scenes) or "none"
        raise eo.Unavailable(f"no orbit was flown in both periods. Before: {listing(before)}. During: {listing(during)}. Widen a period")
    orbit = max(shared, key=shared.get)
    before = [s for s in before if s["orbit"] == orbit and s["covers"] >= .8 * shared[orbit]][-4:]
    during = [s for s in during if s["orbit"] == orbit and s["covers"] >= .8 * shared[orbit]]
    print(f"orbit {orbit} | before: {' '.join(s['date'] for s in before)} | during: {' '.join(s['date'] for s in during)}")

    def smooth(power):
        good = np.isfinite(power)
        total, weight = nd.uniform_filter(np.where(good, power, 0), 3), nd.uniform_filter(good.astype("float32"), 3)
        return np.where(good, total / np.maximum(weight, 1e-6), np.nan)

    grid.ground = eo.elevation(grid)
    layers = [smooth(power) for power in eo.parallel([lambda s=s: eo.read_s1(s, grid, a.pol) for s in before + during], 4)]
    db = lambda power: 10 * np.log10(np.maximum(power, 1e-5))
    dry = db(np.nanmedian(np.stack(layers[:len(before)]), 0))
    wet = db(np.nanmin(np.stack(layers[len(before):]), 0))  # the wettest look at each pixel
    seen = np.isfinite(dry) & np.isfinite(wet)
    if grid.mask is not None:
        seen &= grid.mask
    if seen.mean() < .05:
        raise eo.Unavailable("the chosen passes hardly cover the area")
    always = eo.water_occurrence(grid) >= a.permanent
    steep = nd.uniform_filter(eo.slope(grid), 3) > 5
    bounds = (-20, -13) if a.pol == "vv" else (-27, -19)
    limit, contrast = split_point(wet[seen], *bounds)
    least = max(1, round(a.patch / grid.pixel_ha))

    def flooded(threshold, drop):
        raw = seen & ~always & ~steep & (wet < threshold) & (dry - wet >= drop)
        patches, count = nd.label(nd.binary_closing(raw) & seen & ~always & ~steep, np.ones((3, 3)))
        big = np.bincount(patches.ravel(), minlength=count + 1) >= least
        big[0] = False
        return big[patches]

    water = flooded(limit, a.drop)
    ha = lambda m: float(m.sum() * grid.pixel_ha)
    spread = [ha(flooded(limit + t, a.drop + d)) for t, d in ((-1, .5), (1, -.5))]
    standing = seen & ~always & ~steep & (dry < limit)
    cover = eo.worldcover(grid)
    hit = {name: ha(water & (cover == code)) for code, name in eo.WORLDCOVER.items() if (water & (cover == code)).any()}
    edge = min(abs(limit - b) for b in bounds) < .1
    print(f"water threshold {limit:.1f} dB in {a.pol.upper()}, {'the usual limit' if edge else 'chosen from this scene'}; pixels must also fall by {a.drop:g} dB")
    print(f"newly flooded: {ha(water):,.0f} ha ({100 * ha(water) / ha(seen):.1f}% of the area seen). With the thresholds 1 dB stricter or looser: {spread[0]:,.0f} to {spread[1]:,.0f} ha")
    if hit:
        print("flooded land by 2021 cover: " + ", ".join(f"{k} {v:,.0f} ha" for k, v in sorted(hit.items(), key=lambda t: -t[1])[:5]))
    print(f"already water or as dark as water before: {ha(standing):,.0f} ha, not counted above")
    if ha(water) > 100 and ha(standing) > .5 * ha(water):
        print("! much of the area was already dark before. If that is an earlier flood or seasonal water, choose an earlier --before to count it")
    if contrast < .5:
        print("! water and land are not clearly separate in this scene: treat the extent as uncertain")
    print("misses: water under trees or crops, narrow streets between buildings, and any flood that drained before the pass. False hits: smooth wet sand or ploughed fields, and paddy that was flooded on purpose. To see the false alarm level here, run it once more on two periods with no flood")
    credit = "; ".join(eo.CREDITS[k] for k in ("s1", "water", "dem"))
    shown = np.where(water, 1, np.where(always & seen, 2, np.where(standing, 3, 0))).astype("uint8")
    out = lambda name: os.path.join(a.out, name)
    eo.save_tif(out("flood.tif"), shown, grid, 0, ["flood"], {"classes": '{"1": "flooded", "2": "permanent water", "3": "dark as water before"}', "credit": credit}, {1: (214, 96, 77), 2: (33, 102, 172), 3: (146, 197, 222)})
    eo.save_tif(out("change.tif"), (wet - dry).astype("float32"), grid, np.nan, ["change in backscatter, dB"])
    eo.save_maps(out("map.png"), [
        {"data": np.where(shown > 0, shown, np.nan), "title": "Flooded land", "classes": {1: ("Newly flooded", "#d6604d"), 2: ("Permanent water", "#2166ac"), 3: ("Dark as water before", "#92c5de")}},
        {"data": wet, "title": "Radar backscatter during the flood", "unit": f"{a.pol.upper()}, dB", "cmap": "gray", "vmin": -22, "vmax": -3},
        {"data": wet - dry, "title": "Change from before", "unit": "dB", "cmap": "RdBu", "vmin": -10, "vmax": 10}],
        grid, f"Flood extent, {' and '.join(sorted({during[0]['date'], during[-1]['date']}))}: {ha(water):,.0f} ha", credit)
    eo.save_json(out("summary.json"), {"area": grid.bbox, "crs": grid.crs, "res_m": grid.res, "orbit": orbit, "before": [s["date"] for s in before], "during": [s["date"] for s in during],
                                      "threshold_db": limit, "separation": contrast, "flooded_ha": ha(water), "range_ha": spread, "water_before_ha": ha(standing), "by_cover_ha": hit, "settings": vars(a), "credit": credit})
    print(f"wrote flood.tif change.tif map.png summary.json in {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(eo.run(main))
