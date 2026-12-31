# Earth Engine

## Cost and quota
- Noncommercial projects have a monthly compute quota: Community 150 EECU-hours (the default), Contributor 1,000 (needs a billing account), Partner up to 100,000 (by application). In force since 27 April 2026. https://developers.google.com/earth-engine/guides/noncommercial_tiers
- Python needs a project: `ee.Authenticate()` once, then `ee.Initialize(project='…')`.
- Find the expensive step before optimising: Profiler in the Code Editor, `ee.profilePrinting()` in Python.

## Make it fast, in order of effect
1. Filter first: `filterBounds`, `filterDate`, then metadata, then `select` only the bands you need.
2. Reduce once. Merge reducers with `.combine(reducer2=…, sharedInputs=True)`, not several `reduceRegion` calls.
3. Many regions: one `reduceRegions` over the collection. Raise `tileScale` to 4 or 8 on memory errors (slower, but it finishes).
4. Do not `clip` inside `map`. Pass the region to the reducer or the export. Never `clip` to a complex collection: use `updateMask` with a painted mask.
5. Avoid `toList`, `iterate`, `getInfo` in loops, and `ee.List.sequence().map()` over images when a join or `map` works.
6. `reproject()` forces the computation at that scale everywhere. Use it only when a neighbourhood step really needs a fixed scale.
7. Export heavy intermediates to an asset and start again from it.
8. Interactive calls stop at 5 minutes; batch exports can run for days. If it times out in the Code Editor, export it.

## Patterns worth copying

Sentinel-2 cloud-free composite (Python):
```python
s2 = (ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED')
      .filterBounds(AOI).filterDate(START, END)
      .linkCollection(ee.ImageCollection('GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED'), ['cs_cdf'])
      .map(lambda i: i.updateMask(i.select('cs_cdf').gte(0.60)).select(BANDS).divide(10000)
           .copyProperties(i, ['system:time_start'])))
composite = s2.median()
```
Map the count of clear observations too (`s2.select(0).count()`). A median of two images is not a composite.

Landsat 8 and 9, Collection 2 Level 2:
```python
def prep(i):
    qa = i.select('QA_PIXEL')
    clear = qa.bitwiseAnd(0b11111).eq(0)          # fill, dilated cloud, cirrus, cloud, shadow
    sat = i.select('QA_RADSAT').eq(0)
    sr = i.select('SR_B.').multiply(0.0000275).add(-0.2)
    st = i.select('ST_B10').multiply(0.00341802).add(149.0)
    return i.addBands(sr, None, True).addBands(st, None, True).updateMask(clear).updateMask(sat)
```
Landsat 4, 5 and 7 number their bands differently: red is SR_B3 and NIR is SR_B4. Rename to common names before merging sensors.

Area per class:
```python
areas = (ee.Image.pixelArea().divide(1e4).addBands(classes)
         .reduceRegion(ee.Reducer.sum().group(1, 'class'), AOI, SCALE, maxPixels=1e10))
```

## Defaults that surprise people
- `reduceRegion` stops above 1e7 pixels (`maxPixels`); `bestEffort=True` silently uses a coarser scale, so do not use it for reported numbers.
- `Export.image` defaults to 1000 m and 1e8 pixels. Set `scale`, `region`, `crs` and `maxPixels`.
- A composite (`median`, `mosaic`, `mean`) has a 1-degree WGS 84 default projection. For terrain or focal steps, call `setDefaultProjection` with the source projection first.
- Resampling is nearest neighbour. Call `resample('bilinear')` on continuous source images before reprojecting, and use `reduceResolution` when going coarser.
- Adding counts such as WorldPop at a coarser `scale` averages them first: 100 m people summed at 1000 m come out about 100 times too low. Use the dataset's own scale, or `reduceResolution` with a sum reducer.
- `ECMWF/ERA5_LAND/HOURLY` flux bands are running totals since 00 UTC: use the `_hourly` bands. IMERG is in mm/hr, half-hourly: multiply the sum by 0.5.
- `filterDate` excludes its end date.
- Sentinel-1 GRD is in dB. Average in linear power: `10 ** (dB / 10)`, average, then `10 * log10`.
- An empty collection gives a zero-band image, and the error appears later and elsewhere. Check `size()` first.
