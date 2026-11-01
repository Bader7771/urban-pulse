# Geographic workspace

The atlas uses React/JavaScript, Vite and MapLibre GL JS. No TypeScript compiler is required. MapLibre directly renders raster images/tiles, geographic polygon choropleths, anomaly points/polygons and building extrusions; deck.gl is unnecessary for these representations and has been removed.

## Data state

No OSM snapshot, environmental scene, population product or DEM is bundled. Downloading OSM was attempted in this session, but both Overpass hosts failed DNS resolution. CARTO dark/light basemaps remain external network dependencies, with provider attribution. The application explicitly reports missing detailed context. It does not invent municipal or neighborhood polygons. The synthetic lab is an opt-in workspace and its interpolation is not a measured environmental surface.

The [scientific atlas upgrade report](GIS_HEATMAP_UPGRADE.md) describes the new bounded piecewise-linear synthetic renderer, thermal palette, source/date legends, pixel inspector, mode separation and current QA limits. The lab's metadata endpoint is `/api/geo/demo/metadata`; `/api/geo/demo/sample` reads its displayed synthetic grid. Real local rasters keep source pixels and transparent NoData through nearest-neighbor reprojection. Observations and predictions are separate map modes; a prediction source acquisition date is not displayed as a forecast period.

## Connect actual geography

From the repository root, with backend dependencies installed and network access:

```sh
.venv/bin/python scripts/ingest_osm.py meknes
.venv/bin/python scripts/ingest_osm.py fes
```

For a raw Overpass JSON export acquired elsewhere:

```sh
.venv/bin/python scripts/ingest_osm.py meknes --input /absolute/path/meknes-overpass.json
```

The script records query, original-response SHA256, retrieval timestamp, OSM base timestamp, source, attribution, license, city and extent in `backend/data/processed/<city>/context.geojson`, with the original response under `backend/data/raw/osm/<city>`. Its extent is a bounded extract, not an official city boundary. Relations are assembled from outer/inner members; invalid or incomplete geometry is excluded. Missing heights remain null. Only positive numeric OSM `height` tags are extruded; levels are displayed without converting them into assumed heights. The backend validates geometry and WGS84 bounds again before indexing. No manual reprojection or geometry repair is silently applied.

The importer covers buildings, highways, land use, selected natural areas, parks/gardens, waterways, supported complete relations, and amenity/tourism/historic POI nodes. New snapshots declare `snapshot_version: 1`, actual geometry `bbox`, requested `search_extent`, total and per-kind feature counts. Import and API loading share validation for city, WGS84 coordinates, supported kind/geometry pairs, unique IDs, geographic overlap and declared counts. Empty, corrupted, mismatched or incomplete snapshots cannot be published as available. Existing legacy snapshots must declare city, source and `crs: EPSG:4326` and pass geometry validation too.

Default acquisition tries Overpass Germany and then the current Private.coffee interpreter, once each. You can select another legitimate interpreter explicitly:

```sh
.venv/bin/python scripts/ingest_osm.py meknes --endpoint https://overpass.private.coffee/api/interpreter
```

Successful existing snapshots are validated and reused. Use `--refresh` to acquire again and archive a prior snapshot. The backend notices successful atomic replacements through its file-version cache; a Python restart is not needed for an import. After importing, choose **Retry context** on the map or refresh the page.

Context requests are debounced and cancelled when obsolete. A bounded in-memory cache retains successful viewports for 30 seconds across map/city remounts. An explicit `snapshot_missing` response pauses further requests for that city for 60 seconds, including new viewports, while its availability error stays visible. There is no polling timer; a later map event or **Retry context** can recheck availability. This does not change the API's 503 into an empty success. Provider errors display MapLibre's actual error message/source so failed resource URLs can be investigated.

`GET /api/geo/context?city=meknes&bbox=west,south,east,north&zoom=14&limit=3500` uses a cached STRtree, caps feature counts, suppresses footprints at low zoom and reports truncation. Search is limited to named features in that extract. Coordinate search uses longitude, latitude. Huge regional extracts should be served as vector tiles rather than increasing this limit.

## Connect environmental datasets

Set `MAP_DATA_CATALOG` to an absolute local JSON file and restart the API. See `docs/map-catalog.example.json`: it is a configuration template with placeholders, not a connected dataset. Catalog structure is `layers → city → theme → periods → year → dataset`.

Supported themes: `lst`, `ndvi`, `ndbi`, `risk`, `population`, `clusters`, `anomaly`, `predictions`. Acquisitions require `origin`, `attribution` and `acquired_at`; annual population estimates instead use `temporal_type: annual-estimate`, `reference_year` and an explicit predicted/derived status. Supply the product's units, range, processing method and palette. Values must be scientifically prepared upstream. Upload inspection continues to record quality metadata; uploading a file does not automatically make it an analytical source.

Representations:

- `type: raster`: `tiles` URL array, optional `tile_size`, with precolored EPSG:3857 XYZ tiles. The tile server must supply the appropriate palette/nodata transparency; changing a legend alone does not recolor raster bytes.
- `type: image`: `url` and four WGS84 corner `coordinates` in top-left, top-right, bottom-right, bottom-left order. Images must be prepared for correct Web Mercator image-source alignment; arbitrary projected image bounds are not sufficient.
- `type: geojson`: backend-local absolute `path`, numeric `value_field`, `range`, optional `colors` array. RFC 7946 geometries must be valid WGS84 and contain only actual source-supported attributes. `/api/geo/features` spatially filters the data and caps responses. Polygon layers use choropleths; anomalies support points and polygons. Missing numeric properties use a neutral fill. These are source geometries, not generated neighborhoods.

A `sample_path` to a local scientific GeoTIFF enables `GET /api/geo/sample?city=meknes&theme=lst&year=2023&lon=-5.55&lat=33.9`. Rasterio reprojects the click from EPSG:4326 into the source CRS, checks bounds and nodata and samples the specified `band` (default 1). Optional `scale` and `offset` convert stored values into product units. This uses a nearest pixel, not interpolation. Without Rasterio the service returns HTTP 503; without a sampling path the metric is unavailable. A basemap footprint alone never receives inferred environmental values.

Time controls expose explicitly catalogued years. Comparison uses separate dated sources and synchronized cameras. Annual keys currently support one acquisition/composite per year; multiple scenes within a year require an acquisition-ID extension. Map years are independent from legacy dashboard simulation years. Inspection currently reports the selected analytical layer, not a multi-product spatial join. Raster inspection samples the clicked location and does not imply polygon-wide statistics.

## Providers

- `VITE_MAP_STYLE_URL`: optional dark style override at frontend build time.
- `SATELLITE_TILES_URL` and `SATELLITE_ATTRIBUTION`: both required for satellite selection.
- `TERRAIN_TILEJSON_URL`, `TERRAIN_ATTRIBUTION`, `TERRAIN_ENCODING`: optional MapLibre-compatible DEM configuration; encoding defaults to `mapbox`.

No satellite or terrain provider has been verified here. No invented building height is used to simulate 3D coverage. Camera controls work independently of whether mapped building heights exist.

## Performance and validation

The map module is lazy-loaded. Viewport requests are debounced and cancelled; analytical GeoJSON responses are spatially filtered on the server. Cached STRtrees invalidate on source modification. Opacity/selection updates use paint/filter operations rather than rebuilding geometry. ResizeObserver resizes the canvas. Before/after mode deliberately uses two synchronized map canvases; assess GPU/memory on target devices. Default context limits are intended for city extracts. There is no connected vector-tile building service or performance benchmark for regional data.

Run `npm --prefix frontend run build`, `npm --prefix frontend test`, and, from `backend`, `../.venv/bin/python -m pytest -q`. Browser screenshots and real provider interaction have not been verified in this environment. Missing screenshots, OSM/scene acquisition and provider validation prevent a complete visual acceptance claim.

## Phase 1: generated local Landsat products

A local Landsat 8/9 L2SP processor now generates the LST, NDVI and NDBI datasets described above, without external processing credentials. See [LANDSAT_PIPELINE.md](LANDSAT_PIPELINE.md) for the exact `scripts/process_landsat.py` command, required source files and attributed study boundary. No real scene or boundary is bundled.

The processor registers `type: raster` catalog entries with URLs under `/api/geo/tiles/{theme}/{year}/{z}/{x}/{y}.png?city=meknes` and scientific GeoTIFF `sample_path` values. The API renders 256-pixel XYZ tiles through Rasterio WarpedVRT, applies the catalog palette/range, preserves transparent nodata, and caches a bounded number of tiles keyed by source mtime/size. Unlike an external precolored tile service, these local PNGs are generated from the processed GeoTIFF. Pixel inspection still reads scientific values rather than reverse-engineering color.

Observation visibility checkboxes independently enable configured LST/NDVI/NDBI rasters. The existing theme selection chooses which product supplies the legend and click inspection. Multiple visible rasters use per-layer analytical opacity and may blend; disable upper rasters to examine lower layers individually. Before/after canvases resolve their own year separately. OSM context and synthetic lab behavior remain available.

The inspector includes available product/satellite identifiers, original acquisition timestamp, output CRS/resolution, processing version and valid/missing study-pixel statistics. Returned unavailable pixels remain null/Unavailable; zero remains numerical zero. LST uses each newly processed acquisition's valid clipped min/max (±0.5 K for constant fields, converted to °C for display); older products retain their documented display parameters. NDVI/NDBI use [−1,1].

Generated products are labelled `processed-satellite-observation`. Products marked `synthetic-test-fixture` are rejected by observation APIs and frontend dataset helpers, and the processing CLI prohibits registering them. Raw test rasters stay in temporary pytest directories.

The annual catalog still supports one scene per year/theme. The CLI fails on conflicts unless `--replace-year` is supplied. No database schema or dashboard analytics is replaced. An actual downloaded acquisition and documented boundary remain prerequisites for real connected observations, and browser visual acceptance remains unverified here.

## Premium workspace and geographic search

The atlas now uses the application's warm-white design system with collapsible layer and inspector panels, per-layer opacity, categorized source status and compatibility-checked comparison. See [PREMIUM_UPGRADE.md](PREMIUM_UPGRADE.md) for the A–E implementation record, Photon usage limits, study-area registration, source availability validation, shared comparison scales, responsive behavior and current QA limits. The header searches geographic places independently of data availability; unknown cities never receive Meknes/Fes data. The existing `/api/cities` endpoint supplies registered study areas and `/api/geo/search?scope=places` supplies proxied Photon suggestions.

The observation catalog now requires declared scientific status (or generated Landsat provenance), units, acquisition metadata and display parameters. Unclassified legacy configurations remain registered but unavailable in the observation workspace until completed. Public catalog responses replace local sampling paths with a `sampleable` flag. Cluster/prediction slots support actual configured data only, with required method/model metadata.

## Geographic API diagnosis and local products

Both `/api/geo/catalog?city=meknes` and `/api/geo/context?city=meknes&bbox=-5.589,33.86,-5.519,33.93&zoom=13.2&limit=2500` are registered in the checked-out FastAPI app; Fes is also supported. Vite preserves `/api` and proxies to `API_PROXY_TARGET` or port 8000. Use `scripts/check_api.py` to verify the running application identity and proxy separately from ASGI tests. Missing OSM snapshots now return HTTP 503 with a FeatureCollection-shaped unavailable response and a meaningful detail; catalogs remain HTTP 200 inventories with explicit layer availability. Unknown/unregistered cities receive unavailable catalogs, never Meknes products, while local context requests for unknown study areas return 404.

Processed context uses a viewport STRtree and bounded limits; waterway lines are rendered with the land-use/water toggle. Missing environmental rasters do not disable the independent external basemap or synthetic lab. Locally generated Landsat v2 temperature rasters store K and frontend legends/inspection convert to °C only for display. Population estimates retain people/pixel and their annual reference period, source/model/release status; no acquisition date or density is invented. Dataset-specific palettes/ranges and actual GeoTIFF sampling remain the rendering contract. No real layer or browser/WebGL behavior was verified in this restricted session. See [DATA_ACQUISITION_REPORT.md](DATA_ACQUISITION_REPORT.md).
