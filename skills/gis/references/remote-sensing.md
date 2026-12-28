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
Use one orbit direction and one relative orbit for change. Speckle-filter or multi-look first. Steep terrain needs radiometric terrain correction (RTC): Earth Engine GRD is terrain-corrected for geometry but not radiometrically flattened. For floods, compare before and after in the same orbit, then remove permanent water (JRC occurrence), slopes over about 5 degrees and tiny patches.

## Time series and change
- Compare like with like: same season, sensor, processing and compositing.
- For trends use Mann-Kendall with Sen's slope, and correct for autocorrelation (pre-whitening or a seasonal test).
- LandTrendr for yearly history, CCDC for dense series and dates of change, BFAST for breaks in seasonal data.
- Differencing two classified maps multiplies their errors: 85% x 85% leaves about 72%. Classify the change directly.

## Accuracy and area, the part reviewers check
- Sample at random within map classes (stratified), with enough points in the rare class, often 50 or more.
- Label reference data independently and from better imagery than the map.
- Report the confusion matrix with user's and producer's accuracy and confidence intervals, not only overall accuracy. Kappa adds nothing.
- Do not report area by counting pixels. Estimate it from the error matrix with its confidence interval: Olofsson et al. 2014, doi:10.1016/j.rse.2014.02.015.
