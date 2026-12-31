# GeoAI

## Start simple
Random forest or gradient boosting on a good seasonal composite is the baseline. Report it even when a deep model wins. Go deep when texture or shape matters (buildings, fields, ships) and you have thousands of labels, or a pretrained model.

## Validation decides whether the result is true
- Neighbouring pixels are near copies. A random split measures memory, not skill.
- Split by group: polygon, tile, spatial block or region. Make blocks larger than the range of spatial autocorrelation (read it from a variogram).
- To claim it works elsewhere or in another year, hold out a whole region or year.
- Tune inside the training folds only, and compute normalisation statistics from training data only.
- Show where the model is extrapolating: area of applicability, Meyer and Pebesma 2021, doi:10.1111/2041-210X.13650.

```python
gdf = gdf.to_crs(gdf.estimate_utm_crs())
c = gdf.geometry.centroid
groups = (c.x // BLOCK_M).astype(int).astype(str) + '_' + (c.y // BLOCK_M).astype(int).astype(str)
scores = cross_val_score(model, X, y, groups=groups, cv=GroupKFold(5), scoring='f1_macro')
```

## Pretrained options (open the model card before use: input order and licence matter)
| Option | Inputs | Licence |
|---|---|---|
| AlphaEarth embeddings, open copy (`recipes/geoai.py`, no account) or Earth Engine | none: 64 bands a year at 10 m, 2017-2025 | CC-BY 4.0, attribution text required |
| Prithvi-EO-2.0 (IBM, NASA) | HLS 30 m: blue, green, red, narrow NIR, SWIR1, SWIR2; one or more dates | Apache-2.0 |
| TerraMind 1.0 (IBM, ESA) | Sentinel-2 L1C or L2A, Sentinel-1 GRD or RTC, DEM, RGB | Apache-2.0 |
| OlmoEarth v1.1 (Ai2) | Sentinel-1, Sentinel-2, Landsat, time series | OlmoEarth Artifact License: read the terms |

TerraTorch fine-tunes Prithvi and TerraMind from a config file. TorchGeo supplies datasets, samplers and sensor weights.

**Few labels?** Start with embeddings: no GPU, no imagery to prepare, no clouds. `recipes/geoai.py` does four jobs on an area of about 10 to 20 km:

| Job | Command |
|---|---|
| Map classes from about 50 to 100 labels each | `classify --labels file --class-col name --year 2024` |
| Find places like an example (quarries, ponds, plantations) | `similar --like LON LAT --year 2024` |
| Find where land changed, with a list of places to check | `change --years 2018 2024` |
| Group the land when there are no labels | `cluster --k 8 --year 2024` |

In your own code use `eo.embeddings(grid, year)`. Use all 64 bands together. Vectors have length 1: compare with a dot product, and normalise again after averaging. Embeddings describe a whole year, so they cannot date an event or map a flood. For objects smaller than about 20 m (single buildings, trees) use higher-resolution imagery and a segmentation model.

## Common failures
- Bands in the wrong order, or reflectance scaled 0-10000 where the model expects its own mean and standard deviation. Nothing errors; accuracy is just poor.
- Rare class ignored: use Dice or focal loss, sample tiles by class, report per-class IoU.
- Seams between tiles: predict with overlap and keep only the centre of each tile.
- Labels shifted from the imagery by a few metres, or from a different year. Look at 50 at random.
- Vectorised output is jagged: simplify, regularise, and drop pieces below the minimum mapping unit.
