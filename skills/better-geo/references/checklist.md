# Script checklist, for when `geo.py` cannot run

Each line is a mistake that gives a wrong result without an error. Compare every line with the script. Report only what you find in it.

## Place and area
- Area, distance or buffer in EPSG:4326 is in degrees. In EPSG:3857 areas are 1/cos(latitude)² too large: 4% at 12°, 36% at 31°, 4 times at 60°. Use the local UTM zone or an equal-area CRS.
- `set_crs` only labels the data; `to_crs` moves it. `to_crs`, `make_valid` and similar return a new object: is the result kept?
- x is longitude. `points_from_xy(lon, lat)`; `Transformer.from_crs(..., always_xy=True)`.
- A raster and a vector are combined: do both have the same CRS?
- A spatial join can match one feature twice. Compare row counts before summing.

## What a pixel holds
- **Running totals.** ERA5-Land hourly rain, runoff, evaporation and radiation add up since 00 UTC. Adding the hours gives about 12 times too much. In Earth Engine use the `_hourly` bands or `DAILY_AGGR`; elsewhere use the 00 UTC value (the day before) or differences. ERA5 hourly is not like this: its hours can be added.
- **Rates.** Multiply by the length of the step. IMERG half-hourly mm/hr x 0.5. TRMM 3B42 x 3. GLDAS kg/m²/s x 10800. IMERG and TRMM monthly x hours in the month. ERA5 monthly means are per day: x days in the month. GSMaP hourly and CHIRPS can be added as they are.
- **Counts** (WorldPop, GHS-POP, HRSL, LandScan). Sum at the dataset's own pixel size. A coarser scale averages: 100 m people summed at 1000 m come out about 100 times too low. A finer one copies: too high by the same rule. When resampling, use sum.
- **Densities** (people per km²): multiply by pixel area before adding.
- **Classes**: resample with nearest or mode, never bilinear.
- nodata: is it masked before a mean or sum? Are integers cast to float before (a-b)/(a+b)?

## Sentinel-2 offset, which depends on the source
- Earth Search `sentinel-2-l2a`: already applied to nearly all scenes. Subtracting 0.1 again is wrong. Check `earthsearch:boa_offset_applied`.
- Earth Search `sentinel-2-c1-l2a`: always DN x 0.0001 - 0.1.
- Planetary Computer and Copernicus: subtract 0.1 only from processing baseline 04.00 (25 January 2022).
- Earth Engine: use `S2_SR_HARMONIZED`, with no offset. `S2_SR` is deprecated.

## Landsat
- Collection 2 Level 2: SR = DN x 0.0000275 - 0.2; ST in kelvin = DN x 0.00341802 + 149. Raw DN gives a wrong NDVI. Collection 1 is retired.
- Red and near-infrared are bands 3 and 4 on Landsat 4 to 7, bands 4 and 5 on 8 and 9.
- Surface temperature is not air temperature.

## Clouds and dates
- A scene cloud percentage is not a cloud mask. Sentinel-2: Cloud Score+ `cs_cdf` >= 0.6, or SCL 4, 5, 6, 7. Landsat: `QA_PIXEL` bits 0 to 4 equal 0. `QA60` is empty from 25 January 2022 to 28 February 2024.
- Earth Engine `filterDate` leaves out its end date. Dates are UTC.
- Change: same season, sensor, orbit and method on both sides?
- Does the dataset cover the dates? An empty collection may only fail later.

## Earth Engine
- `reduceRegion` or `sample` without `scale` on a composite uses 1-degree pixels. `bestEffort` silently coarsens.
- `Export.image` without `scale` gives 1000 m pixels; without `region`, the map window.
- Sentinel-1: filter on mode, polarisation and orbit direction. Values are in dB: average in linear power.
- `getInfo()` in a loop, and `clip()` inside `map()`, are slow.
- Python: `ee.Initialize(project=...)`; `ee.Filter.And`, `.Or`, `.Not`.

## Statistics
- A random split of neighbouring pixels inflates accuracy. Split by polygon, block or region. Set a seed.
- Is accuracy measured at all, per class?
- Area from counted pixels carries the map's errors. Give an error-adjusted area with an interval (Olofsson et al. 2014, doi:10.1016/j.rse.2014.02.015).
- A fixed threshold decides the result: show how the answer moves with it.
- Trends: Sen's slope with Mann-Kendall, one value per season.

## Old names
`sjoin(op=)` is now `predicate=`; `cascaded_union` and `unary_union` are now `union_all`; `xarray.open_rasterio` is now `rioxarray.open_rasterio`; SciHub is closed (use the Copernicus Data Space); on Earth Search, Landsat and Sentinel-1 are billed to your AWS account.
