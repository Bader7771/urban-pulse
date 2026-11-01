# Geographic API and real-data acquisition report

Audit date: **2026-10-31**. This is an implementation and attempted-acquisition report, not a claim of completed real-data deployment.

## 1. Original 404 investigation

Inspected `backend/app/main.py`, `geography.py`, frontend map/API code, Vite config, both Dockerfiles, Compose, study registry, catalog configuration, upload inspection, Landsat processor, raster tile/sample code and project documentation.

The checked-out application already registers `geography.router` under **`/api/geo`**, including `/catalog` and `/context`. Both accept `city`. Before changes, ASGI TestClient returned HTTP 200 for the exact catalog/context paths for Meknes and Fes. Thus a missing router or different source-code prefix is **not supported by the evidence**.

Vite proxies `/api` unchanged to `API_PROXY_TARGET`, default `http://127.0.0.1:8000`. Docker web uses `http://api:8000`; API uses `app.main:app` inside `/app`. These paths agree; no speculative URL rewrite was added. Local listeners were observed on 8000/5173 in the expected working directories, but process arguments and HTTP access were restricted. TCP requests failed with `Operation not permitted`. The currently running backend's identity, OpenAPI and proxy responses could not be obtained. A stale/different runtime or target is a possibility, **not a confirmed root cause**. The original live 404 remains unresolved until those runtime checks succeed.

Added loaded-source fingerprint, application identity and geographic route flags to `/api/system/health`, plus a reproducible diagnostic:

```sh
# Run from project root in your normal terminal, against the running servers:
.venv/bin/python scripts/check_api.py \
  --api-url http://127.0.0.1:8000 \
  --frontend-url http://127.0.0.1:5173 \
  --output /tmp/urbanpulse-live-api-check.json

# Separate checkout-only test, not live-server/proxy verification:
.venv/bin/python scripts/check_api.py --in-process
```

If identity/routes differ, stop the old process in its own terminal and start this checkout with:

```sh
.venv/bin/python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
# Second terminal:
npm --prefix frontend run dev -- --port 5173 --strictPort
```

Check `API_PROXY_TARGET` in the terminal launching Vite and restart Vite after changing it. Do not start a second backend on an occupied port or assume a health response alone identifies the source revision. No existing user process was killed.

## 2. Endpoints and error contracts

| Request | Current verified ASGI result | Meaning |
| --- | --- | --- |
| `/api/system/health` | 200, identity/fingerprint/route flags | Loaded checkout identity |
| `/api/geo/catalog?city=meknes` | 200, eight layer slots, unavailable observations | Genuine inventory; no fabricated products |
| `/api/geo/catalog?city=fes` | Same, separate study area | No cross-city fallback |
| `/api/geo/context?city=meknes&bbox=-5.589,33.86,-5.519,33.93&zoom=13.2&limit=2500` | 503, FeatureCollection-shaped unavailable response | OSM snapshot missing; meaningful detail and server warning |
| Equivalent Fes context | 503 | Fes snapshot missing |
| Context with temporary valid test geometry | 200, spatially filtered and bounded | Geometry tests only; not acquired OSM |
| Invalid bbox | 422 | WGS84 bounds validation |
| Unknown study-area context | 404 with `Unknown study area` | Domain error, distinct from missing API route |

Unregistered-place catalogs retain their existing HTTP 200 unavailable-inventory contract to support worldwide geographic exploration; they never inherit Meknes products/demo years. Catalog file read/configuration failures return logged 503s. Invalid snapshots return 422; inaccessible snapshots return logged 503s. The frontend surfaces route failures and unavailable-source messages; no successful empty-data fallback was introduced. Independent external basemap/context rendering remains separate from missing environmental rasters.

## 3. Existing data and acquisitions

At inspection there were no local OSM snapshots, scientific TIFFs or configured real environmental products. Upload inspection saves quality reports/database metadata; it does not process satellite scenes or publish map layers. Existing analytics/ML use explicitly labelled synthetic records. No user data was moved/deleted.

| Source | Discovered/checked | Actual local download |
| --- | --- | --- |
| OSM Meknes/Fes | Existing bounded queries expanded with waterways; both public endpoints attempted for each city | **None**, DNS failed at both hosts |
| Landsat 8/9 C2 L2 | Official USGS STAC SR/ST collections identified; bounded recent/historical city queries attempted | **None**; no actual scene identifiers/acquisition dates verified |
| Sentinel-2 L2A | Official CDSE STAC service/collection identified; bounded recent/historical city queries attempted | **None**; no actual city scene records/dates verified |
| WorldPop Morocco Global1 2020 | Verified official product page and direct TIFF link | **None**; direct download failed DNS |
| WorldPop Global2 Morocco 2026 | R2025A v1 release evaluated; exact 2026 item not machine-verified | **None**; no 2026 file claimed |

No exact Landsat/Sentinel-2 acquisition dates, WRS path/row, cloud percentages or footprints can honestly be reported for these cities from the failed queries. No gap was filled with synthetic observations. The WorldPop **reference year 2020** is not an acquisition date; the official page states **production 2018-11-01**, WGS84, approximately 3 arcseconds, people/pixel, Random Forest-based dasymetric estimates, DOI 10.5258/SOTON/WP00645. Its download link is:

`https://data.worldpop.org/GIS/Population/Global_2000_2020/2020/MAR/mar_ppp_2020.tif`

Sources: [WorldPop product](https://hub.worldpop.org/geodata/summary?id=6394), [Global2 release catalog](https://hub.worldpop.org/project/categories?id=3), [USGS STAC](https://www.usgs.gov/landsat-missions/spatiotemporal-asset-catalog-stac), [CDSE STAC](https://documentation.v1.dataspace.copernicus.eu/APIs/STAC.html). Global2 R2025A v1 alpha status must be preserved; do not apply Global1 metadata to it.

## 4. Files actually stored

Only acquisition/diagnostic reports exist under `backend/data`:

```text
backend/data/catalogs/osm-meknes-acquisition.json
backend/data/catalogs/osm-fes-acquisition.json
backend/data/catalogs/discovery-report.json
backend/data/catalogs/api-runtime-check.json
backend/data/catalogs/api-inprocess-check.json
backend/data/raw/worldpop/mar_ppp_2020.tif.acquisition.json
```

These report attempts, errors, queries, extents and checked times. **No `.tif`, processed context `.geojson` or published environmental catalog exists.** The WorldPop `.tif.acquisition.json` filename is a sidecar, not a TIFF. Runtime-check evidence records denied local TCP access, while in-process-check evidence records the successful source route contracts.

Successful future OSM runs retain byte-original Overpass JSON plus query/retrieval/OSM-base timestamps, SHA256, license, attribution, extent and processed-feature counts under `raw/osm/<city>` and `processed/<city>/context.geojson`. Reuse avoids duplicate requests; explicit `--refresh` archives prior processed snapshots. Whole OSM ways/relations can exceed the bounded query extent; that rectangle is not an administrative boundary. Unmapped heights stay null. Existing legacy snapshot/catalog paths remain supported.

Future raw Landsat/Sentinel-2/WorldPop files belong under `raw/<provider>`; processed outputs under `processed/<city>`. The catalog auto-discovers `catalogs/environmental.json`, then the legacy catalog; explicit `MAP_DATA_CATALOG` takes precedence. Raw/processed assets and partial downloads are ignored by Git. Compose now mounts `backend/data` at `/app/data`; container catalog paths still need to be container-visible. Docker execution was not verified.

## 5. Reproduce acquisition when network access is available

```sh
.venv/bin/python -c 'import rasterio; print(rasterio.__version__)'
.venv/bin/python scripts/ingest_osm.py meknes
.venv/bin/python scripts/ingest_osm.py fes
.venv/bin/python scripts/discover_data.py
.venv/bin/python scripts/download_asset.py \
  --url https://data.worldpop.org/GIS/Population/Global_2000_2020/2020/MAR/mar_ppp_2020.tif \
  --output backend/data/raw/worldpop/mar_ppp_2020.tif
```

OSM tries each configured endpoint once, bounds response size and respects busy/rate responses with a capped wait; it does not hammer an unavailable service. If public Overpass remains unavailable, use an actual Overpass JSON export from another machine/service and preserve its actual query:

```sh
.venv/bin/python scripts/ingest_osm.py meknes \
  --input /absolute/path/meknes-overpass.json \
  --query-file /absolute/path/actual-query.overpassql
```

Repeat with `fes` and its actual export. Omitting `--query-file` records the original query as unknown rather than inventing it. [Geofabrik Morocco](https://download.geofabrik.de/africa/morocco.html) offers a genuine alternative country PBF: extract only city AOIs with Osmium/QGIS, retain its source/license/timestamps, then explicitly normalize/validate geometry for the context schema. The current importer accepts Overpass JSON, **not PBF directly**. No alternate download was performed after systemic DNS failures.

Discovery is limited to ten recent records per collection/time query, followed by cloud <=20%, platform and geometry checks. It is a candidate finder, not exhaustive historical search or a guarantee of AOI cloud-free pixels. Recent interval starts 2025-01-01; historical Landsat 2015–2020 and Sentinel-2 2017–2020. Candidates preserve source asset links/identifiers and whether they cover the query extent. A real attributed study boundary is still needed for complete study-area coverage validation. Metadata files never activate layers.

## 6. Access requirements and processing

- **USGS:** public metadata discovery is separate from protected asset delivery. [EarthExplorer](https://earthexplorer.usgs.gov/) scene downloads may require a free USGS ERS account; M2M automation requires the account/application-token workflow. Download only the selected L2SP scene's MTL, ST_B10, SR_B4/B5/B6, QA_PIXEL and QA_RADSAT. [AWS requester-pays access](https://www.usgs.gov/software/landsat-stac-direct-requester-pays-download) requires AWS credentials/billing configuration; it is not an anonymous-download assumption or necessary for local processing. No credentials were supplied or bypassed.
- **CDSE:** [STAC discovery](https://documentation.v1.dataspace.copernicus.eu/APIs/STAC.html) and [OData downloads](https://documentation.dataspace.copernicus.eu/APIs/OData.html) have different access requirements. Product download requires a registered/verified CDSE account and OAuth bearer token; obtain it following [official token documentation](https://documentation.dataspace.copernicus.eu/APIs/Token.html), including 2FA when enabled. Keep tokens outside frontend/catalogs/Git. On 2026-10-16 CDSE announced an [additional STAC endpoint](https://dataspace.copernicus.eu/news/2026-10-16-new-sfeos-stac-catalogue-endpoint) operating in parallel with the current one. The script uses the current `stac.dataspace.copernicus.eu/v1` endpoint. No authenticated downloader was added. Sentinel-2 is optical and does not supply thermal surface temperature.
- **WorldPop/OSM:** the selected public downloads do not require credentials; this session failed before reaching their servers.
- **Local processing:** needs Rasterio/GDAL and supplied, attributed WGS84 study geometry. No Earth Engine or paid API is required. Rasterio installation was attempted but unavailable from this environment's package index/network. Python 3.12 is the supported documented environment; this existing `.venv` is Python 3.14.

Landsat now supports both cities through `--city`, retaining Kelvin scientific LST (`DN*0.00341802+149`), converting to Celsius only in frontend legend/inspection. Reflectance scales before NDVI/NDBI; QA/nodata/alignment/coverage checks and source hashes remain. Legacy Celsius products retain their declared units. Exact processing commands:

```sh
.venv/bin/python scripts/process_landsat.py \
  --city meknes --scene-dir /absolute/path/real-extracted-L2SP-scene \
  --boundary /absolute/path/meknes-study-area.geojson \
  --output-dir backend/data/processed/meknes/landsat \
  --catalog backend/data/catalogs/environmental.json

.venv/bin/python scripts/process_landsat.py \
  --city fes --scene-dir /absolute/path/real-extracted-L2SP-scene-covering-fes \
  --boundary /absolute/path/fes-study-area.geojson \
  --output-dir backend/data/processed/fes/landsat \
  --catalog backend/data/catalogs/environmental.json
```

See [LANDSAT_PIPELINE.md](LANDSAT_PIPELINE.md) for filenames/MTL/boundary requirements and [POPULATION_PIPELINE.md](POPULATION_PIPELINE.md) for exact count-subsetting commands/metadata. No new real products were processed or registered. The current annual catalog supports one product per theme/year; multiple same-year acquisitions need acquisition IDs, not silent overwrite.

## 7. Operational availability and verification

Real **LST, NDVI, NDBI, population and local OSM layers remain unavailable for both cities**. Their implementations/catalog paths exist; that is not a successful data connection. The synthetic lab and existing analytical/ML/database/upload functionality remain separate. Frontend code preserves independent visibility, actual-source legends, NoData and raster sampling, but no genuine layer could be loaded or visually verified here.

Validation commands and results are recorded in [IMPLEMENTATION.md](IMPLEMENTATION.md). Tests cover API registration/identity, both cities, viewport/limit filtering, explicit missing data, metadata/provenance, offline OSM raw retention, downloader HTML rejection/partial preservation, Kelvin display conversion, annual population reference periods and count units. Raster tests require Rasterio and skip explicitly when absent. Test geometries/rasters are temporary fixtures, never shipped observations.

Remaining acceptance work: resolve the live-server identity/proxy 404 using the diagnostic from an unrestricted terminal; enable data/package access; acquire and validate genuine files/boundaries; process and inspect each city's real products; run all raster tests with Rasterio; verify real layers and NoData in a browser. No browser, GPU, Docker or live-provider success is claimed.
