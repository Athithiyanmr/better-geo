# Troubleshooting

Method: get the full message, then the smallest input that still fails, then test the likeliest cause. Do not change several things at once. For a wrong result with no error, check in this order: CRS, axis order, nodata, scale and offset, dates, extent overlap.

## Earth Engine
| Message | Cause and fix |
|---|---|
| User memory limit exceeded | Too much in one tile: fewer bands or images, `tileScale=4` or more, export an intermediate, split the region |
| Computation timed out | Interactive limit: export it, or simplify |
| Too many pixels in the region | Pass a sensible `scale` and `maxPixels`; avoid `bestEffort` for reported figures |
| Too many concurrent aggregations | Many reducers or charts at once: combine them, or run in sequence |
| Image.select: Pattern 'X' did not match any bands | Wrong name (`dataset ID`), or an empty collection: check `size()` |
| Parameter 'image' is required and may not be null | `first()` on an empty collection |
| Element.get / X is not a function | Lost type after `map` or `get`: cast it, as in `ee.Image(x)`, `ee.Number(x)` |
| Client-side if or loop ignores an ee value | `if (eeObject)` is always true: use `ee.Algorithms.If`, or better a filter or `where` |
| no project found, or not registered | `ee.Initialize(project=…)`; enable the API and register the project |
| Collection query aborted after 5000 elements | You printed a collection: aggregate, or `limit()` |
| Blank map | Wrong min and max for the data's scale, everything masked, or no image there |

## Python
| Symptom | Cause and fix |
|---|---|
| PROJ: proj.db not found, or DLL load failed | Two GDAL or PROJ installs: rebuild from one channel; unset stray `PROJ_LIB`, `PROJ_DATA`, `GDAL_DATA` |
| Points land in the ocean or on the wrong continent | x and y swapped: `always_xy=True`, `points_from_xy(lon, lat)` |
| Join or clip returns nothing | CRS differ, or extents do not overlap: print both `crs` and `total_bounds` |
| TopologyException | Invalid geometry: `make_valid()`; try `set_precision` |
| NDVI beyond -1 to 1, or huge values | Unsigned integer wrap-around: cast to float32; apply scale and offset |
| Mean of -9999, or everything black | nodata not declared or not masked |
| Raster shifted by half a pixel | Pixel centre against corner: build the transform with `from_bounds` or check `rio.transform()` |
| MemoryError | Read windows, use dask chunks, or fewer columns |
| Shapefile names cut at 10 characters, text garbled | Format limits: use GeoPackage or GeoParquet |
