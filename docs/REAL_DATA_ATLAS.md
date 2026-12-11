# Real-data atlas: datasets, pipeline, 3D map and verification (2026-12-10)

This report covers the move from a synthetic-first map to an atlas built on genuine, downloaded data for
**Meknès** and **Fès**. It records what was acquired, how it was processed, what the map does in each of its
four modes, how it was tested, and what remains limited. Values given here come from the recorded
manifests and model reports. They are not estimates.

## 1. Study areas

The study areas are the municipal boundaries from OpenStreetMap (`boundary=administrative`, `admin_level=8`).
The study extent is the boundary's bounding box plus 0.01°.

| City | OSM relation | Area | Boundary bbox (WGS84) |
| --- | --- | --- | --- |
| Meknès | 2561177 | 74.1 km² | −5.6033, 33.8439, −5.4676, 33.9238 |
| Fès | 2799557 | 101.0 km² | −5.0782, 33.9764, −4.9377, 34.0755 |

Boundaries are stored at `backend/data/processed/<city>/geographic_features/boundary.geojson`.

## 2. Datasets acquired

All raster products are listed in `backend/data/manifest.json`, which records source, licence, CRS, units,
bounds, the processing step, and the SHA-256 and size of every file. `data_manifest.verify()` checks all
39 entries against the files on disk; the last run found 0 problems.

| Product | Source and access | Dates / version | Grid | Licence |
| --- | --- | --- | --- | --- |
| OSM features (buildings, roads, land use, green space, water, POIs, boundaries) | Geofabrik Morocco extract `morocco-261209.osm.pbf` (MD5 verified), read with GDAL's OSM driver | data date 2026-12-09 | vector | ODbL, © OpenStreetMap contributors |
| Landsat 8/9 C2 L2SP: LST, NDVI, NDBI | USGS, through the Microsoft Planetary Computer STAC (anonymous SAS token, no credentials) | Meknès: 2015-07-23, 2020-08-05, 2024-08-16, 2025-09-04. Fès: 2015-08-17, 2020-09-15, 2024-06-30 (L9), 2025-08-20 (L9) | 30 m UTM 30N | public domain (USGS) |
| Sentinel-2 L2A: NDVI (10 m), NDBI (20 m) | ESA Copernicus, through Planetary Computer | Meknès: 2018-07-08, 2025-08-27. Fès: 2018-07-13, 2025-08-20 | 10 / 20 m | Copernicus Sentinel data terms |
| Copernicus DEM GLO-30 | ESA / Airbus, through Planetary Computer; 4 tiles merged over [−6.0, 33.55, −4.6, 34.4] | 2021 release | 1″ (~30 m), EGM2008 | Copernicus DEM licence |
| ESA WorldCover | through Planetary Computer | 2021 v200 | 10 m | CC BY 4.0 |
| WorldPop | data.worldpop.org, constrained BSGM, doi:10.5258/SOTON/WP00684 | 2020 | 100 m | CC BY 4.0 |

Every Landsat scene is 100 % clear inside its municipality after QA masking. The acquisition step rejects a scene
if less than 90 % of the municipality is clear, or if its footprint (buffered by −0.02°) does not cover the
boundary.

### Formulas and masking (Landsat C2 L2)

* Surface temperature: `K = DN × 0.00341802 + 149.0`, then `°C = K − 273.15`. LST is stored in Kelvin and shown in °C.
  It is **land surface temperature, not air temperature**.
* Surface reflectance: `ρ = DN × 0.0000275 − 0.2`.
* `NDVI = (B5 − B4)/(B5 + B4)` and `NDBI = (B6 − B5)/(B6 + B5)`, where B4 is red, B5 NIR, B6 SWIR1 and ST_B10 thermal.
* QA_PIXEL bits 0–5 (fill, dilated cloud, cirrus, cloud, shadow, snow) are masked, and saturated pixels are
  excluded using QA_RADSAT. NoData is transparent and is never filled.
* Sentinel-2: SCL classes 4–7 are kept. The −1000 reflectance offset is applied when the processing baseline is ≥ 04.00.

### Rejected data, kept for audit

**WorldPop Global2 R2025A (2025)** gave about 62 k people for the Meknès municipality and about 647 k for Fès.
The BSGM 2020 product gives about 541 k and about 1.18 M, which is consistent with the census. R2025A was
therefore not registered. The evidence is in `backend/data/catalogs/worldpop-r2025a-rejection.json`.

## 3. Reproducing the data

None of the steps below need credentials. Run them from the repository root.

```sh
# 1. OSM: download the Geofabrik extract once (~245 MB), then extract both cities
curl -o backend/data/raw/osm/geofabrik/morocco-latest.osm.pbf https://download.geofabrik.de/africa/morocco-latest.osm.pbf
# "latest" has no date in its name, so pass the extract date shown on the Geofabrik page
.venv/bin/python scripts/extract_osm_pbf.py --pbf backend/data/raw/osm/geofabrik/morocco-latest.osm.pbf --osm-data-date YYYY-MM-DD meknes fes

# 2. Rasters (windowed COG reads: only the study-area window is downloaded)
.venv/bin/python scripts/acquire_data.py all            # or: landsat | sentinel2 | dem | worldcover | worldpop
.venv/bin/python scripts/acquire_data.py landsat --city meknes --years 2024 2025

# 3. Models: start the app, then in Predictive Analysis click "Train & validate models", or:
curl -X POST 'http://127.0.0.1:8000/api/models/lst/train?city=meknes'
```

`.gitignore` excludes `backend/data/raw/`, `*.osm.pbf`, `*.tif`, `*.sqlite`, `*.joblib` and the per-city
`context.geojson` snapshots. Manifests, catalogs, model reports and boundaries stay tracked. A fresh clone
therefore needs steps 1–3 before the atlas has data. Without them, the map reports each missing product as
unavailable; it never substitutes demonstration data.

**Overpass:** `scripts/ingest_osm.py` (Overpass API) is kept, but this machine's IP is **permanently banned**
by overpass-api.de after an earlier run. Use the Geofabrik route above instead. Please do not loop retries
against public services.

## 4. Architecture of the data path

* **OSM:** the processed snapshot goes into a SQLite feature store with an R-tree index
  (`backend/app/feature_store.py`, `processed/<city>/osm_features.sqlite`). It serves:
  * Mapbox Vector Tiles generated on request at `/api/geo/vt/{city}/{z}/{x}/{y}.pbf`. Buildings appear from z14;
    below z13 only major roads are included. Tiles are simplified per zoom and LRU-cached.
  * Search, feature lookup, viewport statistics and the bounded `/api/geo/context` GeoJSON.
  * Each thread gets its own read-only connection. A shared connection caused intermittent tile failures
    (HTTP 500) under parallel requests; this was fixed, and a regression test now covers it.
* **Rasters:** processed GeoTIFFs are rendered to EPSG:3857 PNG tiles on the server (WarpedVRT), using
  nearest-neighbour sampling unless smoothing is chosen for display. Pixel inspection always reads the source pixel.
* **Terrain:** `/api/geo/terrain/{z}/{x}/{y}.png` encodes the local Copernicus DEM mosaic as Terrarium RGB
  (z ≤ 14). It returns 404 outside the DEM, where the map stays flat. `/api/geo/terrain/sample` returns the
  elevation of the nearest DEM cell.
* **Database:** SQLite R-tree for vectors and GeoTIFF files for rasters. **PostGIS is not implemented.**
  PostgreSQL 16 is installed on the development machine, but PostGIS is not, so no untested loader is shipped.

## 5. The four map modes

| Mode | Shows | Never shows |
| --- | --- | --- |
| **Geographic Explorer** | Coloured OSM vector layers with per-group toggles and counts; search; live viewport statistics (building count, footprint cover, road length, green space and water area, POIs); a feature inspector with every mapped tag; the municipal boundary with optional dimming outside it; boundary and source metadata. | Any heatmap or environmental raster. |
| **Real Observations** | Products grouped by source (Landsat, Sentinel-2, WorldCover, WorldPop); per-acquisition date, product ID, grid, valid percentage, method and attribution; source-pixel statistics; hotspot analysis with the algorithm and parameters shown; a multi-product pixel inspector (all products plus DEM at a click); an acquisition timeline with playback; and a before/after swipe on a shared colour scale. | Synthetic values. Sentinel-2 is labelled "no thermal band, no LST". |
| **Predictive Analysis** | Nothing until a validated model exists; then the target, the training and holdout scenes, a metrics table for all three models, the 90 % interval, global SHAP, three layers (prediction, uncertainty, residual) and a per-pixel SHAP explanation. A persistent "MODEL ESTIMATE … not an observation" banner. | Observations presented as predictions, or forecasts. |
| **Synthetic Laboratory** | Seeded scenario controls; a simulated surface whose structure follows OSM building, green and water cover inside the real municipal boundary; threshold clusters. The banner "SYNTHETIC DEMONSTRATION — NOT SATELLITE OBSERVATIONS" is shown in the panel, on the map, in the legend and in the inspector. | Satellite data. |

### Hotspot algorithms (Observations, LST)

* **Getis-Ord Gi\*** (default): binary distance-band weights (radius 90/150/300/500 m, self included) over valid
  pixels. A cell is hot or cold where |z| ≥ 1.645, 1.96 or 2.576 (90/95/99 %, two-sided, **no
  multiple-testing correction**). Contiguous significant cells (8-connected, at least 9) form polygons.
* **Threshold**: study-domain mean ± 1.5σ, 8-connected, at least 9 cells. This is descriptive, not a significance test.

Example: Meknès, 2025-09-04, Gi\* with 150 m and 95 % gives 23 hot and 7 cool clusters.

### Display scales

* LST uses the 2nd–98th percentile of the scene. It is display-only: values are not altered, and outliers are clamped to the end colours.
* NDVI uses [−0.1, 0.8] and NDBI uses [−0.4, 0.4], fixed and shared by all acquisitions.
* In swipe comparison, the two dates share the union of their ranges.
* The thermal ramp runs deep blue → blue → cyan → green/yellow → orange → red.

## 6. Prediction model (LST anomaly)

* **Target:** pixel LST minus the municipal scene mean (°C). Predicting the anomaly, rather than absolute LST,
  removes scene-wide weather differences between dates.
* **Features:** NDVI and NDBI (from the same scene), elevation and slope (Copernicus DEM), and WorldPop 2020 density.
* **Models:** linear regression (standardised), random forest (160 trees, depth 16), XGBoost (400 estimators).
* **Validation:**
  * spatial GroupKFold (k = 5) over 1 km blocks on the 2024 scene;
  * a temporal holdout, fitting on 2024 and testing on the unseen 2025 scene;
  * the model is selected by spatial-CV RMSE only.
* **Uncertainty:** the standard deviation across the three models' predictions (model disagreement), and a
  90 % interval taken from the |residual| quantile of the spatial CV.
* **Explainability:** SHAP TreeExplainer, on a sample of 2,000 training pixels plus a per-pixel explanation.

All values are in °C.

| City | Model | CV RMSE | CV R² | Holdout MAE | Holdout RMSE | Holdout R² |
| --- | --- | --- | --- | --- | --- | --- |
| Meknès | Linear | 1.97 | 0.66 | 2.31 | 2.77 | 0.62 |
| Meknès | Random forest | 1.62 | 0.77 | 1.73 | 2.11 | 0.78 |
| Meknès | **XGBoost (selected)** | 1.62 | 0.77 | 1.74 | 2.12 | 0.78 |
| Fès | Linear | 1.96 | 0.46 | 1.67 | 2.10 | 0.41 |
| Fès | **Random forest (selected)** | 1.63 | 0.63 | 1.30 | 1.68 | 0.62 |
| Fès | XGBoost | 1.64 | 0.62 | 1.31 | 1.69 | 0.62 |

The 90 % prediction interval is ±2.61 °C for Meknès and ±2.63 °C for Fès. In Meknès, RF and XGBoost are
effectively tied on CV. NDBI is the largest mean |SHAP| contributor in both cities. These results show
associations between the features and the anomaly; they are not causal effects, and they are not forecasts
of future temperatures.

## 7. 3D map

All of these were verified in a browser (section 8).

* DEM terrain is drawn with `setTerrain`, with an exaggeration control from 1× to 4×. There is a separate
  hillshade source, sky and fog, and a 2D/3D toggle that also resets pitch and bearing.
* Camera controls: zoom, a compass with north reset, fit-to-city, fullscreen, and pitch and bearing sliders.
* Raster layers (observations, model, lab) are draped over the terrain.
* Buildings have three modes:
  * **Mapped heights only** (default) extrudes buildings with an OSM `height` tag, or uses `building:levels × 3 m`.
    That 3 m per level is an assumption, and it is labelled as one.
  * **Illustrative extrusion** draws every other building at a uniform 7 m. It is labelled "ILLUSTRATIVE — height
    not measured" in the 3D card and in the legend.
  * **Flat footprints.**

  OSM height data is sparse. Meknès has 8 height tags and 36 level tags among 7,774 buildings; Fès has 1 height
  tag and 58 level tags among 8,322 buildings. Most buildings are therefore flat in mapped mode.
* The DEM is a **surface model (DSM)**, so it includes buildings and tree canopy.
* The status bar shows the DEM elevation under the cursor. MapLibre's `queryTerrainElevation` returns the
  *exaggerated* height, so the value is divided by the exaggeration. In the browser this gave 516.5 m at the
  Meknès medina, against 516.9 m from `/api/geo/terrain/sample`.

## 8. Verification performed

* **Backend:** 123 pytest tests pass, including the new concurrency test.
* **Frontend:** 55 vitest tests pass, including 8 new ones covering the atlas panels and map-style integrity.
  `vite build` succeeds.
* **Startup contract:** `npm start` passes `scripts/check_api.py` for both cities, directly and through the Vite proxy.
* **Browser:** checked in real Google Chrome, headless with SwiftShader WebGL, driven by Playwright. The
  walkthrough covered all four modes, the inspector, Gi\* hotspots, swipe comparison, model SHAP, 3D terrain
  over the Zerhoun massif, building modes, and a basemap switch while in 3D. It ran for both cities.
  * In the final run there were 0 failed requests and 0 HTTP errors.
  * The only console messages were Chrome's "GPU stall due to ReadPixels" performance notices from the software
    GL driver. These come from MapLibre's terrain picking and are not application errors.
  * This was not a manual check on a physical GPU or a mobile device.
* **Bugs found by these checks and fixed:**
  * shared SQLite connection causing intermittent tile 500s;
  * a basemap switch in 3D crashing the map ("Style is not done loading");
  * exaggerated elevation shown as DEM elevation;
  * the unbounded `/context` response exceeding the 2 MB contract (default cap now 2,500 features, with
    truncation reported);
  * 2025 hotspots drawn over the 2015 half of the swipe comparison;
  * a missing legend stylesheet;
  * a missing favicon.

## 9. Limitations

* OSM building heights are sparse (see section 7). Heights are never invented; the illustrative mode is labelled.
* The basemap satellite imagery is EOX Sentinel-2 cloudless 2023, licensed **CC BY-NC-SA 4.0**: non-commercial use only.
* Terrain exists only inside the DEM mosaic [−6.0, 33.55, −4.6, 34.4]. Outside it the map is flat (the server returns 404 there).
* Landsat thermal is acquired at 100 m and resampled to 30 m by USGS, so fine-scale LST structure is partly interpolated.
* LST is a single overpass at about 10:30–11:00 local time on each date; it is not a seasonal mean.
* WorldPop is itself a modelled product. The model uses the 2020 layer for both 2024 and 2025.
* The analytical dashboard pages (Overview, Heat, Expansion, Risk, Patterns, Predictive Analytics, Explainability)
  still run on the original synthetic demonstration records. Only the Intelligence Map uses the real data.
* The old map components (`MapCanvas.jsx`, `ModeControls.jsx`, `modes.js`, `MapLayerPanel`) are no longer used by
  the atlas but are kept, together with their tests.
* There is no PostGIS backend, authentication or production deployment configuration.
