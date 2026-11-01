# Geographic API route diagnosis — 2026-10-31

## Current conclusion

**The reported live 404 is not yet resolved.** The checked-out FastAPI application registers the geographic router exactly once, uses `/api/geo`, implements catalog/context GETs with city parameters, and passes ASGI requests. Vite and the frontend agree on these URLs. There is no evidence supporting a source-level prefix or duplicate-router change.

The environment shows Python PID 91211 listening at 127.0.0.1:8000 with this project as its working directory, and Node PID 94894 listening at 127.0.0.1:5173 with the frontend working directory. These observations do not prove which code/configuration they loaded. Process arguments could not be inspected (`ps: operation not permitted`). Direct curl and Python HTTP requests could not connect; Python reports `Operation not permitted`, without an HTTP response/status.

Starting the expected app with `.venv/bin/python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000` completed application initialization but failed to bind with EPERM. Starting Vite with port 5173 and strictPort also failed to bind with EPERM. Existing listeners were not killed. An old/different responding backend or changed proxy target is a hypothesis, not a verified cause.

## Focused changes

- `scripts/check_api.py`: HTTP mode no longer imports the backend or creates database state. It uses only the standard library, records each target/component/status, checks health identity/version/loaded-source fingerprint, examines the responding OpenAPI GET paths, checks both cities' catalogs and plain/viewport context requests, and separates route 404, domain 404, missing OSM 503, server/data errors, city mismatches, non-JSON responses and transport failures. Non-JSON responses preserve actual status/content type and a bounded body preview. Direct and proxy reports are compared explicitly. Loopback checks avoid environment HTTP proxies. `--require-context` requires HTTP 200 context; otherwise explicit missing-snapshot 503 verifies the route without declaring data available.
- `backend/tests/test_api_diagnostics.py`: eight regression tests for the diagnostic, using temporary ASGI/transport fixtures. These fixtures are test-only and are not production API responses or datasets.
- `README.md`: links to this report and documents the diagnostic's strict data-availability option.
- This report. No frontend/UI, API response schema, router/prefix, or dataset changes were made in this follow-up.

## Actual HTTP and checkout tests

| Endpoint | Checkout ASGI test | Direct HTTP 8000 | Through Vite 5173 |
| --- | --- | --- | --- |
| `/api/system/health` | 200; UrbanPulse AI 0.2.0, fingerprint matches | Connection denied; no HTTP status | Connection denied; no HTTP status |
| `/api/openapi.json` | 200; geographic GET routes declared | Connection denied | Connection denied |
| `/api/geo/catalog?city=meknes` | 200; correct study area | Connection denied | Connection denied |
| `/api/geo/context?city=meknes` | 503; snapshot_missing | Connection denied | Connection denied |
| `/api/geo/catalog?city=fes` | 200; correct study area | Connection denied | Connection denied |
| `/api/geo/context?city=fes` | 503; snapshot_missing | Connection denied | Connection denied |

Viewport requests with bbox, zoom 13.2 and limit 2500 were also checked for both cities, with the same results. ASGI checks do not establish live server or proxy success. No genuine OSM snapshot is available; making missing context return a pretend 200 would misrepresent that state.

Execution evidence from this follow-up:

- `/tmp/urbanpulse-route-http.json`: real attempted HTTP checks, direct and proxy, exit 1.
- `/tmp/urbanpulse-route-asgi.json`: explicitly in-process checkout checks, exit 0.
- `npm --prefix frontend run build`: passed; existing MapLibre chunk-size advisory remains.
- `npm --prefix frontend test`: 15 passed.
- From `backend`, `../.venv/bin/python -m pytest -q`: 68 passed, 10 skipped (missing Rasterio); no failures. Starlette/httpx and physical-core detection warnings remain.

## Obtain the missing runtime evidence

Run this from a normal terminal in the project directory, where local ports are accessible:

```sh
.venv/bin/python scripts/check_api.py \
  --api-url http://127.0.0.1:8000 \
  --frontend-url http://127.0.0.1:5173 \
  --output /tmp/urbanpulse-live-api-check.json
```

The report's `components.backend` and `components.frontend_proxy` identify the failing side. A missing JSON `Not Found` route, OpenAPI path mismatch, old fingerprint, HTML response and denied connection are different failures. Exit 0 means the expected app and routes were verified; it does not assert that context data exists. Add `--require-context` if missing OSM context should also cause failure.

If direct backend passes and proxy fails, inspect the `API_PROXY_TARGET` used by the terminal/container launching Vite. Local default is `http://127.0.0.1:8000`; Docker web uses `http://api:8000`. Restart Vite after correcting its launch environment. The proxy preserves `/api`; no prefix rewrite belongs in the current source configuration.

If the responding backend identity/routes differ, inspect the process owning port 8000 from your normal terminal. Stop the old UrbanPulse process from its own terminal after confirming its identity, then launch this checkout:

```sh
# Terminal 1, project root:
.venv/bin/python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000

# Terminal 2, project root:
npm --prefix frontend run dev -- --port 5173 --strictPort
```

Docker's correct import target is `app.main:app` inside `/app`; local project-root startup uses `backend.app.main:app`. Do not rewrite either solely because their module paths differ. Repeat the HTTP diagnostic after restarting. Until a live report can be obtained, the exact root cause and frontend proxy operation remain unverified; no live fix is claimed.


## Specific 404 and duplicate context follow-up

The browser-console 404 was reported again. Direct requests with headers requested were executed for the four specified catalog/context URLs plus health, using curl and the Python diagnostic. All failed before an HTTP response: curl exit 7; Python reports EPERM. Therefore no live response body/headers or backend identity can be asserted. See [the actual HTTP attempt report](recovery/specific-404-http-2026-10-31.json). The live 404 root cause remains unresolved; no route/proxy-source change was made without supporting evidence.

This checkout's client is `frontend/src/lib/api.js`, imported by `main.jsx` and `UrbanMap.jsx`; `frontend/src/api.js` does not exist. The reported client path is a useful mismatch to investigate in browser module responses, but it alone does not prove an old frontend/server.

Implemented the separately requested request-lifecycle fix in `frontend/src/map/UrbanMap.jsx` and new `contextLoader.js`: debounce viewport changes, coalesce identical load/resize/moveend requests, normalize tiny coordinate jitter, abort obsolete work, reject stale responses, avoid identical camera-state updates, and permit repeated unchanged queries after a 30-second cooldown. Errors are still surfaced; no error becomes successful empty data. Cancelled requests can retry immediately. No render listener or polling timer was added. Existing MapLibre `load`/`moveend` events continue to drive loading; viewport/city changes remain distinct.

New `contextLoader.test.js` tests cancellation, stale response rejection, debounce, identical-viewport repetition, city separation, returning to an already loaded viewport, retry and cleanup. Added parametrized catalog/plain-context contract tests for both cities in `test_geo_routes_contract.py`, using temporary clearly labelled geometry fixtures only. No fixture is copied to application data.

`scripts/check_api.py` now records selected response headers (server/content-type/via/x-powered-by) and parsed JSON error bodies when an HTTP response is actually received. Its regression test uses a temporary HTTP-error transport fixture. Denied connections record null HTTP status and headers, never invented responses. A server header by itself is not proof of which app handled a request.

Final checks: production build passed; **22 frontend tests passed; 71 backend tests passed, 10 skipped for missing Rasterio**. Existing MapLibre chunk and dependency warnings remain. Checkout-only health/catalog tests pass with 200; context without genuine OSM remains explicit 503. The four required live direct/proxy URLs are not verified successful. No interface redesign, error suppression, fake observations, fallback dataset or duplicate endpoint was introduced.
