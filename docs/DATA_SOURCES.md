# Data sources and provenance

## Current data separation

Dashboard and ML demonstrations use deterministic synthetic fixtures (seed 42 for Meknes, 84 for Fes). Each city has 144 illustrative locations across five demonstration years. These are not neighborhoods, satellite acquisitions or real population measurements. They remain separate from the atlas observation catalog.

The atlas accepts actual OSM snapshots and dated environmental sources. **No downloaded Landsat scene, authoritative Meknes study boundary or processed real acquisition is bundled.** Implemented processing is distinct from connected/validated observations.

## Landsat Collection 2 Level-2 workflow

The implemented local processor accepts Landsat 8/9 Collection 2 **L2SP** scenes and original MTL JSON/text metadata. Required bands are `ST_B10`, `SR_B4` (red), `SR_B5` (NIR), `SR_B6` (SWIR1), `QA_PIXEL` and `QA_RADSAT`. No Earth Engine, paid service or processing credentials are required after download. Original download acquisition through USGS is separate.

Processing validates product identity, date/time, calibration, dimensions, CRS and pixel alignment, masks cloud/shadow/fill/snow and saturation/terrain flags, calculates LST/NDVI/NDBI, reprojects and clips to a supplied documented study polygon, and creates GeoTIFFs, quality/provenance metadata and catalog entries. The pipeline does not create an official boundary or substitute demonstration values when data are missing.

See [LANDSAT_PIPELINE.md](LANDSAT_PIPELINE.md) for required inputs, boundary metadata, exact processing/startup commands, mask policy, thresholds, outputs and validation limits. The CLI is `scripts/process_landsat.py`. Real outputs are labelled `processed-satellite-observation`; test products are labelled `synthetic-test-fixture` and cannot be registered or served as observations.

Each run preserves raw MTL metadata, the supplied boundary file, acquisition time, satellite/product identity, source/license attribution, input SHA256 hashes, input/output grids, processing parameters, processor hash and runtime versions. GeoTIFF tags and `manifest.json` retain this information. The catalog references scientific output files; this phase does not populate database `raster_metadata` records.

The source attribution is USGS/NASA Landsat 8–9, USGS EROS, with dataset DOI [10.5066/P9OGBGM6](https://doi.org/10.5066/P9OGBGM6). Scientific definitions follow [USGS scaling guidance](https://www.usgs.gov/faqs/how-do-i-use-a-scale-factor-landsat-level-2-science-products) and [Collection 2 QA definitions](https://www.usgs.gov/landsat-missions/landsat-collection-2-quality-assessment-bands). See [USGS surface-temperature documentation](https://www.usgs.gov/landsat-missions/landsat-collection-2-surface-temperature) for source citation and known ASTER/emissivity/cloud-adjacency caveats.

A bounded public STAC discovery CLI is available; authenticated/automatic scene asset acquisition, Landsat 4–7, seasonal compositing, aerosol-confidence filtering and ST uncertainty filtering are not implemented. Source radiometric screening and project plausibility thresholds are explicitly documented, rather than claimed as measured Meknes conditions. No real-world model accuracy follows from this pipeline.

## OSM and basemaps

`scripts/ingest_osm.py` imports bounded online Overpass extracts or offline raw Overpass JSON. It retains attribution/license, query, response hash, retrieval time and OSM base timestamp. Retrieval time is not environmental acquisition time. OSM land-use tags are not NDVI or temperature observations. Missing building heights remain unavailable.

The default dark/light basemaps use external CARTO styles with provider attribution. Local OSM snapshots are separate from the external basemap. Satellite/terrain providers are optional and have not been verified here. The earlier OSM download attempt failed DNS resolution.

## Other products and uploaded data

Sentinel-2, WorldPop, NASA Earthdata and Earth Engine are not connected acquisition services. Earth Engine requires its own authenticated project, but this Landsat processor does not depend on it. Real population density, measured vulnerability and validated land-cover expansion require their own sourced datasets and methods.

CSV/GeoJSON uploads are inspected for quality and registered as reports; they do not automatically replace analytical records, retrain models or activate map sources. GeoJSON is expected in WGS84. No silent repair/reprojection of mislabeled geometry occurs in the Landsat boundary workflow.

## Geographic suggestions and catalog publication

Header city/place search uses Photon/komoot's OSM-based provider through the existing API. Requests are debounced/cancelled in the frontend and cached/rate-limited in the backend. The public demo has reasonable-use limits and no SLA; provider failures return explicit errors, retaining registered study-area choices. Search coordinates/extent are geographic navigation data, not environmental observations; extent boxes never become invented boundaries. See [provider policy and deployment instructions](PREMIUM_UPGRADE.md#provider-deployment).

A public catalog entry now distinguishes observed/derived/predicted/synthetic/unavailable from processing state and availability. Merely registering a file does not make it an active map layer. Missing files/dependencies, invalid dates, undeclared classifications/units, failed processing and invalid palettes become diagnostics. The registry identifies available study coverage independently of searchable places. No other city receives initial-study data through name fallback.

## Acquisition audit — 2026-10-31

See [DATA_ACQUISITION_REPORT.md](DATA_ACQUISITION_REPORT.md) for source URLs, exact attempts, access requirements and on-disk evidence. Both requested OSM imports failed DNS at both endpoints. Bounded USGS/CDSE STAC queries and the official Morocco 2020 WorldPop download also failed DNS. **No real OSM snapshot, Landsat scene, Sentinel-2 scene or population TIFF is stored locally.** JSON failure audits are not datasets. No scene acquisition dates were verified.

The official WorldPop 2020 Morocco product uses people per pixel, approximately 3 arcseconds in WGS84; provider production date is 2018-11-01, distinct from reference year 2020. Global2 R2025A v1 spans 2015–2030; the exact Morocco 2026 item and access were not verified, and its alpha status must not be dropped. See [POPULATION_PIPELINE.md](POPULATION_PIPELINE.md). Public catalog discovery does not guarantee anonymous access to every asset.

The loader now prefers `backend/data/processed/<city>/context.geojson` and `backend/data/catalogs/environmental.json`, with legacy locations and explicit environment/registry paths preserved. No published catalog with placeholder observations is created.
