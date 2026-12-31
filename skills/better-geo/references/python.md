# Python geospatial stack

## Which tool
| Need | Use |
|---|---|
| Vector up to a few million features | GeoPandas with pyogrio; `read_file(..., bbox=, columns=, use_arrow=True)` |
| Larger, or a remote GeoParquet | DuckDB spatial: push the bbox and column filter into the query |
| Raster windows and warps | rasterio |
| Raster cubes and time series | xarray with rioxarray and dask; load from STAC with odc-stac |
| Zonal statistics | exactextract: it weights partial pixels and is far faster than rasterstats |
| Clusters and spatial statistics | PySAL (`esda`, `libpysal`, `spreg`) |
| Networks | OSMnx to fetch, NetworkX or igraph to solve |

## Environment
Install the whole stack from one channel, conda-forge or pip wheels. Mixing them loads two copies of GDAL and causes most import and "PROJ database" errors. `geo.py env` shows the bundled GDAL versions.

## Speed and memory
- Reproject once. Use a spatial join (it has an index), not a double loop. `sindex.query` helps for custom logic.
- Read rasters in blocks (`src.block_windows()`), or open with `chunks=` aligned to the file's tiles.
- Read cloud-optimised GeoTIFFs in place with a window; do not download them. Before many remote reads: `GDAL_DISABLE_READDIR_ON_OPEN=EMPTY_DIR`, `GDAL_HTTP_MULTIRANGE=YES`, `VSI_CACHE=TRUE`.
- Store vectors as GeoParquet and rasters as COG with DEFLATE or ZSTD: predictor 2 for integers, 3 for floats.

## Correctness
- Mask nodata on read (`masked=True`), and cast integers to float32 before computing an index.
- Align grids before raster arithmetic (`rio.reproject_match`). Categorical data uses nearest or mode, never bilinear.
- `set_crs` labels, `to_crs` transforms. Using the wrong one moves the data.
- Check `is_valid` before an overlay; repair with `make_valid()` and compare total area before and after.
- Know what a value is before you add it. ERA5-Land hourly rain is a running total since 00 UTC (take the 00 UTC value, or `.diff`), IMERG is a rate (half-hourly mm/hr x 0.5), ERA5 monthly means are per day.
- People and other counts: `resampling=Resampling.sum` when the pixel size changes, then compare the total before and after.
- After any join, compare row counts: points on a shared edge match twice.
- Slope and distance need a projected CRS with vertical and horizontal units the same.

## Open data without an account
Recipes and `scripts/eo.py` already do all of this. In your own code:
```python
import pystac_client, odc.stac
items = pystac_client.Client.open('https://earth-search.aws.element84.com/v1').search(
    collections=['sentinel-2-c1-l2a'], bbox=BBOX, datetime=DATES,
    query={'eo:cloud_cover': {'lt': 30}}).item_collection()
ds = odc.stac.load(items, bands=['red', 'nir', 'scl'], bbox=BBOX, crs=UTM, resolution=10,
                   groupby='solar_day', chunks={'x': 2048, 'y': 2048})
clear = ds.scl.isin([4, 5, 6, 7])                 # vegetation, bare, water, unclassified
red = ds.red.where(clear & (ds.red > 0)) * 0.0001 - 0.1
```
**Sentinel-2 offset: it depends on the source.** Getting it wrong shifts every index without an error.

| Source and collection | Reflectance |
|---|---|
| Earth Search `sentinel-2-c1-l2a` | DN * 0.0001 - 0.1, every date. Has gaps (much of 2018, 2019 and 2022) |
| Earth Search `sentinel-2-l2a` | complete since 2017. DN * 0.0001, and subtract 0.1 only if `earthsearch:boa_offset_applied` is false and the baseline is 04.00 or later. Its `raster:bands` lists -0.1 on every item: do not trust it |
| Planetary Computer, Copernicus Data Space | DN * 0.0001, minus 0.1 from processing baseline 04.00 (25 January 2022) |
| Earth Engine `S2_SR_HARMONIZED` | DN * 0.0001 |

Landsat 8 and 9: Planetary Computer `landsat-c2-l2`, URLs signed with `planetary_computer.sign_inplace`; SR = DN * 0.0000275 - 0.2, ST in kelvin = DN * 0.00341802 + 149, clear where `qa_pixel & 0b11111 == 0`. Sentinel-1: `sentinel-1-grd` there is open, `sentinel-1-rtc` needs an account. On Earth Search, Landsat and Sentinel-1 are requester-pays.
