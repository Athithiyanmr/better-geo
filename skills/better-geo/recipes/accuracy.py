#!/usr/bin/env python3
"""Accuracy and area of any classified map, the way reviewers expect it (Olofsson et al. 2014, doi:10.1016/j.rse.2014.02.015).

  accuracy.py sample --map classes.tif --n 400 --out check.csv     1. random points within each map class
  (fill the empty 'reference' column with the class code you see in better imagery, without looking at the map)
  accuracy.py assess --map classes.tif --points check.csv          2. accuracies and areas, each with a 95% interval
"""
import argparse
import csv
import json
import math
import sys


def estimate(matrix, mapped):
    """Rows are map classes, columns reference classes, `mapped` the pixels of each map class. Returns estimates and 95% half-widths."""
    k, total = len(matrix), sum(mapped)
    n = [sum(row) for row in matrix]
    w = [m / total for m in mapped]
    p = [[w[i] * matrix[i][j] / n[i] for j in range(k)] for i in range(k)]
    column = [sum(p[i][j] for i in range(k)) for j in range(k)]
    user = [matrix[i][i] / n[i] for i in range(k)]
    producer = [p[j][j] / column[j] if column[j] else float("nan") for j in range(k)]
    half = lambda variance: 1.96 * math.sqrt(max(0, variance))
    out = {"overall": (sum(p[i][i] for i in range(k)), half(sum(w[i] ** 2 * user[i] * (1 - user[i]) / (n[i] - 1) for i in range(k)))), "classes": []}
    for j in range(k):
        size = sum(mapped[i] * matrix[i][j] / n[i] for i in range(k))
        others = sum(mapped[i] ** 2 * matrix[i][j] / n[i] * (1 - matrix[i][j] / n[i]) / (n[i] - 1) for i in range(k) if i != j)
        spread = (mapped[j] ** 2 * (1 - producer[j]) ** 2 * user[j] * (1 - user[j]) / (n[j] - 1) + producer[j] ** 2 * others) / size ** 2 if size else float("nan")
        share = half(sum((w[i] * p[i][j] - p[i][j] ** 2) / (n[i] - 1) for i in range(k)))
        out["classes"].append({"user": (user[j], half(user[j] * (1 - user[j]) / (n[j] - 1))), "producer": (producer[j], half(spread) if size else float("nan")),
                               "area_share": (column[j], share)})
    return out


def open_map(path):
    import numpy as np
    import rasterio
    src = rasterio.open(path)
    data = src.read(1)
    nodata = 0 if src.nodata is None else src.nodata
    codes, counts = np.unique(data[data != nodata], return_counts=True)
    if len(codes) > 60:
        raise SystemExit(f"{len(codes)} different values: this does not look like a classified map")
    names = {int(k): v for k, v in json.loads(src.tags().get("classes", "{}")).items()}
    return src, data, [int(c) for c in codes], [int(c) for c in counts], names


def sample(a):
    import numpy as np
    from rasterio.warp import transform
    src, data, codes, counts, names = open_map(a.map)
    rng, floor = np.random.default_rng(a.seed), min(50, a.n // len(codes))
    rest = max(0, a.n - floor * len(codes))
    table = []
    for code, count in zip(codes, counts):
        r, c = np.nonzero(data == code)
        pick = rng.choice(len(r), min(len(r), floor + round(rest * count / sum(counts))), replace=False)
        x, y = src.transform * (c[pick] + .5, r[pick] + .5)
        lon, lat = transform(src.crs, "EPSG:4326", x.tolist(), y.tolist())
        table += [[f"{u:.6f}", f"{v:.6f}", code] for u, v in zip(lon, lat)]
        print(f"{code} {names.get(code, '')}: {len(pick)} points for {100 * count / sum(counts):.1f}% of the map")
    order = rng.permutation(len(table))
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "lon", "lat", "map", "reference"])
        writer.writerows([[i + 1, *table[k], ""] for i, k in enumerate(order)])
    print(f"wrote {len(table)} points in random order to {a.out}; fill 'reference' with the class code. Hide 'map' while labelling")
    return 0


def assess(a):
    src, _, codes, counts, names = open_map(a.map)
    with open(a.points, newline="", encoding="utf-8-sig") as f:
        rows = [(int(r["map"]), int(r["reference"])) for r in csv.DictReader(f) if (r["reference"] or "").strip()]
    strange = sorted({v for pair in rows for v in pair} - set(codes))
    if strange:
        raise SystemExit(f"codes {strange} are not classes of the map ({codes})")
    matrix = [[sum(1 for m, r in rows if m == i and r == j) for j in codes] for i in codes]
    thin = [names.get(c, c) for c, row in zip(codes, matrix) if sum(row) < 2]
    if thin:
        raise SystemExit(f"need at least two labelled points in every map class; too few in {thin}")
    result = estimate(matrix, counts)
    metres = src.crs is not None and src.crs.is_projected
    total = sum(counts) * abs(src.transform.a * src.transform.e) / 1e4
    print(f"{len(rows)} points. Overall accuracy {100 * result['overall'][0]:.1f}% ± {100 * result['overall'][1]:.1f}")
    print("class | user's accuracy | producer's accuracy | " + ("area by counting pixels | area corrected for map errors (ha)" if metres else "share of area corrected for map errors (%)"))
    for i, (code, c) in enumerate(zip(codes, result["classes"])):
        two = lambda v, f=100: f"{f * v[0]:,.1f} ± {f * v[1]:,.1f}"
        area = f"{total * counts[i] / sum(counts):,.1f} | {two(c['area_share'], total)}" if metres else two(c["area_share"])
        print(f"{code} {names.get(code, '')} | {two(c['user'])} | {two(c['producer'])} | {area}")
    small = [str(names.get(c, c)) for c, row in zip(codes, matrix) if sum(row) < 50]
    if small:
        print("! under 50 points in: " + ", ".join(small) + ". Their intervals are wide and approximate")
    print("± is a 95% confidence interval. Report the corrected area, not the pixel count" + ("" if metres else ". The map is in degrees: reproject it to an equal-area CRS for hectares"))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"codes": codes, "names": names, "matrix_rows_are_map": matrix, "mapped_pixels": counts, **result}, f, indent=1)
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="step", required=True)
    one = s.add_parser("sample")
    one.add_argument("--map", required=True)
    one.add_argument("--n", type=int, default=400)
    one.add_argument("--out", default="check.csv")
    one.add_argument("--seed", type=int, default=1)
    two = s.add_parser("assess")
    two.add_argument("--map", required=True)
    two.add_argument("--points", required=True)
    two.add_argument("--json", help="also save the result here")
    a = p.parse_args()
    return sample(a) if a.step == "sample" else assess(a)


if __name__ == "__main__":
    sys.exit(main())
