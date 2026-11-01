# Implementation checklist
1. Foundation: React/Vite, FastAPI, SQLAlchemy, PostGIS Compose and SQL initialization.
2. Geospatial: MapLibre, deck.gl analytical polygons, picking, camera, timeline, configurable providers.
3. Data engineering: deterministic synthetic fixtures, CSV/GeoJSON quality inspection; raster utilities.
4. Analytics: weighted vulnerability, clustering/PCA/anomalies, regression evaluation and SHAP.
5. Integration: ten workspaces, API-driven charts, selection, settings, uploads and exports.
6. Verification: backend algorithm/API tests, frontend build, deployment documentation.

Status is updated after validation. Real satellite acquisition, validated land-cover classification,
production authentication and distributed job workers require further work; never imply these are connected.

## Verification report
- Foundation, map workspace, synthetic analytics, upload inspection and documentation: implemented in source.
- Python syntax: passed compileall.
- Dependency installation: blocked by DNS/network access to PyPI; npm install did not complete.
- Backend runtime tests and frontend compilation: unverified; build attempt failed because TypeScript was not installed.
- Browser visual QA and Docker execution: not performed.
- Phases 2–7 therefore remain partially verified. Outstanding functionality is enumerated in README; no complete production MVP claim.

## Local launch verification — 2026-10-30
- Backend running on 127.0.0.1:8000, using local SQLite.
- Frontend running on 127.0.0.1:5173; production build passed.
- All six backend workflow tests passed, including regression evaluation and SHAP additivity.
- Frontend HTML/module and proxied API health/overview returned HTTP 200.
- Browser visual verification was not performed. Demonstration-data limitations remain.

## Atlas improvement — current checkout

Earlier verification notes above describe the initial implementation; this section records the current work.

| Phase | Changes and files | Working paths and connected data | Remaining gaps |
| --- | --- | --- | --- |
| 1: inspection | Read frontend, backend, schemas, tests, docs and ingestion script. No initial edits. | Traced 144 fixtures to `analytics.demo()` / `analytics.geo()` and `/api/geo/areas`; traced separate catalog/context map APIs. | No screenshots were present in the conversation. No Git metadata exists in this directory. |
| 2: JavaScript | Verified existing `.jsx` / `.js`, package scripts, entry point and Vite config; removed unused deck.gl dependencies in `frontend/package.json` and lockfile. | Vite builds without a TypeScript compiler. Application source was already migrated in this checkout. | Transitive library type declarations are dependency internals; no application TS migration remains. |
| 3: geography | `backend/app/geography.py`, `scripts/ingest_osm.py`: WGS84/geometry validation, offline Overpass import, automatic output-directory creation. | Atlas uses context geometry rather than `/api/geo/areas`; bounded STRtree queries, source provenance, unmapped heights stay null. | OSM download attempted and failed DNS for both hosts. No real footprints/boundaries connected locally. |
| 4: thematic data | `MapCanvas.jsx`, `catalog.js`, `geography.py`: observed polygon/point datasets, viewport endpoint, provenance/date safeguards, raster sampling API. | Dated raster overlays, polygon choropleths, anomaly points/polygons and explicitly synthetic raster lab. | No actual environmental products connected. Products require upstream scientific processing and correct units/palettes. |
| 5: interaction / 3D | `MapCanvas.jsx`, `UrbanMap.jsx`, `map.css`, `main.jsx`: default atlas page, larger canvas/readable panels, pixel inspection, 2D/3D camera and provider-aware layers. | Real-height-only extrusion path; configured DEM/satellite paths; synchronized comparison; opacity and selection updates avoid geometry reconstruction. | Actual height coverage and DEM/satellite behavior cannot be verified without datasets/providers. Browser execution tool unavailable. |
| 6: API integration | `UrbanMap.jsx`, `geography.py`, `.env.example`, `MAP_WORKSPACE.md`, `map-catalog.example.json`: source-specific inspection and independent map acquisition years. | Existing analytics/database/navigation retained; observations route through catalog, features and sample APIs. | Inspection reports selected product, not a multi-product spatial join. Multiple acquisitions within a year need acquisition IDs. |
| 7: verification | `backend/tests/test_geography.py`, `frontend/src/map/catalog.test.js`; README and data-source documentation refreshed. | Frontend build passed; 4 frontend tests passed; 15 backend tests passed including 6 existing workflows. | 1 raster reprojection test skipped: Rasterio missing; offline installation unavailable. No browser visual QA, live-source verification or GPU benchmark. Large MapLibre/chart chunks still trigger Vite's size advisory. |

This is an implemented and tested data/rendering foundation, not completed visual acceptance. Download actual geography and scenes, install Rasterio, configure licensed providers, attach reference screenshots and perform browser verification before claiming the requested final GIS experience is complete.

## Phase 1 — local Landsat environmental pipeline

### Implemented

- `backend/app/landsat.py`: Landsat 8/9 Collection 2 L2SP local ingestion; grouped JSON/text MTL parsing; product/satellite/acquisition/calibration checks; original-band filename and alignment validation; bounded AOI reading; QA/nodata/saturation masking; scaled Celsius LST, NDVI and NDBI; common projected grid and study-polygon clipping; output coverage/validity gates; tiled GeoTIFFs with overviews and provenance; manifests and catalog registration with conflict protection.
- `scripts/process_landsat.py`: reproducible offline CLI, configurable CRS/resolution/resampling/thresholds, explicit yearly replacement and a test-fixture mode that cannot register observations.
- `backend/app/raster_tiles.py`: local 256-pixel XYZ rendering using bounded WarpedVRT reads, source palette/range, transparent nodata, validated addresses and a capped modification-aware cache.
- `backend/app/geography.py`: catalog-only local raster tile API, richer scientific sampling metadata and rejection of synthetic-test catalog products. Existing context, search, demonstration, feature and analytics endpoints remain available.
- `backend/app/raster.py`: inspection now includes transform, dtypes, units and tags, alongside existing metadata.
- `frontend/src/map/MapCanvas.jsx`, `UrbanMap.jsx`, `catalog.js`, `map.css`: independent observed-layer visibility, separate raster sources, per-comparison-year resolution, selected-product legends/pixel inspection, acquisition/grid/product/processing/quality provenance. JavaScript/JSX only; existing context and synthetic modes retained.
- `backend/tests/test_landsat.py`, `test_geography.py`, `frontend/src/map/catalog.test.js`: scientific, provenance, catalog, geometry/raster and independent-visibility tests; synthetic fixtures are confined to tests/temporary outputs and explicitly labelled.
- `.github/workflows/ci.yml`: frontend tests included; explicit Rasterio import after dependency installation prevents a dependency-incomplete CI environment from silently skipping the raster workflow.
- Documentation updated: `DATA_SOURCES.md`, `METHODOLOGY.md`, `MAP_WORKSPACE.md`, this report and README; new [LANDSAT_PIPELINE.md](LANDSAT_PIPELINE.md) provides exact input, boundary, processing and application commands.

### Validation performed

- Frontend production build passed. Existing map/chart bundle size advisory remains.
- Frontend: 7 tests passed, including independent visibility, acquisition-specific rendering metadata and fixture rejection.
- Backend: 38 tests passed; 8 skipped because Rasterio is not installed locally. Existing analytical/ML/SHAP/upload workflows passed. The skips include the original raster-sampling test and seven new raster integration cases.
- Python syntax compilation and CLI help passed; local documentation links/code fences checked.
- Installing Rasterio was attempted, but PyPI DNS resolution failed. No matching local cached installation was found. The raster-dependent code is implemented and statically checked, but its runtime behavior has not been verified here.

### Scientific and operational limitations

No downloaded Landsat scene or documented study boundary was supplied; no real Meknes acquisition has been processed or connected. Synthetic numerical tests do not establish real-data scientific acceptance. No browser visual QA was performed.

This phase supports Landsat 8/9 L2SP T1/T2; Landsat 4–7, L1, L2SR-only and ARD are rejected. Processing requires a supplied attributed WGS84 boundary including the project's Meknes reference point, and does not invent administrative geometry. Missing values remain missing. Additional aerosol/ST_QA/confidence/uncertainty policies, automatic acquisition, compositing, multiple acquisitions per calendar year and real-data accuracy/reference comparisons remain future work.

The pipeline uses the existing file catalog and leaves database architecture and synthetic dashboard engines intact. Filesystem product publication and catalog update are separate operations; validated products are retained with an explicit error if catalog writing fails. Use one catalog-writing process at a time. A dependency-complete full test run and a real-scene run are required before calling the workflow scientifically validated.

## Premium UI/application upgrade — Stage A

Inspected the actual UI, map lifecycle, catalog/API routes and architecture/methodology/source/database/model documentation. The audit and risk assessment are in [PREMIUM_UPGRADE.md](PREMIUM_UPGRADE.md).

Implemented centralized visual tokens, application enclosure, icon navigation, accessible workspace controls, responsive analytical layouts and lazy workspaces. Moved analytical/chart imports out of the app entry point. Preserved risk, clustering, evaluation, SHAP, dataset inspection/export and settings behavior; SHAP now has an explicit sample selector tied to its prediction ID. Geography and analytical support are distinct frontend state concepts. The initial header search covers registered study areas; general geocoding follows in Stage C.

Stage A checks: frontend tests and production compilation executed; no browser visual verification claimed. Map panel redesign/source lifecycle and backend/catalog/geocoder integration are subsequent stages.

## Premium UI/application upgrade — Stages B–E

The implementation and verification details, initial source audit, study-area registration instructions and provider policy are recorded in [PREMIUM_UPGRADE.md](PREMIUM_UPGRADE.md).

| Stage | Implemented changes | Checks and limits |
| --- | --- | --- |
| A | Central tokens, powder-blue/charcoal/warm-white composition, icon navigation, contextual header, lazy workspaces, redesigned charts/tables, explicit synthetic statuses, prediction/sample identity, dataset inspection/export. | Frontend tests/build passed. No financial reference image was present. |
| B | Optional map panels, per-layer opacity/visibility/source information, raster/point/polygon/line representations, actual-height buildings, contextual compatible sampling, camera-state restoration, compatible before/after with source/date labels. Context sources use setData; paint changes do not recreate geometry. | Frontend build/tests passed. WebGL appearance/GPU timing unverified. |
| C | Existing `/api/geo/search` gains Photon place scope; existing `/api/cities` lists trusted registered areas. Debounce/cancellation/cache/rate limiting, keyboard suggestions, provider errors, source attribution and study-boundary registration. Unregistered cities receive no catalog/demo fallback. | Existing frontend/backend tests passed. Live provider probe failed in the restricted network. |
| D | Eight layer slots, explicit scientific status and processing availability, catalog diagnostics, public metadata allowlist, source band/CRS/unit/provenance checks, derived LST min/max display ranges, shared local comparison coloring with unchanged scientific values. Existing Python engines/database architecture retained. | 13 frontend tests and 51 backend tests passed; 8 raster integration tests skipped for missing Rasterio. Tests cover cross-city leakage, provider failures/cache/limits, registry identity, invalid metadata and API docs. |
| E | Production compilation, frontend/backend suites, Python syntax, doc-link checks and startup probes; responsive styles at desktop/laptop, tablet and mobile breakpoints; reduced-motion behavior. | Local server binding fails with EPERM on ports 5173/8000. Browser execution unavailable. No screenshots or laptop/tablet/mobile browser visual checks performed; those acceptance items remain incomplete. |

Files include frontend `main.jsx`, `tokens.css`, `style.css`, `components/`, `workspaces/`, `lib/api.js`, `map/`, package files; backend `geography.py`, `study_areas.py`, `geocoding.py`, `catalog_metadata.py`, `landsat.py`, `raster_tiles.py`, API docs routing and integration tests; README, source/methodology/map/model/architecture docs, example catalogs/registry and `.env.example`.

The frontend entry bundle is approximately 247 kB (77 kB gzip), with analytics and MapLibre lazy-loaded separately. The MapLibre module still triggers Vite's size advisory. No external dependencies were added; unused Framer Motion was removed. SQLite local startup and existing backend tests remain functional. Docker is optional.

No actual environmental observations, city boundaries, remote geocoder results or model accuracy have been fabricated. Real data acquisition, dependency-complete raster testing, live geocoder/provider verification and browser visual/responsive acceptance remain outstanding. Do not treat implemented responsive CSS or a passing build as visual acceptance.

## Edge-to-edge viewport layout

Removed the decorative outer blue background, body spacing, maximum application width, dark frame padding, enclosure shadow and outer application/header rounding in `frontend/src/style.css`. The shell now spans 100% width and the full viewport height, with a 100vh/100dvh minimum and retained internal workspace scrolling. Tablet/short-laptop overrides no longer restore outer gutters. Mobile navigation and all internal content spacing remain intact; short desktop navigation can scroll rather than being cropped. Production compilation was run; browser visual verification remains unavailable.


## Geographic API and real-data acquisition — 2026-10-31

See [DATA_ACQUISITION_REPORT.md](DATA_ACQUISITION_REPORT.md) for the full investigation, source/access details, saved audit files and unresolved deployment/data limitations; [POPULATION_PIPELINE.md](POPULATION_PIPELINE.md) documents native count clipping.

Implemented changes:

- `backend/app/main.py`, `scripts/check_api.py`: loaded-source identity, registered-route diagnostics, separate live/proxy versus in-process checks. Source routes/proxy were already aligned; no guessed prefix change. Live 404 cause remains unconfirmed because local sockets/process inspection were denied.
- `backend/app/geography.py`, `catalog_metadata.py`: structured logged 503 for missing context, city identity checks, processed/legacy path compatibility, automatic catalog discovery, annual model-reference metadata, source/unit/CRS and release/reference-year validation. Existing city-separated catalogs, viewport STRtree and limit contracts preserved.
- `scripts/ingest_osm.py`: duplicate avoidance, explicit refresh/archive, raw byte retention/hash/query/timestamps/license, bounded endpoint attempts, failure audits, waterways and geometry validation; unknown building heights stay null. Both real city acquisitions failed DNS.
- `scripts/discover_data.py`, `download_asset.py`: bounded genuine USGS/CDSE discovery; single explicit public asset download with size limits, validation/hash and failure reports; HTML and existing-partial safeguards. Actual requests failed DNS; no candidate acquisitions or actual rasters are claimed.
- `backend/app/landsat.py`, `scripts/process_landsat.py`: Meknes/Fes selection, Kelvin scientific storage with unchanged documented QA/scaled-reflectance index workflow and acquisition-specific display ranges. Legacy Celsius datasets retain their units.
- `scripts/prepare_population.py`: sourced model metadata, complete footprint coverage and bounded native-grid clipping, count units, missing/zero distinction, source/boundary hashes and manifests, predicted catalog status with annual reference year, preserved alpha release. No actual population raster processed; integration tests skipped without Rasterio.
- Frontend `lib/api.js`, `map/catalog.js`, `UrbanMap.jsx`, `MapCanvas.jsx`, `workspaces/DataSources.jsx`: visible route diagnostics, waterway context, display-only Kelvin conversion, annual estimate labels/provenance. Existing JavaScript/JSX, synthetic mode, UI, analytical engines/database/upload flow retained.
- `docker-compose.yml`: persistent data-directory mount. `.gitignore`: excludes large raw/processed assets and partials. README, `.env.example`, data-source/methodology/map/Landsat docs and new acquisition/population guides updated. No Docker runtime/browser verification.

Final verification:

| Check | Result |
| --- | --- |
| `npm --prefix frontend test` | **15 passed** |
| `npm --prefix frontend run build` | **Passed**; existing MapLibre size advisory (~1.10 MB lazy chunk) |
| `cd backend && ../.venv/bin/python -m pytest -q` | **60 passed, 10 skipped**; skips require missing Rasterio |
| Python syntax compilation and both processing CLI help commands | Passed |
| In-process diagnostic, both cities | Catalogs 200; missing contexts explicit 503; application identity/routes verified |
| Actual TCP backend/Vite diagnostic | Failed with `Operation not permitted`; runtime identity/proxy unverified |
| Requested OSM commands | Both failed at both Overpass hosts with DNS errors; no fake geometry |
| USGS/CDSE discovery and selected public WorldPop TIFF | DNS failures logged; zero downloaded rasters |
| Browser/WebGL, real-data pixels, Docker | Not verified |

Dependency warnings from Starlette/httpx and physical-core detection were observed; no test failures remain. Rasterio installation was attempted and failed with unavailable package/network access. The local environment is Python 3.14; supported documented development/CI uses Python 3.12. A complete dependency-installed raster run is still required.

No real OSM GeoJSON, environmental TIFF or populated scientific catalog exists under `backend/data`. Only failure/diagnostic JSON reports were saved. No scientific layer is operational for either city from this session's acquisitions. Missing attributed study boundaries, real source assets, dependency-complete raster tests, confirmed live routing and browser inspection remain required before acceptance.
