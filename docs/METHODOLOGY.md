# Methodology
Heat hotspot definition: temperature above the spatial mean plus 1.5 sample standard deviations. Descriptive threshold only, not significance-tested spatial hotspot statistics or predictive risk.

Vulnerability: sum of normalized indicators times normalized nonnegative weights, multiplied by 100. Heat = clip((LST−20)/25,0,1); vegetation deficit = 1−NDVI; built-up = synthetic NDBI; population = clip(population/15000,0,1). Defaults .35/.30/.20/.15. All ranges are illustrative choices, not official Moroccan thresholds. UI does not claim measured area.

Clustering standardizes selected numeric features. K-Means, DBSCAN, agglomerative clustering and Isolation Forest compute labels; PCA provides a two-dimensional projection. Correlation is Pearson. Cluster means are returned for inspection; clusters are not validated land-cover classes.

Landsat normalized difference helper handles zero denominator as NaN. Raster helper masks selected QA bits and fill. Full preprocessing and real scene evaluation remain outstanding.

## Phase 1: local Landsat 8/9 processing

The earlier raster-helper limitation above describes the initial implementation. The complete local processing path is now in `backend/app/landsat.py`, invoked through `scripts/process_landsat.py`; it is distinct from legacy demonstration analytics. See [LANDSAT_PIPELINE.md](LANDSAT_PIPELINE.md) for exact commands and full policy.

Inputs are original Collection 2 L2SP scene-based uint16 products, with matching MTL product/satellite/date/calibration and matching single-band dimensions, CRS, north-up transform and 30 m delivery grid. Missing or misaligned bands are rejected rather than implicitly moving QA flags. A supplied valid WGS84 study FeatureCollection must carry source, license, name and boundary type; analytical delineations also require a method. No official Meknes boundary is generated. Its actual geometry and provenance are preserved.

Scientific conversions:

- LST storage in Kelvin = `ST_B10 × 0.00341802 + 149.0`; display in Celsius subtracts 273.15. Legacy Celsius products retain their declared units.
- Surface reflectance = `SR_DN × 0.0000275 − 0.2` for B4/red, B5/NIR and B6/SWIR1.
- NDVI = `(NIR − red)/(NIR + red)` using scaled reflectance.
- NDBI = `(SWIR1 − NIR)/(SWIR1 + NIR)` using scaled reflectance.

Scaling references: [USGS scale factors](https://www.usgs.gov/faqs/how-do-i-use-a-scale-factor-landsat-level-2-science-products). The reflectance offset is applied before index calculation. Zero/near-zero denominators, nonfinite data and out-of-range indices become nodata, not zero or clipped pseudo-observations.

The masking policy rejects QA_PIXEL bits 0–5 (fill/dilated-cloud/cirrus/cloud/shadow/snow), QA_RADSAT terrain occlusion bit 11, and relevant red/NIR/SWIR saturation bits 3/4/5. Water is retained; QA value zero is not automatically missing. Original dataset masks are respected. The conservative reflectance DN screen is 7273–43636. LST DN must be at least 293 and resulting Celsius values pass a configurable default [−80,80] project plausibility screen. These masks and their rejection counts are recorded. They do not constitute a validated Meknes climatological range. [USGS QA definitions](https://www.usgs.gov/landsat-missions/landsat-collection-2-quality-assessment-bands).

Indicators are computed on the aligned native grid before reprojection. One common target grid defaults to EPSG:32630 at 30 m. Nearest resampling is the default; optional bilinear output still uses nearest validity masks to preserve missing/cloud holes. Clipping uses study-polygon pixel centers and respects holes. No gap filling is performed. The 30 m delivered ST grid does not imply 30 m native thermal information.

Quality metrics distinguish study-pixel count, scene-covered pixels and valid indicator pixels. Missing/valid percentages use study-pixel count as their denominator, so uncovered pixels remain missing. Each product reports min/max/mean and must pass an explicit valid-percent threshold; all-empty products fail. Source quality counters may overlap. Defaults require 95% scene coverage and at least 1% valid pixels for every indicator, with at least one valid pixel. These are adjustable processing gates, not an assertion of sufficient research quality.

GeoTIFFs use float32 and NoData −9999; internal calculations use NaN. Pixel inspection returns JSON null for unavailable values while retaining numerical zero. Display tiles are colored renderings, not scientific measurement rasters. New Landsat LST display scales use the acquisition's valid clipped min/max, with a documented ±0.5 K interval for constant fields; indices use theoretical [−1,1]. Existing products can retain documented catalog display parameters. Scientific values remain unchanged by display coloring.

The manifest preserves metadata, source/boundary hashes, grid, thresholds, software version/hash and runtime versions. Every output remains tied to one acquisition; there is no hidden annual averaging. Catalog registration permits one acquisition per year/theme and refuses silent replacement. Existing dashboard, risk and ML calculations are not automatically switched to these observations.

Uncertainties remain: QA confidence/aerosol/ST_QA filtering, cloud-adjacency effects, ASTER emissivity gaps and source geometric quality. Synthetic tests establish calculation/integration behavior; a real acquisition run and scientific reference comparison are still required. See [USGS ST caveats](https://www.usgs.gov/landsat-missions/landsat-collection-2-surface-temperature).

## Population reference periods and native counts

The optional `scripts/prepare_population.py` workflow clips a supplied WorldPop count raster on its native grid, with sourced metadata and a documented Meknes/Fes boundary. Counts retain `people/pixel`; no density conversion or count-interpolating reprojection is performed. Zero remains zero; missing/negative/nonfinite pixels stay NoData. Quality percentages use study pixel centers. WorldPop estimates are **predicted** model output, not observed headcounts. An annual `reference_year` is separate from any production/publication date; an acquisition date is not fabricated. Global2 R2025A alpha status must be preserved. No actual population product was processed locally; Rasterio integration remains unverified. See [POPULATION_PIPELINE.md](POPULATION_PIPELINE.md).
