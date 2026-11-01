# Local Landsat environmental pipeline

This workflow accepts **locally downloaded Landsat 8/9 Collection 2 Level-2 L2SP scene products**, processes a documented Meknes or Fes study area, and connects LST, NDVI and NDBI to the existing atlas. Processing requires no Earth Engine, paid API, network request or credentials. Acquiring the original USGS download is a separate step and may require a free USGS account.

No real scene or authoritative Meknes/Fes boundary is included in this repository. Processing does not create either of them. Outputs are processed satellite-derived observations, not ground-truth measurements or ML predictions. Existing dashboard/ML demonstrations continue to use their explicitly synthetic records.

## 1. Install prerequisites

From the repository root, using the application's Python environment:

```sh
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python -c "import rasterio; print(rasterio.__version__)"
.venv/bin/python scripts/process_landsat.py --help
```

Python 3.12 is the supported environment used in CI. Rasterio/GDAL is required for raster processing, tiles and pixel inspection. NumPy-only calculations and metadata tests can run without it, but that does not verify the raster workflow.

## 2. Download and extract a complete scene

Obtain a day-lit Landsat 8 or 9 **Collection 2 Level-2 Science Product (L2SP)** covering Meknes from [USGS EarthExplorer](https://earthexplorer.usgs.gov/). Keep the original archive and extraction metadata. Do not supply Level-1 brightness temperatures, already-scaled float rasters, SR-only `L2SR`, ARD tiles or renamed bands from different scenes.

The extracted directory must contain these original single-band uint16 GeoTIFFs with the same product prefix:

```text
<PRODUCT_ID>_MTL.json       # or <PRODUCT_ID>_MTL.txt
<PRODUCT_ID>_ST_B10.TIF     # Level-2 surface temperature, not Level-1 B10
<PRODUCT_ID>_SR_B4.TIF      # red
<PRODUCT_ID>_SR_B5.TIF      # near infrared
<PRODUCT_ID>_SR_B6.TIF      # SWIR1, used by NDBI
<PRODUCT_ID>_QA_PIXEL.TIF   # cloud/shadow/fill/snow flags
<PRODUCT_ID>_QA_RADSAT.TIF  # radiometric saturation and terrain occlusion
```

`PRODUCT_ID` is the actual USGS identifier, with pattern `LC08_L2SP_..._02_T1`, `LC09_L2SP_..._02_T1`, or the corresponding `T2`. T2 is accepted, but its lower geometric quality should be assessed for the intended research. Landsat 4–7 use different bands/QA definitions and are explicitly unsupported in this phase.

Required MTL groups:

- `PRODUCT_CONTENTS`: `LANDSAT_PRODUCT_ID`, `PROCESSING_LEVEL=L2SP`, `COLLECTION_NUMBER=02`. Declared input filenames, when present, must agree with the product ID.
- `IMAGE_ATTRIBUTES`: `SPACECRAFT_ID=LANDSAT_8` or `LANDSAT_9`, `SENSOR_ID=OLI_TIRS`, `DATE_ACQUIRED`, and UTC `SCENE_CENTER_TIME`.
- `LEVEL2_SURFACE_REFLECTANCE_PARAMETERS`: `REFLECTANCE_MULT_BAND_4/5/6` and `REFLECTANCE_ADD_BAND_4/5/6`.
- `LEVEL2_SURFACE_TEMPERATURE_PARAMETERS`: `TEMPERATURE_MULT_BAND_ST_B10` and `TEMPERATURE_ADD_BAND_ST_B10`.

The parser preserves group structure so Level-1 metadata with overlapping key names cannot replace Level-2 calibration. Missing calibration or identity/date mismatches fail processing. Original MTL bytes and parsed metadata are retained with outputs. Use `--mtl /absolute/path/file_MTL.json` if the input folder contains several MTL files.

## 3. Supply a documented study boundary

Provide your own RFC 7946 WGS84 longitude/latitude GeoJSON **FeatureCollection** of valid Polygon/MultiPolygon features. Use a sourced administrative boundary if available, or an explicitly identified analytical study area. Do not label a researcher-drawn polygon as an official neighborhood or city boundary.

Add this top-level metadata to the actual GeoJSON; these strings are placeholders to replace, and no geometry is supplied by this example:

```json
{
  "name": "REPLACE_WITH_STUDY_AREA_NAME",
  "source": "REPLACE_WITH_BOUNDARY_PROVIDER_OR_AUTHOR_AND_REFERENCE",
  "license": "REPLACE_WITH_BOUNDARY_LICENSE",
  "boundary_type": "analytical-study-area",
  "method": "REPLACE_WITH_ACTUAL_DELINEATION_METHOD"
}
```

The block belongs under the FeatureCollection's `metadata` key. `boundary_type` must be `administrative` or `analytical-study-area`; the latter requires `method`. Geometry validity, coordinate bounds and CRS are checked. There is no silent geometry repair or assumed reprojection of mislabeled GeoJSON. Provenance strings document the supplied claim; the pipeline cannot independently certify boundary authority.

Use `--city meknes` (default) or `--city fes`. The supplied study area must contain the corresponding existing project reference point: **Meknes longitude −5.554, latitude 33.895; Fes longitude −5.003, latitude 34.035**. This is a location check, not an inferred city boundary. A district that excludes that point needs a deliberately extended study-area workflow. All polygons are unioned and their hash, source, license and extent are preserved. Output clipping uses pixel centers, including polygon holes.

## 4. Process the downloaded product

Replace the three `/absolute/path/...` inputs with your actual paths. From the repository root:

```sh
.venv/bin/python scripts/process_landsat.py \
  --city meknes \
  --scene-dir /absolute/path/downloaded-landsat-scene \
  --boundary /absolute/path/meknes-study-area.geojson \
  --output-dir backend/data/processed/meknes/landsat \
  --catalog backend/data/catalogs/environmental.json \
  --target-crs EPSG:32630 \
  --resolution 30 \
  --resampling nearest \
  --min-coverage 0.95 \
  --min-valid-percent 1
```

The default target is UTM zone 30N (EPSG:32630), with a 30 m grid snapped to multiples of the requested resolution. Other projected metre CRSs are supported. Finer-than-30 m output is rejected; resampling cannot recover extra sensor information. The delivered 30 m temperature grid is not a claim of 30 m native thermal resolution.

The pipeline:

1. Validates all required inputs before calculating indicators. Inputs must share CRS, dimensions, 30 m resolution and identical north-up pixel alignment. It refuses to silently shift/resample incompatible QA grids.
2. Reads only the source window intersecting the supplied study geometry, with a one-pixel buffer. Source/output windows have a four-million-pixel safety limit for this local city workflow.
3. Applies QA, source nodata masks, scaling and per-product screening on the native grid.
4. Calculates the indices before reprojection. By default, nearest resampling preserves original values and missing-pixel holes. Optional `--resampling bilinear` interpolates continuous outputs but reapplies a nearest-neighbor validity mask, preserving cloud/nodata holes.
5. Reprojects to one shared output grid and clips to the supplied boundary.
6. Checks scene coverage and valid-pixel thresholds separately for each product. There must be at least one valid study pixel per product, even if `--min-valid-percent 0` is used. Missing data is never replaced with zero.
7. Stages all three products, writes metadata/reports and overviews, then publishes the product directory and updates the catalog atomically as a JSON file. Use one catalog-writing process at a time; distributed job/concurrent-writer coordination is not implemented.

By default, at least 95% of study pixel centers must lie inside the scene and each indicator must have at least 1% valid study pixels. These are configurable acceptance thresholds, not scientific quality guarantees. Raise `--min-valid-percent` for the research design. Partial coverage, clouds, nodata and source screening remain visible in the report. A fully cloudy/empty product fails instead of being catalogued.

Existing output directories are never overwritten. The catalog currently permits **one acquisition per theme per calendar year**, not every scene in that year. A second scene for the same year fails unless you deliberately use `--replace-year`; this only replaces catalog entries, retaining earlier output files. Process into a new output root for reruns of the same product ID. Unrelated catalog cities/themes/years are preserved.

If filesystem/catalog publication fails after products were written, the CLI reports the retained product directory. Fix the configuration and rerun the command with a new output root, for example `--output-dir backend/data/landsat-retry`; do not misinterpret retained outputs as an active catalog connection. Failed scientific checks publish no products. No database schema change is required: this phase uses the existing file catalog, not a newly populated `raster_metadata` table.

## Scientific calculations and masking

| Product | Calculation | Output unit |
| --- | --- | --- |
| LST | `ST_B10 × 0.00341802 + 149.0` | Kelvin (`K`); display subtracts 273.15 |
| Scaled red/NIR/SWIR1 | `SR_DN × 0.0000275 − 0.2` | reflectance |
| NDVI | `(scaled_NIR − scaled_red) / (scaled_NIR + scaled_red)` | dimensionless, −1 to 1 |
| NDBI | `(scaled_SWIR1 − scaled_NIR) / (scaled_SWIR1 + scaled_NIR)` | dimensionless, −1 to 1 |

The reflectance offset must be applied **before** normalized differences; it does not cancel in the denominator. Nonfinite values, denominators within `1e-12` of zero, and indices outside [−1,1] become nodata. They are not clamped into a fabricated valid result.

Default QA policy for Landsat 8/9:

- Reject `QA_PIXEL` bits 0–5: fill, dilated cloud, high-confidence cirrus, cloud, shadow and snow.
- Reject `QA_RADSAT` terrain-occlusion bit 11 for all products.
- Reject saturation bit 3 for red, bit 4 for NIR and bit 5 for SWIR1 only for indices depending on those bands. Optical saturation alone does not invalidate LST.
- Honor original raster nodata/masks. DN 0 in a science band is fill; QA value 0 is not inherently missing.
- Accept reflectance DN 7273–43636 as a conservative physical-reflectance screening policy. Atmospheric-correction artifacts outside that range are excluded and counted, not silently clipped.
- Require temperature DN at least 293, then screen Celsius LST to [−80,80] by default. Override with `--lst-min` and `--lst-max` if justified. This broad project screening range is not a measured Meknes climate range or an official USGS acceptance rule.

Water is retained. Medium-confidence cloud bits, `SR_QA_AEROSOL`, `ST_QA`, detailed cloud-distance uncertainty and emissivity uncertainties are not additionally filtered in this version. The report states these limitations; there is no inferred uncertainty value, interpolation to fill missing data, or extra emissivity correction to the already processed Level-2 ST product.

Scientific references:

- [USGS scaling factors and DN ranges](https://www.usgs.gov/faqs/how-do-i-use-a-scale-factor-landsat-level-2-science-products)
- [USGS Collection 2 QA definitions](https://www.usgs.gov/landsat-missions/landsat-collection-2-quality-assessment-bands)
- [USGS surface-temperature product, citation and known caveats](https://www.usgs.gov/landsat-missions/landsat-collection-2-surface-temperature)

## Output files and research audit

```text
backend/data/processed/meknes/landsat/<PRODUCT_ID>/
  lst.tif
  ndvi.tif
  ndbi.tif
  manifest.json
  <ORIGINAL_MTL_FILENAME>
  study-boundary.geojson
```

Each output is a compressed tiled, single-band float32 GeoTIFF with internal nearest overviews and **NoData = −9999**. It includes CRS/transform/resolution, band description/unit, acquisition timestamp, satellite/product ID, source attribution, processing version, source hashes, boundary metadata, processing parameters and per-product quality statistics. It is an optimized local GeoTIFF, not a certified cloud-optimized GeoTIFF.

`manifest.json` also contains the original parsed MTL, input file hashes/metadata, original source grid, source window, output grid, processor-file hash, runtime library versions, scaling/QA/resampling parameters, scene coverage fraction and explicit limitations. For each product it records study-pixel count, scene-covered count, valid/missing count and percentage, minimum, maximum and mean. Source-window rejection counts can overlap and are not a mutually exclusive classification. Statistics describe this acquisition and study mask, not annual city conditions.

The processing timestamp changes between runs; deterministic array values/grid, source hashes and parameters are the reproducibility targets, not byte identity of the full manifest. Preserve both raw inputs and generated manifest.

## 5. Connect the outputs and start the app

The command above writes the existing catalog format with local raster tile URLs, scientific GeoTIFF sampling paths, units, palettes, acquisition metadata and quality statistics.

In backend terminal 1, from the project root:

```sh
export MAP_DATA_CATALOG="$PWD/backend/data/catalogs/environmental.json"
.venv/bin/python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

In frontend terminal 2:

```sh
npm --prefix frontend run dev -- --port 5173 --strictPort
```

Open **http://localhost:5173**, choose **Meknes → Environmental observations**, select the acquisition year, and enable the LST/NDVI/NDBI checkboxes independently. Select a theme to inspect its values and legend. Multiple enabled rasters blend using per-layer opacity controls; disable upper layers for an unobstructed view of a lower one. Selecting a theme enables it. OSM/context controls and synthetic mode remain separate.

Newly processed products derive the LST display scale from valid clipped acquisition min/max (a constant field uses a documented ±0.5 K interval). NDVI/NDBI use theoretical [−1,1] scales. Older products may retain their documented catalog display parameters; no global frontend temperature range replaces them. The sampling API returns the scientific GeoTIFF value in K; the frontend converts LST to °C for inspection/legends only, not a value inferred from PNG color, with acquisition/product/satellite/grid and processing metadata. Cloud/nodata/outside pixels return `null` and display unavailable, while numerical zero remains zero.

Local endpoints, for the actual acquisition year:

```sh
curl 'http://127.0.0.1:8000/api/geo/catalog?city=meknes'
curl 'http://127.0.0.1:8000/api/geo/sample?city=meknes&theme=lst&year=2023&lon=-5.554&lat=33.895'
```

Replace `2023` with your real scene year. A sample may legitimately be unavailable at that location. Display tiles use `/api/geo/tiles/{theme}/{year}/{z}/{x}/{y}.png?city=meknes`. The server uses a bounded WarpedVRT for 256-pixel Web Mercator tiles, transparent nodata and a capped cache invalidated by source modification time/size. Only catalogued files can be served; requests cannot supply arbitrary filesystem paths. Empty/outside tiles are transparent. These color PNGs are display artifacts, never the scientific output dataset.

Refresh the browser after processing so it reloads the catalog. Before/after views independently request each side's catalogued year. Docker users must mount the outputs/catalog into the API container and use container-visible absolute sampling paths; Compose mounts `backend/data` at `/app/data`; catalog sample paths must still use container-visible `/app/data/...` paths. Docker execution was not verified.

## Tests and verification limits

```sh
# From repository root:
npm --prefix frontend test
npm --prefix frontend run build

# Then from backend:
cd backend
../.venv/bin/python -m pytest -q
```

`backend/tests/test_landsat.py` uses small synthetic arrays and Rasterio fixtures. Fixture products carry `synthetic-test-fixture` provenance. `--test-fixture` prohibits catalog registration; marked test MTL is rejected in real-product mode, and the observed frontend/API reject fixture catalogue entries. The test command does not ship fixtures into the app's data directory.

Tests cover scaling/band definitions, QA bits, saturation, nodata versus zero, numerical ranges, metadata identity/calibration, boundary provenance, catalog merging/conflicts, clipping/reprojection, valid/missing percentages, all-cloud rejection, alignment, transparency and deterministic repeated arrays. Raster integration tests explicitly skip if Rasterio is absent. CI installs the declared dependency and requires it before running tests.

No real-scene validation, ground-reference comparison, browser visual QA or model-accuracy claim is implied by passing synthetic tests. The local development environment currently cannot install missing Rasterio because PyPI DNS is blocked. A real downloaded product, an attributed boundary, and a dependency-complete run are still needed for scientific acceptance of a Meknes acquisition.
