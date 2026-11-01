# Premium workspace upgrade

## Initial source audit

The initial `main.jsx` combined all ten pages, charts, requests and selection state. It mounted the atlas on all pages and globally fetched synthetic Meknes/Fes records. Search only queried names inside local OSM snapshots. The atlas supported configured rasters, selected analytical GeoJSON and synthetic anomalies, but rebuilt geometry for many state updates. Catalog provenance existed without a consistent processing/availability/status model. SHAP defaulted to sample 0 and did not use atlas selection.

The main breaking-change risks are cross-city data leakage, misidentifying synthetic model samples as actual features, stale network responses, replacing scientific palettes with interface colors and claiming an unconfigured source is available. No financial-dashboard reference image was available in the conversation.

## Stage A

Central design tokens, a powder-blue outer surface, compact charcoal navigation and warm-white workspace replace the previous dark dashboard. Navigation has accessible labels, keyboard focus traversal and tooltips, with scrollable bottom navigation on small screens. Workspaces use purpose-specific cards/charts/tables and explicit synthetic/unavailable states. The atlas is mounted only on its workspace. Analytical/chart modules and data/settings workspaces are lazy loaded; chart dependencies are not imported by the application entry point.

Synthetic analysis requests are confined to supported Meknes/Fes laboratory pages. Prediction/explanation uses an explicit synthetic holdout sample and fetches the prediction identity before its SHAP explanation. The upload registry remains separate from map publication. Source code remains JavaScript/JSX, with existing Python engines and database architecture unchanged.

Files: `frontend/src/main.jsx`, `style.css`, `tokens.css`, `components/`, `lib/api.js`, `workspaces/`. Stage A test/build results are recorded in `IMPLEMENTATION.md`. Browser and responsive visual verification must be reported separately from compilation.

## Stage B

The atlas now has a compact toolbar, optional layer panel, per-layer visibility/opacity and information/legend controls, and a contextual location inspector. Responsive layer/inspection panels become bottom sheets. The map preserves its existing basemaps, scale, context, mapped-height extrusion, terrain configuration, period playback, fullscreen and synchronized comparison.

`MapCanvas.jsx` creates context sources once per style, calls `setData` for viewport changes, and uses paint/layout updates for visibility, opacity and selection. Raster/analytical sources are reconciled by stable descriptors rather than recreating all geography. Thematic polygons and points have distinct render layers. Comparison checks units, grid, processing and display-scale compatibility. Inspection samples multiple products only when they share acquisition/product, boundary hash, CRS, resolution and processing version; unrelated products remain unavailable.

No browser appearance or GPU performance measurement is implied by these source changes. Existing frontend tests and production build passed after the map changes; additional compatibility/inspection tests cover the scientific constraints.

## Stage C

General city/place suggestions use the existing `/api/geo/search` endpoint with `scope=places`; the default local OSM search response remains unchanged. A backend-only configurable Photon provider uses 700 ms frontend debounce, cancellation, an application-identifying user agent, an eight-second timeout, bounded responses, one upstream request per second per process, and a 256-query/24-hour cache. Provider failure leaves explicitly registered places available. Photon attribution is visible in search results. Its public demo has reasonable-use throttling and no SLA; use a private/provider instance and shared quotas before multi-worker production deployment. No Nominatim autocomplete is used.

The trusted `STUDY_AREA_REGISTRY` file extends geographic areas independently of demonstration engines. Initial Meknes/Fes identities cannot be moved onto another city. Registered source geometry can be supplied with attributed WGS84 boundary files; search extent rectangles are only camera hints and are never rendered as boundaries. Normal Photon suggestions contain point geometry, so a city boundary is unavailable unless the provider actually supplies polygons or an attributed boundary is registered.

Catalogs are selected by the resolved study-area ID, with no fallback for an unregistered city. Selecting another place resets inspector/map context immediately and keys catalog state by selection. Unsupported cities remain geographically explorable but analytical pages show unavailable states rather than Meknes values. Existing OSM queries remain spatially indexed and bounded for registered local snapshots.

## Stage D: geographic registry, catalog and integrity

The existing `/api/cities` endpoint now lists registered study areas while preserving ID/name/center fields; no duplicate city-list endpoint is required. The existing catalog accepts any registered area. An unregistered selection returns eight explicitly unavailable layer slots, no study data and no synthetic years. Added slots are urban clusters and predictions; they render only actual configured analytical GeoJSON/raster sources, not invented analysis. Synthetic cluster/prediction maps are not generated.

### Register another study area

Use [study-areas.example.json](study-areas.example.json) as a template. Replace its placeholders with real place metadata, genuine normalized context and attributed boundary files. Coordinates are longitude, latitude in WGS84. Paths can be absolute or relative to the registry file. Initial Meknes/Fes names, countries and centers are reserved; their context/boundary paths can be configured. Other areas receive no implied support from demonstration models.

```sh
export STUDY_AREA_REGISTRY=/absolute/path/study-areas.json
export MAP_DATA_CATALOG=/absolute/path/environmental-catalog.json
.venv/bin/python -m uvicorn backend.app.main:app --reload --port 8000
```

A boundary must be an actual WGS84 Polygon/MultiPolygon FeatureCollection with metadata `name`, `source`, `license`, and `boundary_type` (`administrative` or `analytical-study-area`). Analytical boundaries require a delineation `method`. Invalid, oversized (>3 MB) or geographically inconsistent boundary files are not drawn; boundary geometry must contain the registered center. Provider extents are never substituted as boundary geometry. Default Photon results normally contain points, so no unprovided city outline is claimed.

Context snapshots use the existing GeoJSON schema (`properties.id`, `kind` of `building`/`road`/`landcover`/`boundary`, source tags and optional actual `height_m`; collection metadata carries provenance). Server STRtree queries limit viewport responses. The existing download script still targets the initial Meknes/Fes areas; other cities need an appropriate sourced snapshot/normalized extract or external basemap context. A general online OSM downloader is not implied by registration.

Add sources under `layers → <registered-id> → <theme> → periods → <year>` in the existing catalog. Local tile URLs must include `?city=<registered-id>`. The local Landsat CLI remains specifically scoped to its documented Meknes workflow. Study registration does not automatically discover satellite scenes or train real-data models.

### Scientific statuses and source availability

Catalog datasets should declare `data_status`: `observed`, `derived`, `predicted`, or `synthetic`. Generated Landsat `data_kind: processed-satellite-observation` is classified as **derived**, since the outputs are processed products. A source with no declared classification remains unavailable in the observation workspace; legacy raw sampling/feature APIs retain their validation contract, but registration alone does not publish a scientific layer.

- Observed: sourced observations with acquisition provenance.
- Derived: documented calculations from sourced observations.
- Predicted: model outputs, with documented method and model identity.
- Synthetic: demonstrations, isolated from observations.
- Unavailable: unknown/invalid metadata or missing required source/dependency. Processing failures are reported explicitly.

Source metadata needs origin, attribution, a valid ISO acquisition date matching the annual period, units, a finite display range/palette or valid categorical legend, and the appropriate source representation. Derived/predicted products require a documented method; predictions require model identity. Local files/dependencies are checked. External tile services are labelled configured, with runtime availability unverified. Missing paths, invalid dates/units/ranges, failures and undeclared classifications appear as catalog diagnostics rather than active observations.

Public catalog metadata omits backend filesystem paths and exposes sampling availability instead. Sampling validates configured band, finite scaling, source CRS and unit agreement when raster units are recorded. JSON null remains unavailable while zero remains numerical zero. Uploaded files remain inspection reports; publication requires separate validated catalog configuration. Uploads are workspace-wide and are not implicitly assigned to a searched city.

### LST and compatible comparison

Newly generated Landsat products use valid clipped LST min/max for the display scale, with a documented ±0.5 °C interval for a constant field. NDVI/NDBI retain theoretical [−1,1] scales. No universal interface temperature range replaces source metadata. Old configured products can retain documented display parameters.

Comparisons require matching product type, declared units, CRS/grid, processing/method and palette/category semantics. Local numeric rasters with different display bounds can share the union display range via validated tile `display_min`/`display_max` parameters. These affect PNG coloring only; scientific GeoTIFFs, sampling values and stored catalog ranges do not change. External precolored sources with differing ranges cannot be silently recolored and remain incompatible. Comparison displays only the selected layer, with source/date on each side and synchronized cameras. Other layer settings are retained for normal viewing.

Inspection can link a synthetic anomaly sample to the ML context only for the actual 2025 synthetic holdout, with the same supported city and valid sample ID. OSM features, real pixels and other periods are never treated as ML fixture IDs. SHAP fetches the prediction identity before its explanation; unsupported cities do not receive model scores.

### Provider deployment

`PHOTON_URL` and `GEOCODER_USER_AGENT` are backend configuration. No provider secret is exposed by the search API. Public Photon use is conservative (one upstream request/second/process, bounded cache and debounce) and best suited to local/light use. Multi-worker deployments need shared rate limiting or a dedicated provider. Photon offers reasonable-use access with no SLA and may throttle/ban extensive use: [official provider policy](https://github.com/komoot/photon#demo-server). Search terms are sent to that provider. Registered study-area selection works without a successful geocoder response. No fabricated remote suggestions are used during outages.

## Stage E: verification and acceptance limits

Source includes breakpoints for laptop/desktop, tablet, and mobile, reduced-motion handling, keyboard navigation and search, bounded responsive tables, and collapsible map panels. These are implemented styles/behavior, **not browser visual verification**.

Frontend production build and 13 integrity/compatibility tests passed. Backend tests passed with 51 passes and 8 Rasterio-dependent skips. Existing ML, SHAP, upload and legacy API workflows remain covered. Tests cover geocoder cache/rate limits/failures, registry identity restrictions, unknown-city isolation, catalog classification, invalid/nonfinite metadata, local comparison color scales and proxy-compatible API docs.

The live Photon probe failed with an explicit provider/network error. Starting frontend/backend servers in this session is blocked by local-port permissions (`EPERM`); browser execution tools are unavailable. Consequently no laptop/tablet/mobile screenshots, real WebGL interaction, live city-search success, provider visual validation or GPU benchmark is claimed. Rasterio is still missing locally; its integration tests remain unverified here. No actual geographic/environmental acquisition has been supplied or fabricated.

The entry JavaScript is approximately 247 kB (77 kB gzip), compared with the earlier approximately 776 kB entry. Analytics (~417 kB) and MapLibre (~1.095 MB) are separate lazy modules; the map remains a large necessary GIS dependency and Vite reports its size advisory. Browser/device validation and real-data acceptance are still required before calling the full product verified.
