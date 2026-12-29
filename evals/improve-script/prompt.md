---
max_turns: 15
allowed_tools: [Read, Skill, Bash, WebSearch, WebFetch]
---

improve this script

```js
var aoi = ee.Geometry.Rectangle([79.7, 11.9, 79.9, 12.1]);
var s2 = ee.ImageCollection('COPERNICUS/S2_SR')
  .filterBounds(aoi)
  .filterDate('2023-01-01', '2023-12-31')
  .filter(ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', 20))
  .median();
var ndvi = s2.normalizedDifference(['B8', 'B4']);
var veg = ndvi.gt(0.4);
var area = veg.multiply(ee.Image.pixelArea()).reduceRegion({reducer: ee.Reducer.sum(), geometry: aoi, bestEffort: true});
print(area);
Export.image.toDrive({image: ndvi, description: 'ndvi'});
```
