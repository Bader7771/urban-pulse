# OSM context investigation — 2026-11-01

## Actual outcome

The missing-data and repeated-request causes are identified, and pipeline/lifecycle repairs pass regression checks. **No real OSM data was downloaded, and visual map success is not claimed.** Local acquisition is blocked by DNS/network restrictions. The separate browser 404 remains unidentified until its URL/response is supplied; current backend and Vite logs contain no 404 for this running instance.

## Why context returns 503

`/api/geo/context` serves local OSM geometry independently of the external basemap and analytical/environmental datasets. It resolves a study area's explicit registry `context_path`, otherwise `backend/data/processed/<city>/context.geojson`, then the legacy `backend/data/<city>.geojson`. There are no processed or legacy snapshots for either city. The route therefore accurately returns 503 with `metadata.reason = snapshot_missing`. The restored catalog routes return 200.

The currently running application was confirmed in `.runtime/backend.log`: Uvicorn supervisor PID 81753 and its latest observed child PID 85831 serve port 8000; Node PID 81790 serves port 5173. Reload worker PIDs change when backend source changes. The log records startup of `backend.app.main:app` with the geographic routes present. These are not the old PID 91211 which previously lacked the geographic API.

Repeated requests occurred because each changed viewport got a different query key. The existing deduplication only remembered the last exact query, so city-wide snapshot absence was requested again after every pan/zoom. Several logged bounds differ by only around one millionth of a degree.

## Genuine acquisition attempts

Both cities were attempted with `scripts/ingest_osm.py`. Requests to Overpass Germany and Private.coffee failed before any response: `URLError: [Errno 8] nodename nor servname provided, or not known`. A separate request to the Geofabrik Morocco extract failed with `curl: (6) Could not resolve host: download.geofabrik.de`. No HTTP statuses or response geometry were received. Provider outages cannot be inferred from this session's DNS failures.

The [Private.coffee service page](https://overpass.private.coffee/) confirms its current interpreter URL and asks clients to optimize queries and limit simultaneous requests. The [Geofabrik Morocco page](https://download.geofabrik.de/africa/morocco.html) confirms a legitimate country-extract alternative; inspecting that page through the web tool did not download its data into the project. No retry loop or repeated full-country download was run.

| City | Intended requested extent [west, south, east, north] | Real imported features | Processed file |
| --- | --- | --- | --- |
| Meknes | [-5.589, 33.86, -5.519, 33.93] | 0; download failed | `backend/data/processed/meknes/context.geojson` absent |
| Fes | [-5.038, 34.0, -4.968, 34.07] | 0; download failed | `backend/data/processed/fes/context.geojson` absent |

These are intended extract windows, not acquired coverage or municipal boundaries. Actual provenance/failure evidence is saved in `backend/data/catalogs/osm-meknes-acquisition.json` and `osm-fes-acquisition.json`. No geometry was generated to fill the gap.

## Changes

- `backend/app/osm_context.py` (new): shared snapshot validation for metadata, city association, WGS84 bounds, supported geometry/kind combinations, unique feature IDs, study-area overlap and counts/extents.
- `scripts/ingest_osm.py`: current provider endpoint, optional `--endpoint`, POI nodes and additional relation categories, exclusion of incomplete relation rings and wrong-area features, duplicate removal, actual feature extent/count metadata, shared validation before atomic publication and when reusing data. Raw bytes/checksums/attribution remain preserved; processing failures retain raw input and report failure.
- `backend/app/geography.py`: file-size/mtime-aware snapshot cache, cached validation, clear malformed-input errors, supported POI priority and consistent ID sorting. A corrupt snapshot reports its error in catalog geography status while leaving the environmental inventory usable. Context itself still fails clearly; a missing file remains 503. Catalog geography includes accurate availability and city/reason metadata.
- `frontend/src/map/contextLoader.js`: bounded viewport cache, city-wide missing-snapshot cooldown, cache persistence across map remounts, explicit reset/retry, and existing cancellation/stale-result guards.
- `frontend/src/map/UrbanMap.jsx`: shared bounded cache, visible **Retry context**, and a POI visibility control.
- `frontend/src/map/MapCanvas.jsx`: local OSM POI layer and provider errors retaining the actual MapLibre message/source. The external basemap is unchanged and independent.
- `backend/tests/test_osm_pipeline.py` (new), `test_geography.py`, and `frontend/src/map/contextLoader.test.js`: validation and lifecycle regression coverage.
- `docs/MAP_WORKSPACE.md` and this report: operating instructions and evidence boundaries.

Docker already mounts `backend/data` at `/app/data`, matching `geography.py`'s container path. No database, Docker or dependency change was required.

## Verification

- Backend: **97 tests passed**, none failed/skipped.
- Frontend: **34 tests passed**.
- Production build: **passed**, existing large-bundle advisory remains.
- Temporary OSM-shaped unit fixtures for each city test raw retention, conversion, discovery, actual ASGI HTTP dispatch, catalog/context 200, zoom suppression, bounding-box filtering, limits and city identity. They contain artificial test geometry and are only created under pytest temporary directories. They are not imported application data.
- Checked-out application without real snapshots: health/catalog 200; plain and viewport context **503 `snapshot_missing`** for both cities. Diagnostic `--in-process --require-context` exits **1**, correctly requiring genuine context.
- Actual direct and Vite-proxy requests: all blocked by local network permissions before receiving an HTTP response. [Live attempt report](recovery/osm-context-live-2026-11-01.json), [explicitly in-process report](recovery/osm-context-inprocess-2026-11-01.json).
- Browser Console/Network and visual POI/layer rendering: **unverified**, because browser-control execution tools are unavailable. Exact URL/body of the separately reported 404 is still required. No favicon, glyph, tile or dataset URL is guessed as its cause.

## Remaining acquisition and browser check

Run where normal terminal network access is permitted:

```sh
cd /Users/abc/Desktop/urbanPlase_ai
.venv/bin/python scripts/ingest_osm.py meknes
.venv/bin/python scripts/ingest_osm.py fes
.venv/bin/python scripts/check_api.py --frontend-url http://127.0.0.1:5173 --require-context
```

Leave the running app open, choose **Retry context**, then test each city, pan/zoom and layer controls. Successful import logs give raw/processed paths and counts. Those files must be inspected before claiming genuine data acquisition or disappearance of the map error. An offline raw Overpass export can also be imported with `--input`; record the original query with `--query-file` when known.
