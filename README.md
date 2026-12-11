# UrbanPulse AI

An environmental intelligence application with geographic place search and configurable study areas. **Meknes and Fes, Morocco** remain the initial research/demo areas. It combines an interactive geographic atlas, environmental analysis, machine learning experiments and dataset quality inspection.

## How to run the app locally

Use two terminal windows: one for the Python backend and one for the React frontend. The commands below are for macOS/Linux and must run from the project folder.

### Already installed on this computer

This checkout already has a working `.venv` (Python 3.14) and frontend dependencies. Start both servers and verify the API with one command:

```sh
cd /Users/abc/Desktop/urbanPlase_ai
npm start
```

If old project servers already occupy ports 8000 or 5173, replace them with:

```sh
npm start -- --restart
```

The restart command checks each listener's process type and working directory before stopping project-owned listeners. It refuses unrelated services. It starts Uvicorn with reload enabled, explicitly configures Vite to use that backend, and verifies health, OpenAPI, catalog and context for Meknes and Fes directly and through the proxy. It reports success only when those contracts pass. Missing genuine OSM snapshots remain explicit 503 responses, not fabricated geometry. Logs are in `.runtime/backend.log` and `.runtime/frontend.log`; the HTTP diagnostic report is `.runtime/api-check.json`. Keep the terminal open; Ctrl+C stops both servers. Run this from your normal macOS Terminal if the agent session denies local ports.

For separate terminals instead:

```sh
# Terminal 1
cd /Users/abc/Desktop/urbanPlase_ai
.venv/bin/python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

```sh
# Terminal 2
cd /Users/abc/Desktop/urbanPlase_ai
npm --prefix frontend run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open **http://127.0.0.1:5173**. Keep both terminals open. `npm run dev` at the project root starts only the frontend; the backend needs its own command. The backend command enables automatic Python reloads during development so later route changes are loaded.

Before starting another copy, check **http://127.0.0.1:5173** and **http://127.0.0.1:8000/api/system/health**: servers may already be running. To see which processes occupy the ports on macOS:

```sh
lsof -nP -iTCP:8000 -iTCP:5173 -sTCP:LISTEN
```

Stop an existing server with Ctrl+C in its original terminal before restarting it. A listening process alone does not prove that its API is healthy; use the health URL above.

### 1. Check the requirements

For a fresh setup, Python 3.12 and Node.js 22 (which includes npm) are the CI baseline. This computer currently has Python 3.14 and Node.js 24; its installed environment also loads the backend and builds the frontend. Internet access is needed to install dependencies and load public basemap tiles.

```sh
python3.12 --version
node --version
npm --version
```


PostgreSQL, Docker and external data credentials are not required for local startup. The backend uses a local SQLite database by default.

### 2. Install dependencies — first run only

Open a terminal and enter the project directory. On this computer:

```sh
cd /Users/abc/Desktop/urbanPlase_ai
```

If you move the project, replace that path with its new location.

Create a Python environment and install backend and frontend dependencies:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r backend/requirements.txt
npm --prefix frontend ci
```

If a working `.venv` already exists, keep it and run the installation commands without recreating it. No virtual-environment activation is needed when using the explicit `.venv/bin/` commands below.

### 3. Start the backend — terminal 1

From the project root:

```sh
cd /Users/abc/Desktop/urbanPlase_ai
.venv/bin/python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

Keep this terminal open. Wait for `Application startup complete`.

- API health check: http://127.0.0.1:8000/api/system/health
- Interactive API documentation: http://127.0.0.1:8000/docs

### 4. Start the frontend — terminal 2

Open another terminal window and run:

```sh
cd /Users/abc/Desktop/urbanPlase_ai
npm --prefix frontend run dev -- --port 5173 --strictPort
```

The shorter `npm run dev` command also works with Vite's default port; the command above stops with an error if port 5173 is already occupied. Keep the frontend terminal open, then visit **http://localhost:5173** in your browser. Vite forwards `/api` requests to the backend on port 8000.

### 5. Stop or restart the app

Press **Ctrl+C** in both terminals to stop the servers. On later runs, repeat steps 3 and 4; reinstall dependencies only when they change.

### What you should see

The application opens on the Urban Intelligence Map. Dashboard analytics use clearly labelled synthetic demonstration data. The real OSM, satellite, terrain and model files are git-ignored. In a fresh clone, run the acquisition commands under *Connect geographic and environmental data*; until then, the map shows each product as unavailable. Dark/light and satellite basemaps need internet access; terrain is served locally from the Copernicus DEM.

To download actual OSM context for Meknes, run this from the project root in a third terminal, then refresh the app:

```sh
.venv/bin/python scripts/ingest_osm.py meknes
```

This requires access to an Overpass server. If downloading fails, you can still use the app and its synthetic analytical lab. See [Geographic workspace setup](docs/MAP_WORKSPACE.md) for offline imports, environmental datasets and provider configuration.

### Common startup problems

- **`python3.12: command not found`:** this computer has Python 3.14, with a working `.venv`; use the existing-environment commands above. For a fresh setup, install Python 3.12 or use a compatible installed interpreter (`python3 -m venv .venv`). Check `python3 --version` first and do not recreate a working environment unnecessarily.
- **`No module named uvicorn` or another missing Python module:** run `.venv/bin/python -m pip install -r backend/requirements.txt` from the project root.
- **Frontend reports API errors:** check that terminal 1 is still running and open the API health-check URL above.
- **Port 8000 or 5173 is already in use:** stop the existing server with Ctrl+C in its terminal before starting another copy.
- **`EPERM` / `Operation not permitted` when binding a port:** a restricted execution session may prohibit local servers. Run the commands in your normal macOS Terminal. This differs from an occupied port (`Address already in use` / `EADDRINUSE`).
- **Basemap tiles or OSM downloads fail:** check internet/provider access. Missing external data does not mean environmental measurements exist locally.
- **Raster sampling reports Rasterio is missing:** install the complete backend requirements in the same `.venv` used to start the API.

## Run with Docker instead

Docker Compose is an alternative to the two-terminal setup and starts PostgreSQL/PostGIS, the backend and frontend together. Install and start Docker Desktop first. From the project root, create `.env` if it does not already exist:

```sh
cp .env.example .env
```

Edit `.env` and replace `POSTGRES_PASSWORD` with your own local password, then run:

```sh
docker compose up --build
```

Open http://localhost:5173. API documentation is available at http://localhost:8000/docs. Stop with Ctrl+C, or run `docker compose down` from another terminal. Do not run the local servers and Compose simultaneously on the same ports.

PostGIS initializes on first volume creation. Database data persists in the `pgdata` volume. The default Compose setup does not mount local OSM snapshots or an environmental catalog into the API container; configure mounts/environment separately if you need those datasets. The frontend container runs Vite for local development.

SQL migration 001 is an initial schema; versioned migration tooling is not yet implemented. Persistent upload metadata is stored in datasets; demonstration observations and fitted models are generated in process, not persisted database records.


## Technologies used

The frontend uses **JavaScript and JSX**, with no application TypeScript source or TypeScript compiler requirement. The backend uses **Python and FastAPI**.

| Part | Technology | What it does in this project |
| --- | --- | --- |
| Interface | React 19, JavaScript, JSX | Renders the ten workspaces, controls and analytical panels. |
| Frontend tooling | Vite 6 | Runs the development server, proxies API requests and builds the frontend. |
| Styling | Tailwind CSS 4 and custom CSS | Provides the edge-to-edge warm-white workspace, charcoal sidebar, responsive layouts and map panels. |
| UI icons and interactions | Lucide React, CSS transitions | Consistent icons, modest interaction feedback and reduced-motion support. |
| Charts | Recharts | Displays time series, scatter plots, model evaluation and SHAP contributions. |
| Map | MapLibre GL JS 5 | Renders basemaps, rasters, geographic polygons, anomalies and mapped-height buildings. |
| API | FastAPI, Pydantic, Uvicorn | Validates requests and serves analytics, datasets and geographic endpoints. |
| Numerical analysis | NumPy, Pandas, scikit-learn | Calculates indicators, clustering, PCA, correlations and regression evaluation. |
| Explainability | SHAP | Explains individual random forest estimates. |
| Geometry and indexing | Shapely | Validates geometries and uses STRtree indexes for viewport queries. |
| Raster sampling | Rasterio | Reads GeoTIFF pixels and transforms click coordinates to the raster CRS. Requires the dependency to be installed. |
| Database access | SQLAlchemy, Psycopg | Stores upload inspection metadata; supports SQLite and PostgreSQL. |
| Spatial database | PostgreSQL 17 with PostGIS 3.5 | Provides the spatial research schema when using Docker Compose. |
| Tests | pytest, HTTPX/TestClient, Vitest | Checks backend workflows and frontend data-integrity helpers. |
| Local infrastructure | Docker and Docker Compose | Runs the frontend, API and spatial database together. |

GeoPandas, PyProj, SciPy and XGBoost are also listed in the backend requirements. A full GeoPandas ingestion workflow and XGBoost model comparison are not currently integrated. MapLibre handles the current map layers directly; deck.gl is not required by this implementation.

## What the app currently does

The application has ten navigation sections in a compact responsive sidebar. The atlas is the opening view; analytical pages have their own layouts and charts load lazily. Available functionality must be distinguished from connected data. **The Intelligence Map runs on genuine downloaded data for Meknès and Fès** (OSM, Landsat 8/9, Sentinel-2, Copernicus DEM, ESA WorldCover, WorldPop, plus validated LST-anomaly models); **the analytical dashboard pages still use synthetic demonstration records.** See [the real-data atlas report](docs/REAL_DATA_ATLAS.md).

| Workspace | What it does | How it works and current scope |
| --- | --- | --- |
| Overview | Summarizes temperature, vegetation, built-up indicators and vulnerability; shows historical charts. | FastAPI calculates city/year statistics from deterministic demonstration records. |
| Urban Intelligence Map | Four distinct modes (Geographic Explorer, Real Observations, Predictive Analysis, Synthetic Laboratory) with 3D terrain, inspection, measurement, hotspots, swipe comparison and export. | MapLibre draws OSM vector tiles, server-rendered GeoTIFF tiles and Copernicus DEM terrain served by the backend. Missing sources stay unavailable. |
| Heat Intelligence | Shows temperature history and the relationship between vegetation and temperature. | Uses synthetic records for charts. The API also calculates hotspots above mean temperature plus 1.5 standard deviations and LST/NDVI correlation. |
| Urban Expansion | Compares built-up and vegetation indicator trends over time. | Uses synthetic NDBI/NDVI means. It does not classify satellite images or calculate observed urban expansion area. |
| Environmental Risk | Lets users adjust weights for heat, vegetation deficit, built-up intensity and population. | The backend normalizes weights and computes a custom 0–100 demonstration index. It is not an official risk assessment. |
| Pattern Discovery | Runs clustering and anomaly experiments and shows PCA projections and group profiles. | Standardizes LST, NDVI, NDBI and population, then applies K-means, DBSCAN, hierarchical clustering or Isolation Forest. |
| Predictive Analytics | Compares a linear baseline and random forest using evaluation metrics. | Trains on synthetic 2015–2022 records and evaluates on synthetic 2025 records; reports MAE, RMSE, R² and grouped cross-validation MAE. |
| AI Explainability | Shows which inputs contribute to a random forest estimate. | SHAP returns a base value and signed feature contributions. An explicit 2025 synthetic sample selector is shared with prediction. Clicking a valid synthetic 2025 anomaly can select the same sample; real features are never treated as fixture IDs. |
| Data Sources | Inspects uploaded CSV/GeoJSON and lists saved quality reports. | Reports row counts, missing values, duplicates, invalid geometry counts and preview rows; stores inspection metadata in the database. |
| Settings | Explains workspace configuration and resets basic city/year/theme selections. | Provider configuration comes from environment variables and the dataset catalog; settings are not persisted as user accounts/preferences. |

The interface also supports city selection and JSON export of the current analytical result or demonstration features. Export is not a download of the rendered basemap or an environmental GeoTIFF.

### Geographic atlas

The map has four modes, each with its own panel, legend and inspector:

1. **Geographic Explorer:** OSM buildings, roads, land use, green space, water and POIs as coloured vector tiles, with layer toggles and counts, search, live viewport statistics, a full-tag feature inspector and the municipal boundary. No heatmap.
2. **Real Observations:** Landsat LST/NDVI/NDBI, Sentinel-2 NDVI/NDBI, ESA WorldCover and WorldPop, grouped by source with acquisition date, product ID, quality and method. Includes source-pixel statistics, Getis-Ord Gi\* or threshold hotspots with their parameters shown, a multi-product pixel inspector, a timeline and a before/after swipe. No synthetic values.
3. **Predictive Analysis:** hidden until a model is trained and validated. Then it shows linear regression, random forest and XGBoost with MAE/RMSE/R² (spatial block CV and temporal holdout), prediction, uncertainty and residual layers, and global and per-pixel SHAP.
4. **Synthetic Laboratory:** seeded simulations inside the real municipal boundary, always labelled *SYNTHETIC DEMONSTRATION — NOT SATELLITE OBSERVATIONS*.

Shared tools:
- a 2D/3D toggle, with Copernicus DEM terrain (exaggeration 1–4×), hillshade, sky, and pitch and bearing controls;
- a compass and north reset, fit-to-city, fullscreen, and identify, distance and area tools;
- PNG export with a title and attribution, cursor coordinates with DEM elevation, and light, dark or satellite (EOX) basemaps.

Buildings are extruded only from OSM `height` or `building:levels` tags; levels × 3 m is labelled as an assumption. A separate *illustrative* mode extrudes untagged buildings at a uniform 7 m and is labelled as not measured.

### Environmental layers

| Layer | Purpose | Representation and data requirement |
| --- | --- | --- |
| Surface temperature (`lst`) | Locate temperature variation and hotspots. | Continuous raster/image overlay when configured; blue → cyan → yellow → orange → red palette. Local GeoTIFF sampling can return temperature at a click. |
| Vegetation (`ndvi`) | Examine vegetation condition and low/healthy vegetation areas. | Configured NDVI raster or analytical polygons using green tones. OSM land-use tags alone are not NDVI measurements. |
| Built-up index (`ndbi`) | Examine built-up intensity and its change. | Configured raster or analytical polygons with purple tones; no observed expansion is inferred without suitable acquisitions. |
| Vulnerability (`risk`) | Compare an explainable, documented environmental index. | Configured analytical polygons or rasters. The synthetic lab uses the custom weighted index described below. |
| Population (`population`) | Explore geographic population concentration. | Configured density raster or choropleth with source-defined units. The synthetic population indicator has no validated density units. |
| Anomalies (`anomaly`) | Highlight statistically unusual locations. | Point/polygon overlays with source-supported scores. The synthetic lab computes Isolation Forest decision scores. |

Rendered raster tiles must already contain the intended palette and nodata transparency. The application does not recolor scientific raster values just by changing legend labels.

### Analysis and machine learning

The demonstration generator uses fixed seeds and creates **144 illustrative sample locations per city** for **2015, 2018, 2020, 2022 and 2025**: 720 records per city. Their legacy rectangular geometries remain available to analytical APIs for compatibility but are not the atlas visualization and are not neighborhood boundaries.

The vulnerability index combines four normalized components: heat, vegetation deficit (`1 − NDVI`), built-up intensity and population. User weights must be finite, nonnegative and have a positive total. The backend divides them by their sum and returns a score from 0 to 100. These choices form a demonstration methodology, not a validated public risk classification.

Pattern Discovery first standardizes input features so different units do not dominate distance calculations. It computes labels, two-dimensional PCA coordinates, group means and correlations. The frontend currently displays the PCA scatter and group profiles; additional returned results are available through the API.

Regression uses NDVI, NDBI, population and year to estimate synthetic surface temperature. It compares linear regression with a random forest of 100 trees and maximum depth 9. Four-fold grouped cross-validation keeps each spatial sample group together within training. Models are fitted on demand and cached in process memory. SHAP explains the fitted forest; contributions describe model behavior and do not establish causation. Results are synthetic holdout estimates, not validated future forecasts.

### Upload inspection and storage

Data Sources accepts CSV and WGS84 GeoJSON uploads, with a 5 MB limit. The backend parses the file, checks data quality and stores the report and preview under `datasets` through SQLAlchemy.

Uploading a file **does not replace the demonstration dataset, retrain models or automatically publish a map layer**. Environmental map datasets are connected separately through the catalog. The current upload flow is an inspection/registry service, not a complete satellite ingestion pipeline or raw-file archive.

## How the application works

```text
Browser: React interface, charts and MapLibre atlas
    |
    | /api requests forwarded by the Vite development server
    v
FastAPI backend
    |-- Analytics: deterministic records, indicators, clustering and regression
    |-- Explainability: SHAP for the fitted random forest
    |-- Upload inspection: quality reports saved through SQLAlchemy
    |-- Geographic catalog: dated raster/image and GeoJSON configuration
    |-- Viewport queries: validated geometry + cached STRtree indexes
    |-- Raster sampling: WGS84 click -> raster CRS -> pixel value
    |
    +-- SQLite locally / PostgreSQL + PostGIS with Docker Compose
    +-- Local OSM snapshots, configured GeoJSON and GeoTIFF files

MapLibre also requests external basemap, imagery and DEM resources directly.
```

The frontend owns navigation, lazy charts, geographic selection, camera state, per-layer controls and inspection panels. Map view settings are retained across workspace navigation. The backend owns analytical calculations, request validation, geometry queries and file inspection. Map acquisition years are independent of dashboard demonstration years.

Geographic requests are debounced, filtered to the viewport and limited in size. Cached spatial indexes invalidate when their source file changes. Stale requests are cancelled. The map module loads lazily, and opacity/selection updates change map paint/filter properties without rebuilding geometry. Very large regional datasets still need vector tiles and further performance validation.

### Database behavior

Local startup creates the SQLite `datasets` table automatically. Docker Compose initializes the broader PostGIS schema from `db/001_init.sql`, including cities, geographic areas, sources, raster metadata, measurements, urban features, models, experiments, predictions, jobs and settings.

Most research tables are schema foundations rather than connected persistence services. Demonstration observations, trained models and experiments are not currently persisted. Raster metadata is designed to reference external files rather than storing image binaries. The initialization SQL does not provide versioned database migrations.

## Connect geographic and environmental data

### OpenStreetMap context

The working route uses the Geofabrik Morocco extract; overpass-api.de has banned this machine's IP. From the repository root:

```sh
.venv/bin/python scripts/extract_osm_pbf.py --pbf backend/data/raw/osm/geofabrik/morocco-YYMMDD.osm.pbf meknes fes
```

This writes, per city, the municipal boundary, a validated `context.geojson` snapshot, an SQLite R-tree feature store (used for vector tiles, search and statistics) and an acquisition record. Invalid geometries are rejected, not repaired. `scripts/ingest_osm.py` (Overpass) is still available where Overpass access is allowed.

### Satellite, terrain, land-cover and population data

```sh
.venv/bin/python scripts/acquire_data.py all   # landsat | sentinel2 | dem | worldcover | worldpop
```

No credentials are needed. Rasters are read as study-area windows of Cloud-Optimized GeoTIFFs from the Microsoft Planetary Computer, and WorldPop is downloaded from data.worldpop.org. Each product is processed and recorded in `backend/data/manifest.json` with checksums. Exact formulas, dates and reproduction steps are in [docs/REAL_DATA_ATLAS.md](docs/REAL_DATA_ATLAS.md).

### Custom environmental catalogs

Prepare a catalog using [the example configuration](docs/map-catalog.example.json), replace all placeholders with actual data and metadata, and export its path before starting the backend:

```sh
export MAP_DATA_CATALOG=/absolute/path/catalog.json
.venv/bin/python -m uvicorn backend.app.main:app --reload --port 8000
```

Supported source types are raster XYZ tiles, georeferenced images and backend-local analytical GeoJSON. Acquisition metadata, source attribution and origin are required; dates must match the selected year. A local GeoTIFF `sample_path` enables CRS-aware nearest-pixel inspection when Rasterio is installed. Missing/nodata pixels remain unavailable.

See [Geographic workspace setup](docs/MAP_WORKSPACE.md) for full catalog fields, raster alignment, sampling, data limitations and Docker mounts.

For locally downloaded Landsat 8/9 Collection 2 L2SP products, use the implemented [Landsat processing guide](docs/LANDSAT_PIPELINE.md). It documents the exact command to produce LST, NDVI and NDBI GeoTIFFs and register local map tiles, including input metadata, QA masking, study-boundary requirements and validation gates. No real scene is bundled.

### Configuration variables

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | Backend SQLAlchemy connection; defaults to local SQLite. |
| `API_PROXY_TARGET` | Frontend development proxy destination; defaults to `http://127.0.0.1:8000`. |
| `VITE_MAP_STYLE_URL` | Frontend dark basemap style override. |
| `MAP_DATA_CATALOG` | Absolute path to the backend environmental dataset catalog. |
| `SATELLITE_TILES_URL` | Satellite XYZ tile URL template. |
| `SATELLITE_ATTRIBUTION` | Required satellite source/license attribution. |
| `TERRAIN_TILEJSON_URL` | Terrain DEM TileJSON URL. |
| `TERRAIN_ATTRIBUTION` | Terrain provider attribution. |
| `TERRAIN_ENCODING` | DEM encoding; defaults to `mapbox`. |
| `STUDY_AREA_REGISTRY` | Backend path to additional study-area metadata/context/boundaries. |
| `PHOTON_URL` | Backend geocoder URL; defaults to Photon public demo for light use. |
| `GEOCODER_USER_AGENT` | Identifies this application to its geocoding provider. |
| `POSTGRES_PASSWORD` | Database password required by Docker Compose. |

For local Python startup, export backend variables in the terminal; the app does not automatically load the root `.env` file. Vite variables can be exported before launch/build or placed in `frontend/.env.local`. Compose reads its root `.env` for declared substitutions, but optional catalog/provider variables also need to be passed to the relevant containers. Frontend variables are visible in the browser bundle, so use only provider credentials intended for client-side use.

## API reference

Interactive documentation is available at **http://localhost:8000/docs** while the backend is running.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/system/health` | Basic API health and demonstration-mode information. |
| GET | `/api/cities` | Registered study areas and coordinates, with explicit demo support. |
| GET | `/api/overview` | Demonstration city/year statistics and history. |
| GET | `/api/geo/areas` | Legacy synthetic analytical geometries. |
| GET | `/api/geo/layers` | Legacy layer/year metadata. |
| GET | `/api/geo/catalog` | Atlas datasets, acquisition periods and provider configuration. |
| GET | `/api/geo/context` | Viewport-filtered OSM geometry. |
| GET | `/api/geo/search` | Local OSM search, or `scope=places` for proxied Photon suggestions. |
| GET | `/api/geo/features` | Viewport-filtered configured analytical GeoJSON. |
| GET | `/api/geo/sample` | Pixel inspection from a configured local GeoTIFF. |
| GET | `/api/geo/demo/raster/{theme}.png` | Explicitly synthetic, convex-hull-bounded linear demonstration overlay. |
| GET | `/api/geo/demo/metadata` | Synthetic display domain, sample extrema, method and provenance notice. |
| GET | `/api/geo/demo/sample` | Read a displayed synthetic grid cell; never a satellite observation. |
| GET | `/api/geo/demo/anomalies` | Synthetic anomaly points and measurements. |
| GET | `/api/heat/analysis` | Demonstration hotspots, correlation and records. |
| GET | `/api/heat/history` | Demonstration temperature/indicator history. |
| GET | `/api/urban-expansion/analysis` | Synthetic built-up/vegetation index trends. |
| POST | `/api/environmental-risk/analysis` | Weighted demonstration vulnerability calculation. |
| POST | `/api/mining/clustering` | Clustering/anomaly experiment, PCA, profiles and correlations. |
| GET | `/api/models` | Regression evaluation results. |
| GET | `/api/models/{model_id}/metrics` | Metrics for one regression model. |
| POST | `/api/prediction/heat` | Random forest estimate for a synthetic holdout sample. |
| GET | `/api/explainability/{prediction_id}` | Local SHAP explanation, such as `meknes-0`. |
| GET | `/api/datasets` | Paginated stored inspection reports. |
| POST | `/api/datasets/upload` | CSV/GeoJSON quality inspection and report registration. |

## Project structure

```text
urbanPlase_ai/
├── frontend/
│   ├── src/main.jsx              # Application enclosure, selection and lazy navigation
│   ├── src/tokens.css            # Central design tokens
│   ├── src/components/           # Reusable UI and geographic search
│   ├── src/workspaces/           # Lazy analytics, data registry and settings
│   ├── src/style.css             # Application styling
│   ├── src/map/UrbanMap.jsx       # Atlas controls, inspection and time comparison
│   ├── src/map/MapCanvas.jsx      # MapLibre sources, layers and camera lifecycle
│   ├── src/map/catalog.js         # Dataset, acquisition and display helpers
│   ├── src/map/catalog.test.js    # Frontend data-integrity tests
│   └── vite.config.js            # Vite plugins and API proxy
├── backend/
│   ├── app/main.py               # FastAPI routes and upload metadata storage
│   ├── app/analytics.py          # Synthetic generator, indicators and ML
│   ├── app/geography.py          # Geography, catalog, sampling and overlays
│   ├── app/study_areas.py        # Geographic registry, separate from demo support
│   ├── app/geocoding.py          # Cached/rate-limited Photon suggestions
│   ├── app/catalog_metadata.py   # Source status, availability and validation
│   ├── app/raster.py             # Raster metadata and indicator helpers
│   ├── data/                     # Generated/imported OSM snapshots
│   ├── tests/                    # API, analytics and geographic tests
│   └── requirements.txt          # Python dependencies
├── scripts/ingest_osm.py          # Online/offline bounded OSM ingestion
├── db/001_init.sql               # Initial PostGIS schema
├── docs/                         # Architecture, methodology and data guides
├── docker-compose.yml            # Database, API and frontend services
└── .env.example                  # Configuration examples
```

## Tests and frontend build

From the project root, run frontend tests and create a production frontend bundle:

```sh
npm --prefix frontend test
npm --prefix frontend run build
```

Run backend tests from the backend directory:

```sh
cd backend
../.venv/bin/python -m pytest -q
```

The frontend build writes `frontend/dist`; serving that bundle in production also requires an API reverse proxy. The Compose frontend uses Vite's development server. GitHub Actions currently checks the frontend build and backend tests.

Last recorded validation (2026-11-01, installed Python 3.14 / Node.js 24 environment): the frontend production build passed, all 40 frontend tests passed, and all 102 backend tests passed, including Rasterio checks. In-process API health and catalog checks passed; OSM context returned the expected 503 snapshot_missing response because no local snapshots are connected. Large map/chart bundles still trigger a Vite size advisory. Existing processes were listening on ports 8000 and 5173 from this checkout, but this agent session could neither connect to those ports nor bind new servers (Operation not permitted / EPERM). Their live health and browser behavior remain unverified; run the commands above in your normal macOS Terminal. Real provider interaction and Docker execution were not verified.

## Current data status and limitations

Genuine data was downloaded and validated for **Meknès and Fès**. The large files are git-ignored and must be rebuilt with the commands above; the manifests, catalogs and model reports are tracked.

| Data | Status |
| --- | --- |
| OSM features and municipal boundaries | Acquired from Geofabrik (2026-12-09). Meknès: 24,764 features; Fès: 31,557 features. |
| Landsat 8/9 C2 L2 LST/NDVI/NDBI | 4 dated scenes per city (2015, 2020, 2024, 2025), 100 % clear inside each municipality |
| Sentinel-2 L2A NDVI/NDBI | 2018 and 2025 per city |
| Copernicus DEM GLO-30 | Regional mosaic; terrain tiles, elevation and slope |
| ESA WorldCover 2021, WorldPop 2020 (BSGM) | Clipped per city. WorldPop R2025A was rejected as implausible (audit file kept). |
| LST-anomaly models | Trained and validated per city. Holdout RMSE: 2.12 °C (Meknès), 1.68 °C (Fès). |

Limitations:
- OSM building heights are very sparse.
- The DEM is a surface model, and terrain exists only inside its mosaic.
- The EOX satellite basemap is non-commercial (CC BY-NC-SA).
- LST is land surface temperature from a single overpass, not air temperature.
- Model results are associations, not forecasts.
- The dashboard analytics pages still use synthetic records.
- PostGIS, authentication and production hosting are not implemented.

Browser verification used headless Chrome (SwiftShader WebGL) for both cities and all modes; see the report.

Synthetic results must not be presented as satellite observations, official neighborhood measurements, real-world model accuracy or forecasts.

## Further documentation

- [Real-data atlas: datasets, pipeline, 3D map, models and verification](docs/REAL_DATA_ATLAS.md)
- [Premium UI, city registration, provider usage and A–E verification](docs/PREMIUM_UPGRADE.md)
- [Local Landsat processing commands and scientific policy](docs/LANDSAT_PIPELINE.md)
- [Map setup, catalog format and geographic constraints](docs/MAP_WORKSPACE.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Database schema and persistence](docs/DATABASE.md)
- [Analytical methodology](docs/METHODOLOGY.md)
- [Data sources and provenance](docs/DATA_SOURCES.md)
- [Machine learning and explainability](docs/MACHINE_LEARNING.md)
- [Implementation phases and verification](docs/IMPLEMENTATION.md)

## Geographic API troubleshooting and genuine data acquisition

Check the running backend and Vite proxy from your terminal:

```sh
.venv/bin/python scripts/check_api.py --api-url http://127.0.0.1:8000 --frontend-url http://127.0.0.1:5173
```

Health now identifies UrbanPulse AI, its loaded geographic source fingerprint and registered routes. A missing context dataset is an explicit 503; an actual route 404 needs runtime/proxy diagnosis. `--in-process` tests the checkout only, not the running server. See [the acquisition report](docs/DATA_ACQUISITION_REPORT.md), [Landsat processing](docs/LANDSAT_PIPELINE.md) and [population processing](docs/POPULATION_PIPELINE.md) for exact commands. No genuine raster or OSM snapshot was acquired in the latest restricted-network run; scientific layers remain unavailable.

For the latest focused routing investigation, see [GEO_API_DIAGNOSIS.md](docs/GEO_API_DIAGNOSIS.md). The diagnostic now checks live OpenAPI declarations and both cities with and without viewport parameters, compares direct versus proxy results, and preserves non-JSON HTTP statuses. Use `--require-context` to fail when genuine OSM data is missing; the default verifies the route while reporting that data as unavailable. HTTP mode works without importing the backend or its scientific dependencies.

The [2026-11-01 runtime investigation and repair report](docs/GEO_API_REPAIR.md) records the existing backend's logged 404s, the managed startup workflow, verification evidence, and the live/browser checks still blocked by session permissions.

The later [OSM context report](docs/OSM_CONTEXT_REPAIR.md) covers the restored backend's missing-snapshot 503s, ingestion validation, city-wide request cooldown and viewport caching. Real OSM acquisition remains blocked by this session's DNS restrictions; no snapshot was generated. Run the two city import commands in [Geographic workspace setup](docs/MAP_WORKSPACE.md), then choose **Retry context**.

The [scientific GIS map upgrade](docs/GIS_HEATMAP_UPGRADE.md) adds the bounded laboratory renderer, revised thermal palette, source-aware legend/inspector, separate prediction mode and responsive map controls. Genuine OSM acquisition and live/browser acceptance remain explicitly incomplete.

The latest [four-mode GIS redesign and acceptance report](docs/FOUR_MODE_GIS_REDESIGN.md) documents the interactive tiled simulation, source-pixel statistics/hotspots, separate mode controls, measurement tools, exact changed files and retained endpoint/test evidence. Genuine OSM downloads, live HTTP and browser acceptance remain blocked in the restricted session; no completion claim is made.
