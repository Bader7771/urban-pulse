# Local population raster workflow

No population TIFF is included or currently connected. This workflow requires Rasterio and a genuinely acquired raster, documented study geometry and provider metadata. It never creates population estimates.

## Verified public source

[WorldPop Morocco 2020](https://hub.worldpop.org/geodata/summary?id=6394) describes an estimated count of people per pixel, WGS84, 3 arcseconds (approximately 100 m at the equator), using Random Forest dasymetric redistribution. Its reference year is 2020; its stated production date is 2018-11-01. These are different concepts. DOI: 10.5258/SOTON/WP00645. Source page specifies CC BY 4.0 with additional ODbL conditions for OSM-derived datasets; retain the provider's applicable conditions and citation.

The linked country raster is approximately 255 MB. Download it once for both city subsets:

```sh
.venv/bin/python scripts/download_asset.py \
  --url https://data.worldpop.org/GIS/Population/Global_2000_2020/2020/MAR/mar_ppp_2020.tif \
  --output backend/data/raw/worldpop/mar_ppp_2020.tif
```

This command was attempted on 2026-10-31 and failed DNS. Only its `.acquisition.json` failure report exists. The downloader checks TIFF signatures, dimensions/CRS if Rasterio is installed, hashes successful files, refuses sign-in HTML and preserves existing files/partials. A TIFF header alone is not raster validation or map publication. Anonymous public URLs only; credentials and protected download flows are deliberately separate.

## Metadata and clipping

Create `backend/data/raw/worldpop/mar-2020-source.json` with metadata taken from the actual source, for this verified legacy release:

```json
{
  "dataset_name": "WorldPop Morocco population counts 2020, Global1",
  "origin": "WorldPop Morocco 2020; DOI 10.5258/SOTON/WP00645",
  "attribution": "WorldPop and CIESIN (2018), Global High Resolution Population Denominators Project; DOI 10.5258/SOTON/WP00645",
  "license": "CC BY 4.0; retain applicable provider ODbL conditions",
  "reference_year": 2020,
  "produced_at": "2018-11-01",
  "unit": "people/pixel",
  "method": "Provider Random Forest-based dasymetric redistribution; UrbanPulse native-grid clipping only",
  "model_id": "WorldPop Global1 Morocco 2020, WP00645",
  "release_status": "not stated on legacy product page"
}
```

Here `produced_at` records the provider's stated production date; it is not a satellite acquisition date. Supply separately sourced boundary files following [LANDSAT_PIPELINE.md](LANDSAT_PIPELINE.md). Do not create a purported administrative boundary from the query rectangle.

```sh
.venv/bin/python scripts/prepare_population.py \
  --city meknes \
  --input backend/data/raw/worldpop/mar_ppp_2020.tif \
  --metadata backend/data/raw/worldpop/mar-2020-source.json \
  --boundary /absolute/path/meknes-study-area.geojson \
  --output backend/data/processed/meknes/population/counts-2020.tif \
  --catalog backend/data/catalogs/environmental.json

.venv/bin/python scripts/prepare_population.py \
  --city fes \
  --input backend/data/raw/worldpop/mar_ppp_2020.tif \
  --metadata backend/data/raw/worldpop/mar-2020-source.json \
  --boundary /absolute/path/fes-study-area.geojson \
  --output backend/data/processed/fes/population/counts-2020.tif \
  --catalog backend/data/catalogs/environmental.json
```

The processor requires full source-footprint coverage of the supplied boundary and bounds the read to four million pixels. It clips by native pixel centers without interpolation, density conversion or shifting the population grid. CRS, native resolution, missing pixels, valid percentage, source/metadata/boundary hashes and release status are retained in the manifest. Zero counts remain valid; source NoData, negatives and nonfinite values become NoData −9999. These subsets retain boundary-edge whole pixels; their sum is not a precise polygon population total.

Output estimates are registered as **predicted**, with `temporal_type: annual-estimate`, `reference_year`, original `people/pixel` units and no invented `acquired_at`. Catalog/API/UI support this reference-period contract. The frontend displays counts, not people/km². Tiles and sampling use the scientific raster; registration fails without a valid model/provenance declaration. User-upload inspection remains separate from publication.

For [Global2 R2025A v1](https://hub.worldpop.org/project/categories?id=3), preserve **alpha** status and the exact version, citation, reference year and source model. The release covers 2015–2030; the exact Morocco 2026 item was not machine-verified in this session. Do not copy legacy Global1 metadata onto Global2. This workflow requires a supplied local product and is not a Global2 downloader.

No genuine population file was processed. Two synthetic native-count integration tests exist and skip when Rasterio is absent; passing metadata tests alone does not validate actual raster clipping/rendering. Native degree resolution is reported as degrees, not falsely as metres. No Docker/browser/runtime acceptance is claimed.
