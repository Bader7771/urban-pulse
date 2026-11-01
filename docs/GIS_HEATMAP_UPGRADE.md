# Scientific atlas upgrade — 2026-11-01

Superseded renderer/mode description: see [Four-mode GIS redesign](FOUR_MODE_GIS_REDESIGN.md) for the newer tiled simulation, source-grid analysis and current acceptance evidence.

## Acceptance status

**The complete mission is not yet achieved.** Renderer, interaction and scientific-contract changes are implemented and tested. Genuine OSM acquisition, live HTTP verification from this session and browser/WebGL verification remain blocked. No real satellite raster or hotspot product is connected, and none was fabricated.

| Requirement | Evidence / result |
| --- | --- |
| Genuine OSM for Meknes and Fes | Not acquired. Both import attempts failed DNS resolution; both processed snapshot files remain absent. |
| Correct local OSM loading/querying | Existing ingestion-to-ASGI tests pass for both cities using temporary, clearly labelled fixtures. This does not establish acquisition of genuine city data. |
| Missing-snapshot 503 resolved | Not resolved: the files are genuinely missing. The API continues returning honest 503 `snapshot_missing` responses. |
| External basemap independence | Preserved in code; missing local context is a compact status, not a replacement basemap. Actual provider loading is unverified. |
| Thermal renderer upgrade | Implemented; synthetic PNG inspected and numeric/alpha contracts tested. |
| Scientific mode separation | Observed/derived datasets are excluded from predictive mode; predictions are excluded from observation mode. Synthetic mode remains explicit. |
| Legends/inspection | Contract tests pass for units, dates, source, synthetic labeling, missing attributes and failed-resource details. |
| Request lifecycle/performance | Existing city cooldown, bounded viewport cache, cancellation and stale-response checks remain. Real raster source bounds reduce out-of-footprint tile requests. |
| Browser acceptance | Not performed: no browser-control execution tool is available. No live visual success is claimed. |

## Renderer and scientific behavior

The previous synthetic image averaged all 144 samples by inverse distance and applied a rectangular edge fade. That attenuated local variation and colored cells outside the sample support. It has been replaced with piecewise-linear interpolation over the deterministic synthetic samples in Web Mercator, with **no extrapolation outside their convex hull**. Display pixels are evaluated at pixel centers, with image-source coordinates representing the outer edges. Transparent pixels remain transparent; no synthetic edge-feather extends the field.

The lab's display domain comes from that city's/year's synthetic sample minimum and maximum. `/api/geo/demo/metadata` declares units, palette, range, sample extrema, method, year, display-grid dimensions and the exact synthetic notice. It has no acquisition date or satellite resolution. `/api/geo/demo/sample` reads the same displayed grid cell, so inspection does not invent a separate value. Comparison can use a shared display domain across two synthetic years without modifying their values or masks.

The refined LST palette runs through deep blue, cyan, green, yellow, orange and red. It is a display palette, not a transformation of physical measurements. New Landsat products use it, while explicitly configured dataset palettes remain respected. The processing manifest now publishes its computed valid-data extrema as `data_range`.

Real local GeoTIFFs still use the existing Rasterio WarpedVRT renderer: source CRS to EPSG:3857, nearest-neighbor resampling, source pixel values with declared scale/offset, and transparent NoData. Their actual geographic footprint is now published from raster metadata and attached to MapLibre raster sources. Kelvin LST is converted to Celsius for labels only. No real-data smoothing, gap filling, invented hotspot circles or coverage extension was introduced.

No genuine hotspot layer is present. The UI leaves unavailable products unavailable. Registered analytical geometry can retain its actual source, documented algorithm and parameters in the inspector; no real hotspot boundaries, temperatures or area statistics were manufactured for this upgrade.

## Map experience

- Separate Geographic Explorer, Real Observations, Predictive Analysis and Synthetic Laboratory selections. Predictions require a model identity and retain their declared prediction period; an absent period is explicitly undeclared.
- Toolbar with layer panel, source/date selector, basemap, 2D/3D, user-triggered geolocation, reset, context/metadata export and fullscreen. Export does not pretend to download a scientific GeoTIFF.
- Environmental layer visibility and opacity with unavailable states, source/method details and compact legends. Local OSM groups have their own opacity controls and feature-availability counts.
- Five-tick floating thermal legend with display units, source, actual date/status, actual extrema when provided, and the display-scale method. Synthetic legends and the map banner explicitly state `SYNTHETIC DEMONSTRATION — NOT SATELLITE OBSERVATIONS`.
- Inspector with source pixel reading, units, acquisition, satellite, delivered grid spacing, coordinates and provenance. NDVI descriptions are explicitly heuristic, not land-cover classification. Buildings show original available OSM tags; missing heights/levels stay unavailable.
- Compact notification with retry/dismiss and expandable original URL/status text. Additional provider errors are retained in details rather than overwritten by the missing-OSM message. Existing request errors are not converted into successful empty responses.
- Acquisition/prediction labels replace generic real-data years. Synthetic years remain labelled lab periods. Comparison keeps synchronized cameras and a swipe control, with compatible products and shared display scales.
- Responsive toolbar, collapsible layer panel, mobile inspector sheet and separated notification/legend regions. CSS layout is built but is not visually verified in a browser.

The catalog still supports **one product per year/theme**. This upgrade does not invent multiple acquisitions within a year or silently migrate the catalog schema.

## OSM acquisition and remaining 404

Meknes and Fes imports were attempted using Overpass Germany and Private.coffee. Both failed locally with `URLError [Errno 8] nodename nor servname provided, or not known`. A Geofabrik Morocco extract availability request also failed with `curl (6) Could not resolve host`. The files below do not exist:

```text
backend/data/processed/meknes/context.geojson
backend/data/processed/fes/context.geojson
```

Imported real features: **0 for each city**. Acquired coverage: **none**. Intended query windows remain Meknes `[-5.589, 33.86, -5.519, 33.93]` and Fes `[-5.038, 34.0, -4.968, 34.07]`. They are not municipal boundaries. Failure records are in the two `backend/data/catalogs/osm-*-acquisition.json` files. The existing validated offline/online ingestion pipeline is documented in [MAP_WORKSPACE.md](MAP_WORKSPACE.md).

The separately reported browser 404 could not be reproduced or identified. Current `.runtime` service logs contain no recorded HTTP 404/500 access entries. Vite/provider/browser failures are not guaranteed to appear in those logs. The exact failed URL and response are still required; no favicon, glyph or tile resource is guessed to be the cause.

## Files changed for this upgrade

- `backend/app/palettes.py` — new shared thermal display palette.
- `backend/app/geography.py` — bounded synthetic grid, metadata/sample endpoints and shared comparison display scale.
- `backend/app/landsat.py` — refined palette and valid-data extrema in new catalog entries.
- `backend/app/catalog_metadata.py` — raster geographic bounds, extrema and prediction metadata in public responses.
- `backend/tests/test_scientific_map.py` — new scientific renderer/inspection/footprint regression tests.
- `frontend/src/map/catalog.js` — data-mode filtering, raster bounds, honest prediction period labels, NDVI interpretation and compatible period comparison.
- `frontend/src/map/MapPanels.jsx` — new legend, layer panel, inspector and compact notification components.
- `frontend/src/map/MapPanels.test.jsx` — new scientific presentation contract tests.
- `frontend/src/map/UrbanMap.jsx` — toolbar, mode/source/timeline state, lab metadata loading, pixel inspection and panel integration.
- `frontend/src/map/MapCanvas.jsx` — mode-filtered sources, shared lab comparison scale, raster footprint bounds and context opacity.
- `frontend/src/map/map.css` — responsive GIS controls, legend, inspector and compact notifications.
- `frontend/src/map/catalog.test.js` — fixtures now declare scientific status for observation-mode integrity checks.
- `README.md`, `docs/MAP_WORKSPACE.md`, this report and evidence JSON — behavior and verification records.
- OSM acquisition audit JSON — refreshed failure evidence; no geometry generated.

No dependency was installed or upgraded. Database, Docker and the other analytics engines were unchanged.

## Verification results

- Backend: **102 tests passed**, no failures/skips. Existing dependency deprecation/core-count warnings remain.
- Frontend: **40 tests passed**, no failures.
- Production frontend build: **passed**; existing large MapLibre bundle advisory remains.
- Renderer QA: synthetic PNG generated and inspected at `.runtime/synthetic-lst-preview.png`. This is raster-output inspection only, not a browser screenshot.
- Checked-out ASGI endpoints for both cities: health/catalog **200**, context **503 `snapshot_missing`**, lab metadata **200**, synthetic raster/sample tests pass. Real data does not become available just because the lab works.
- `check_api.py --in-process --require-context`: **exit 1**, correctly fails because genuine OSM context is missing.
- Direct backend and frontend-proxy diagnostics: **exit 1**, connection errors before receiving any HTTP status. [Live attempts](recovery/scientific-map-live-2026-11-01.json), [in-process checks](recovery/scientific-map-inprocess-2026-11-01.json), [renderer metadata/results](recovery/scientific-map-renderer-2026-11-01.json).

## Reproduce the remaining runtime verification

With the application running, execute in a normal macOS Terminal with network access:

```sh
cd /Users/abc/Desktop/urbanPlase_ai
.venv/bin/python scripts/ingest_osm.py meknes
.venv/bin/python scripts/ingest_osm.py fes
.venv/bin/python scripts/check_api.py --frontend-url http://127.0.0.1:5173 --require-context
```

The importer must report existing, validated processed files before claiming the 503 is resolved. Then use **Retry** on the map and verify both city datasets, pan/zoom, local layer controls, source metadata, mode switching, synthetic comparison, reload behavior, and Console/Network. Test desktop and mobile sizes. Provide any failing 404 URL/body. Those genuine-file and browser checks remain prerequisites for completing the acceptance criteria.
