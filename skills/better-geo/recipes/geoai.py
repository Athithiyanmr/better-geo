#!/usr/bin/env python3
"""GeoAI without a GPU or Earth Engine: Google's AlphaEarth satellite embeddings, 64 numbers per 10 m pixel for each year 2017 to 2025.

  geoai.py classify --at 79.81 12.0 --km 10 --year 2024 --labels fields.csv --class-col crop    map classes from few labels
  geoai.py similar  --at 79.81 12.0 --km 10 --year 2024 --like 79.80 12.01 --like 79.77 11.98   find places like these
  geoai.py change   --at 79.81 12.0 --km 10 --years 2018 2024                                   find where the land changed
  geoai.py cluster  --at 79.81 12.0 --km 10 --year 2024 --k 8                                   group the land without labels

Needs pyarrow, scipy, scikit-learn and matplotlib. Writes a GeoTIFF, map.png and summary.json (and places.csv for similar and change).
"""
import argparse
import csv
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import eo  # noqa: E402


def places(mask, score, grid, least_ha, path, top=50):
    """The largest patches of a mask, with coordinates, so that someone can go and look."""
    import numpy as np
    from rasterio.warp import transform
    from scipy import ndimage as nd
    patches, count = nd.label(nd.binary_opening(mask, np.ones((2, 2))), np.ones((3, 3)))
    if not count:
        return []
    index = np.arange(1, count + 1)
    size, strength = np.bincount(patches.ravel(), minlength=count + 1)[1:] * grid.pixel_ha, nd.mean(score, patches, index)
    order = [i for i in np.argsort(-size) if size[i] >= least_ha][:top]
    spot = nd.maximum_position(nd.distance_transform_edt(patches > 0), patches, [i + 1 for i in order]) if order else []
    xy = [grid.transform * (c + .5, r + .5) for r, c in spot]
    lon, lat = transform(grid.crs, "EPSG:4326", [v[0] for v in xy], [v[1] for v in xy]) if xy else ([], [])
    rows = [{"lon": round(x, 5), "lat": round(y, 5), "ha": round(float(size[i]), 1), "score": round(float(strength[i]), 3)} for i, x, y in zip(order, lon, lat)]
    if rows:
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    return rows


def show(rows, word):
    for r in rows[:5]:
        print(f"  {r['lat']}, {r['lon']}: {r['ha']:,} ha, {word} {r['score']}")


def similar(a, grid):
    import numpy as np
    v = eo.embeddings(grid, a.year)
    examples = []
    for lon, lat in a.like:
        spot = grid.xy(lon, lat)
        if spot is None:
            raise SystemExit(f"example {lon} {lat} is outside the area")
        r, c = spot
        window = v[:, max(0, r - 1):r + 2, max(0, c - 1):c + 2].reshape(64, -1)
        window = window[:, np.isfinite(window[0])].mean(1)
        examples.append(window / np.linalg.norm(window))
    score = np.nanmax(np.stack([np.einsum("i,ijk->jk", e, v) for e in examples]), 0)  # closest example counts
    if grid.mask is not None:
        score[~grid.mask] = np.nan
    if len(examples) > 1:
        pairs = [float(x @ y) for i, x in enumerate(examples) for y in examples[i + 1:]]
        print(f"your {len(examples)} examples match each other at {min(pairs):.2f} to {max(pairs):.2f}" + ("; some differ a lot, so the map mixes several kinds of place" if min(pairs) < .6 else ""))
    limit = a.least if a.least else max(.7, float(np.nanpercentile(score, 95)))
    hit = np.nan_to_num(score, nan=-1) >= limit
    rows = places(hit, score, grid, a.patch, os.path.join(a.out, "places.csv"))
    how = "" if a.least else " (cut-off chosen to keep the best 5%, set your own with --least)"
    print(f"similarity of {limit:.2f} or more{how}: {hit.sum() * grid.pixel_ha:,.0f} ha ({100 * hit.sum() / np.isfinite(score).sum():.1f}% of the area). Largest patches:")
    show(rows, "similarity")
    print("limits: similarity ranks places, it is not a probability. Look at 20 of places.csv in recent imagery, then add good and bad examples and use classify")
    eo.save_tif(os.path.join(a.out, "similarity.tif"), score.astype("float32"), grid, np.nan, ["similarity, 1 = same"], {"credit": eo.CREDITS["aef"]})
    panels = [{"data": score, "title": "Similarity to the examples", "unit": "cosine similarity", "vmin": max(0, float(np.nanpercentile(score, 2))), "vmax": 1},
              {"data": np.where(hit, 1, np.nan), "title": "Best matches", "classes": {1: (f"Similarity {limit:.2f} or more", "#d6604d")}}]
    return panels, f"Places like the examples, {a.year}", {"threshold": limit, "matched_ha": float(hit.sum() * grid.pixel_ha), "places": rows}


def change(a, grid):
    import numpy as np
    first, last = (eo.embeddings(grid, y) for y in a.years)
    score = 1 - np.einsum("ijk,ijk->jk", first, last)
    if grid.mask is not None:
        score[~grid.mask] = np.nan
    good = score[np.isfinite(score)]
    middle = float(np.median(good))
    noise = float(np.median(np.abs(good - middle))) * 1.4826
    limit = a.least if a.least else max(.2, middle + 4 * noise)
    hit = np.nan_to_num(score, nan=-1) >= limit
    rows = places(hit, score, grid, a.patch, os.path.join(a.out, "places.csv"))
    cover = eo.worldcover(grid)
    where = {n: float((hit & (cover == k)).sum() * grid.pixel_ha) for k, n in eo.WORLDCOVER.items() if (hit & (cover == k)).any()}
    print(f"usual change between {a.years[0]} and {a.years[1]}: {middle:.2f}; flagged above {limit:.2f}: {hit.sum() * grid.pixel_ha:,.0f} ha ({100 * hit.sum() / good.size:.1f}% of the area)")
    print("flagged land by 2021 cover: " + ", ".join(f"{k} {v:,.0f} ha" for k, v in sorted(where.items(), key=lambda t: -t[1])[:5]))
    print("largest patches:")
    show(rows, "change")
    print("limits: it finds where, not what. A different crop, water level or a wet year also scores. Check places.csv in imagery of both years before you report an area")
    eo.save_tif(os.path.join(a.out, "change.tif"), score.astype("float32"), grid, np.nan, ["change, 0 = same"], {"credit": eo.CREDITS["aef"]})
    panels = [{"data": score, "title": "Change in the embedding", "unit": "1 - cosine similarity", "cmap": "magma", "vmin": 0, "vmax": float(np.percentile(good, 99))},
              {"data": np.where(hit, 1, np.nan), "title": "Flagged as changed", "classes": {1: (f"Change {limit:.2f} or more", "#d6604d")}}]
    return panels, f"Land change {a.years[0]} to {a.years[1]}", {"threshold": limit, "usual_change": middle, "flagged_ha": float(hit.sum() * grid.pixel_ha), "by_cover_ha": where, "places": rows}


def cluster(a, grid):
    import numpy as np
    from sklearn.cluster import MiniBatchKMeans
    import _learn
    v = eo.embeddings(grid, a.year)
    good = np.isfinite(v[0]) if grid.mask is None else np.isfinite(v[0]) & grid.mask
    x = v[:, good].T
    pick = np.random.default_rng(a.seed).choice(len(x), min(50_000, len(x)), replace=False)
    model = MiniBatchKMeans(a.k, n_init=5, random_state=a.seed, batch_size=4096).fit(x[pick])
    label = np.zeros(grid.shape, "uint8")
    label[good] = model.predict(x) + 1
    cover, names, table = eo.worldcover(grid), {}, []
    for k in range(1, a.k + 1):
        here = cover[(label == k) & (cover > 0)]
        top = sorted(((float((here == c).mean()), n) for c, n in eo.WORLDCOVER.items()), reverse=True)[:2] if here.size else [(0, "?"), (0, "?")]
        names[k] = f"{k}: {top[0][1]} {top[0][0]:.0%}"
        table.append({"group": k, "ha": float((label == k).sum() * grid.pixel_ha), "mostly": top[0][1], "share": top[0][0], "then": top[1][1], "then_share": top[1][0]})
        print(f"  group {k}: {table[-1]['ha']:,.0f} ha, in WorldCover {top[0][1]} {top[0][0]:.0%}, {top[1][1]} {top[1][0]:.0%}")
    print("limits: groups are not classes. Name them by looking at imagery, and merge or split by changing --k")
    colours = {k: (n, _learn.PALETTE[(k - 1) % len(_learn.PALETTE)]) for k, n in names.items()}
    eo.save_tif(os.path.join(a.out, "groups.tif"), label, grid, 0, ["group"], {"credit": eo.CREDITS["aef"]})
    return [{"data": np.where(label > 0, label, np.nan), "title": "Group, and its main WorldCover class", "classes": colours}], f"Groups of similar land, {a.year}", {"groups": table}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    tasks = p.add_subparsers(dest="task", required=True)
    for name in ("classify", "similar", "change", "cluster"):
        s = tasks.add_parser(name)
        eo.area_options(s, res=10, km=10)
        if name == "change":
            s.add_argument("--years", nargs=2, type=int, required=True, metavar=("FIRST", "LAST"))
        else:
            s.add_argument("--year", type=int, required=True)
        if name in ("similar", "change"):
            s.add_argument("--least", type=float, help="score that counts as a hit (default: worked out from the area)")
            s.add_argument("--patch", type=float, default=.5, help="smallest patch listed, in hectares")
        if name == "similar":
            s.add_argument("--like", nargs=2, type=float, action="append", required=True, metavar=("LON", "LAT"), help="example place; repeat for more")
        if name == "cluster":
            s.add_argument("--k", type=int, default=8)
        if name == "classify":
            s.add_argument("--labels", required=True, help="label file (points, polygons, or CSV with lon, lat), or the word worldcover for a practice run")
            s.add_argument("--class-col", default="class")
            s.add_argument("--block", type=float, default=1000, help="size in metres of the blocks held out for testing")
        s.add_argument("--seed", type=int, default=1)
    a = p.parse_args()
    import numpy as np
    grid = eo.grid_from(a, 6e6)
    print(f"area {grid.describe()}")
    if a.task == "classify":
        import _learn
        practice = a.labels == "worldcover"
        labels = _learn.from_worldcover(grid, 100, a.seed) if practice else _learn.from_file(a.labels, a.class_col, grid, a.seed)
        v = eo.embeddings(grid, a.year)
        result = _learn.classify(v, np.isfinite(v[0]), labels, grid, a.out, a.block, a.seed, f"Classes from satellite embeddings, {a.year}", eo.CREDITS["aef"], not practice)
        written = "classes.tif confidence.tif"
    else:
        panels, title, result = {"similar": similar, "change": change, "cluster": cluster}[a.task](a, grid)
        eo.save_maps(os.path.join(a.out, "map.png"), panels, grid, title, eo.CREDITS["aef"])
        written = {"similar": "similarity.tif places.csv", "change": "change.tif places.csv", "cluster": "groups.tif"}[a.task]
    eo.save_json(os.path.join(a.out, "summary.json"), {"area": grid.bbox, "crs": grid.crs, "res_m": grid.res, **result, "settings": vars(a), "credit": eo.CREDITS["aef"]})
    print(f"wrote {written} map.png summary.json in {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(eo.run(main))
