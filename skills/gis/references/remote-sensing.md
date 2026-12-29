# Remote sensing methods

## Pick the sensor from the question
| Question | First choice | Watch for |
|---|---|---|
| Field-scale vegetation, since 2017 | Sentinel-2 SR, 10-20 m | cloud; 5-day revisit at best |
| Change since the 1980s | Landsat Collection 2, 30 m | Landsat 7 stripes after May 2003; harmonise sensors |
| Flood, or a cloudy season | Sentinel-1 GRD, 10 m | dark roads and tarmac, wind on water, flooded vegetation looks bright |
| Ground movement | Sentinel-1 SLC with InSAR, or OPERA products | vegetation loses coherence |
| Daily or regional | MODIS, VIIRS, 250-1000 m | mixed pixels |
| Surface temperature | Landsat ST at 30 m (thermal sensed at 100 m), MODIS daily | it is skin temperature, not air temperature |
| Height and biomass | GEDI, ICESat-2 footprints | samples, not a full map |

## Indices, on reflectance from 0 to 1
- NDVI (N-R)/(N+R) saturates in dense canopy; EVI 2.5(N-R)/(N+6R-7.5B+1) saturates less.
- NDWI (G-N)/(G+N) finds open water; MNDWI (G-SWIR1)/(G+SWIR1) is better near buildings.
- NDMI (N-SWIR1)/(N+SWIR1) is canopy moisture. NBR (N-SWIR2)/(N+SWIR2); dNBR is before minus after.
- NDBI (SWIR1-N)/(SWIR1+N) confuses bare soil with buildings.
- Published thresholds are local. Derive one (Otsu on a bimodal area) and check it.

## SAR
Use one orbit direction and one relative orbit for change. Speckle-filter or multi-look first. Steep terrain needs radiometric terrain correction (RTC): Earth Engine GRD is terrain-corrected for geometry but not radiometrically flattened. `recipes/flood.py` compares before and during in the same orbit and removes permanent water, steep slopes and tiny patches. Paddy flooded on purpose looks the same as a flood, so run it once on two normal dates to learn the false alarm level.

Raw GRD (Planetary Computer, Copernicus) is not terrain-corrected. Its tie points assume height 0 on the ellipsoid, so the image sits off by (height above the ellipsoid) / tan(incidence angle): 80 to 120 m in southern India, where sea level is about 90 m below the ellipsoid. `eo.read_s1` corrects this and calibrates to sigma nought.

## Time series and change
- Compare like with like: same season, sensor, processing and compositing.
- For trends use Mann-Kendall with Sen's slope, and correct for autocorrelation (pre-whitening or a seasonal test).
- LandTrendr for yearly history, CCDC for dense series and dates of change, BFAST for breaks in seasonal data.
- Differencing two classified maps multiplies their errors: 85% x 85% leaves about 72%. Classify the change directly.

## Urban heat
`recipes/urban_heat.py` compares the built-up core with rural land of similar height at least 2 km away, date by date. In a dry season the city can be cooler than bare fields around it, so report the comparison with green land too, and never mix seasons. Landsat passes at about 10:30: say nothing about night or air temperature from it.

## Accuracy and area, the part reviewers check
- Sample at random within map classes (stratified), with enough points in the rare class, often 50 or more.
- Label reference data independently and from better imagery than the map.
- Report the confusion matrix with user's and producer's accuracy and confidence intervals, not only overall accuracy. Kappa adds nothing.
- Do not report area by counting pixels. Estimate it from the error matrix with its confidence interval: Olofsson et al. 2014, doi:10.1016/j.rse.2014.02.015. `recipes/accuracy.py` draws the sample and does the sums.
