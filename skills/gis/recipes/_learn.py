"""Classification shared by landcover.py and geoai.py: labels, spatially separated validation, prediction."""
import csv
import json
import os

import numpy as np

import eo

PALETTE = ["#1b7837", "#e6ab02", "#d6604d", "#4393c3", "#b2abd2", "#8c510a", "#80cdc1", "#c51b7d", "#7f7f7f", "#a6d96a", "#542788", "#f4a582"]
WORLDCOVER_COLOURS = {10: "#1b7837", 20: "#c2a13a", 30: "#d9ef8b", 40: "#e78ac3", 50: "#d73027", 60: "#bdbdbd", 70: "#f0f0f0", 80: "#2166ac", 90: "#35978f",
                      95: "#00cf75", 100: "#c7b8a0"}


def from_worldcover(grid, per_class, seed):
    """Practice labels: random pixels whose neighbours share the class. Only as right as WorldCover is."""
    from scipy.ndimage import maximum_filter, minimum_filter
    cover, rng = eo.worldcover(grid), np.random.default_rng(seed)
    pure = maximum_filter(cover, 3) == minimum_filter(cover, 3)
    if grid.mask is not None:
        pure &= grid.mask
    rows, cols, names = [], [], []
    for code, name in eo.WORLDCOVER.items():
        r, c = np.nonzero(pure & (cover == code))
        if len(r) < 50:
            continue
        pick = rng.choice(len(r), min(per_class, len(r)), replace=False)
        rows.append(r[pick]), cols.append(c[pick]), names.extend([name] * len(pick))
    if len(rows) < 2:
        raise eo.Unavailable("fewer than two WorldCover classes in this area")
    return np.concatenate(rows), np.concatenate(cols), np.array(names), None


def from_file(path, column, grid, seed, per_polygon=60):
    """Points or polygons with a class column; or a CSV with lon, lat and that column. Returns rows, columns, classes, polygon number."""
    if path.lower().endswith(".csv"):
        with open(path, newline="", encoding="utf-8-sig") as f:
            table = [r for r in csv.DictReader(f) if (r.get(column) or "").strip()]
        if not table or "lon" not in table[0] or "lat" not in table[0]:
            raise SystemExit(f"{path} needs the columns lon, lat and {column}")
        hit = [(grid.xy(float(r["lon"]), float(r["lat"])), r[column].strip()) for r in table]
        hit = [(rc, name, None) for rc, name in hit if rc]
    else:
        import geopandas
        from rasterio.features import rasterize
        shapes = geopandas.read_file(path)
        if column not in shapes.columns:
            raise SystemExit(f"no column '{column}' in {path}; it has {', '.join(c for c in shapes.columns if c != 'geometry')}")
        shapes, rng, hit = shapes[shapes[column].notna()].to_crs(grid.crs), np.random.default_rng(seed), []
        for number, (shape, name) in enumerate(zip(shapes.geometry, shapes[column])):
            if shape is None or shape.is_empty:
                continue
            if shape.geom_type == "Point":
                col, row = ~grid.transform * (shape.x, shape.y)
                if 0 <= row < grid.shape[0] and 0 <= col < grid.shape[1]:
                    hit.append(((int(row), int(col)), str(name), None))
                continue
            r, c = np.nonzero(rasterize([(shape, 1)], grid.shape, transform=grid.transform, dtype="uint8"))
            pick = rng.permutation(len(r))[:per_polygon]
            hit += [((r[i], c[i]), str(name), number) for i in pick]
    if not hit:
        raise SystemExit("no label falls inside the area")
    where = np.array([h[0] for h in hit])
    numbers = None if all(h[2] is None for h in hit) else np.array([-1 - i if h[2] is None else h[2] for i, h in enumerate(hit)])
    return where[:, 0], where[:, 1], np.array([h[1] for h in hit]), numbers


def blocks(rows, cols, polygons, grid, block_m):
    """Group number for each sample, so that neighbours, and pixels of one polygon, never sit on both sides of a test."""
    size = max(1, block_m / grid.res)
    y, x = rows.astype(float), cols.astype(float)
    if polygons is not None:
        for number in np.unique(polygons):
            same = polygons == number
            y[same], x[same] = y[same].mean(), x[same].mean()
    return (y // size).astype(int) * 100_000 + (x // size).astype(int)


def classify(features, valid, labels, grid, out, block_m, seed, title, credit, reference_is_truth):
    """Train, test on held-out blocks, map the whole area. `features` is (n, rows, cols)."""
    from sklearn.dummy import DummyClassifier
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.metrics import confusion_matrix, f1_score
    from sklearn.model_selection import StratifiedGroupKFold, cross_val_predict
    rows, cols, names, polygons = labels
    keep = valid[rows, cols]
    rows, cols, names = rows[keep], cols[keep], names[keep]
    polygons = polygons[keep] if polygons is not None else None
    classes, y = np.unique(names, return_inverse=True)
    counts = np.bincount(y, minlength=len(classes)) if len(y) else []
    if len(classes) < 2:
        raise SystemExit("need labels of at least two classes on cloud-free pixels")
    x, groups = features[:, rows, cols].T, blocks(rows, cols, polygons, grid, block_m)
    model = RandomForestClassifier(300, min_samples_leaf=2, class_weight="balanced_subsample", n_jobs=-1, random_state=seed)
    spread = min(len(np.unique(groups[y == k])) for k in range(len(classes)))
    result = {"labels": {c: int(n) for c, n in zip(classes, counts)}, "block_m": block_m, "blocks": int(len(np.unique(groups)))}
    word = "accuracy" if reference_is_truth else "agreement with WorldCover (not accuracy)"
    print(f"labels: {', '.join(f'{c} {n}' for c, n in zip(classes, counts))} in {result['blocks']} blocks of {block_m / 1000:g} km")
    if spread < 2:
        few = classes[[len(np.unique(groups[y == k])) for k in range(len(classes))].index(spread)]
        print(f"! NOT VALIDATED: '{few}' occurs in a single block. Add labels in other places, or use a smaller --block")
    else:
        folds = StratifiedGroupKFold(min(5, spread), shuffle=True, random_state=seed)
        guess = cross_val_predict(model, x, y, groups=groups, cv=folds)
        chance = cross_val_predict(DummyClassifier(strategy="most_frequent"), x, y, groups=groups, cv=folds)
        per_class = f1_score(y, guess, average=None, labels=range(len(classes)), zero_division=0)
        result |= {"overall": float((guess == y).mean()), "majority_guess": float((chance == y).mean()), "f1": dict(zip(classes, per_class.round(3).tolist())),
                   "confusion_rows_are_labels": confusion_matrix(y, guess, labels=range(len(classes))).tolist()}
        print(f"{word}, on blocks the model never saw: {100 * result['overall']:.1f}% (always guessing the largest class: {100 * result['majority_guess']:.1f}%)")
        print("F1 by class: " + ", ".join(f"{c} {v:.2f}" for c, v in zip(classes, per_class)))
        if per_class.min() < .6:
            worst = int(per_class.argmin())
            row = np.array(result["confusion_rows_are_labels"][worst])
            row[worst] = -1
            print(f"! weakest class: {classes[worst]}, most often mapped as {classes[row.argmax()]}")
    model.fit(x, y)
    code = np.zeros(grid.shape, "uint8")
    sure = np.full(grid.shape, np.nan, "float32")
    inside = valid if grid.mask is None else valid & grid.mask
    r, c = np.nonzero(inside)
    for i in range(0, len(r), 400_000):
        p = model.predict_proba(features[:, r[i:i + 400_000], c[i:i + 400_000]].T)
        code[r[i:i + 400_000], c[i:i + 400_000]] = p.argmax(1) + 1
        sure[r[i:i + 400_000], c[i:i + 400_000]] = p.max(1)
    share = np.bincount(code[code > 0], minlength=len(classes) + 1)[1:] / max(1, (code > 0).sum())
    result["mapped_share"] = dict(zip(classes, share.round(4).tolist()))
    print("share of the mapped area (pixel counts, biased by map errors): " + ", ".join(f"{c} {100 * v:.1f}%" for c, v in zip(classes, share)))
    known = {n: WORLDCOVER_COLOURS[k] for k, n in eo.WORLDCOVER.items()}
    colours = {i + 1: (n, known.get(n, PALETTE[i % len(PALETTE)])) for i, n in enumerate(classes)}
    table = {k: tuple(int(v[1][j:j + 2], 16) for j in (1, 3, 5)) for k, v in colours.items()}
    eo.save_tif(os.path.join(out, "classes.tif"), code, grid, 0, ["class"], {"classes": json.dumps({k: v[0] for k, v in colours.items()}), "credit": credit}, table)
    eo.save_tif(os.path.join(out, "confidence.tif"), sure, grid, np.nan, ["share of trees that agree"])
    eo.save_maps(os.path.join(out, "map.png"), [
        {"data": np.where(code > 0, code, np.nan), "title": "Class", "classes": colours},
        {"data": sure, "title": "Share of trees that agree", "unit": "share", "vmin": 0, "vmax": 1}], grid, title, credit)
    return result
