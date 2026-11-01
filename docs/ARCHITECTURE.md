# Architecture
Vite proxies /api to FastAPI. Docker uses an internal service destination; local dev uses port 8000. Frontend owns presentation, map camera and selection. Backend owns analytical calculations and upload quality inspection. SQLAlchemy stores upload reports. PostGIS defines geometry tables with spatial indexes; most research entities are schema scaffolding and are not yet populated.

The fixture generator is isolated from user-uploaded data. Map cells use WGS84. Cache model fitting per city in process. Request handlers are synchronous for CPU work and use FastAPI's thread pool; this is acceptable only for the small bounded fixture. Large satellite work requires a queue, workers, object storage and job persistence before integration.

Deploy locally via Compose. Vite is a development server, not production web serving. Production needs a compiled frontend reverse proxy, TLS, identity and rate limits.

## Premium application upgrade

`main.jsx` owns geographic selection, navigation, catalog identity and explicit synthetic sample context. `components/` provides reusable status/panel/search UI, `tokens.css` centralizes design, and `workspaces/` lazy-loads analytical charts, dataset management and settings. MapLibre mounts only for the atlas. Its context sources persist across viewport and paint updates; analytical sources reconcile by descriptor and return bounded geographic queries.

`study_areas.py` manages trusted study-area configuration separately from legacy demonstration engines. `geocoding.py` proxies configurable Photon suggestions with caching/rate limits and no fabricated fallback. `catalog_metadata.py` separates declared scientific status, source validation and processing state; local paths stay backend-side. Real observation/model datasets are not inferred from a place name. Existing SQLite/PostGIS architecture is retained; no Docker requirement or new spatial-persistence service is introduced. See [PREMIUM_UPGRADE.md](PREMIUM_UPGRADE.md).
