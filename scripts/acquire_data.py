"""Acquire and process genuine raster datasets for the Meknes and Fes study areas.

Sources (no credentials required):
  * Landsat 8/9 Collection 2 Level-2 (USGS) via Microsoft Planetary Computer STAC (COGs, anonymous SAS token)
  * Sentinel-2 L2A (ESA Copernicus) via Planetary Computer
  * Copernicus DEM GLO-30 (ESA / Airbus) via Planetary Computer
  * ESA WorldCover 10 m (2021, v200) via Planetary Computer
  * WorldPop 2020 constrained (BSGM) 100 m population counts (data.worldpop.org; R2025A was evaluated
    and rejected as implausible for these municipalities, see catalogs/worldpop-r2025a-rejection.json)

Only the study-area window of each Cloud-Optimized GeoTIFF is read (HTTP range requests); the
native pixel grid and original digital numbers are preserved in backend/data/raw/. Processing
writes georeferenced GeoTIFFs to backend/data/processed/<city>/ and registers them in
backend/data/catalogs/environmental.json and backend/data/manifest.json.

Usage:
  python scripts/acquire_data.py all
  python scripts/acquire_data.py landsat --city meknes --years 2015 2020 2024 2025
  python scripts/acquire_data.py sentinel2 | dem | worldcover | worldpop | prediction
"""
from __future__ import annotations

import argparse
import datetime
import json
import math
import os
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
for key, value in {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "GDAL_HTTP_MAX_RETRY": "4", "GDAL_HTTP_RETRY_DELAY": "2",
                   "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif,.TIF,.tiff", "VSI_CACHE": "TRUE"}.items():
    os.environ.setdefault(key, value)

import numpy as np  # noqa: E402
import rasterio  # noqa: E402
from rasterio.features import geometry_mask  # noqa: E402
from rasterio.warp import transform_bounds, transform_geom  # noqa: E402
from rasterio.windows import Window, from_bounds  # noqa: E402
from shapely.geometry import box, mapping, shape  # noqa: E402

from backend.app import data_manifest  # noqa: E402
from backend.app.landsat import ATTRIBUTION as LANDSAT_ATTRIBUTION, process_scene, register_catalog  # noqa: E402
from backend.app.palettes import NDBI_COLORS, NDVI_COLORS, POPULATION_COLORS  # noqa: E402

DATA = ROOT / "backend" / "data"
CATALOG = DATA / "catalogs" / "environmental.json"
STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
CITIES = ("meknes", "fes")
NODATA = -9999.0
LANDSAT_ASSETS = {"red": "SR_B4", "nir08": "SR_B5", "swir16": "SR_B6", "lwir11": "ST_B10", "qa_pixel": "QA_PIXEL", "qa_radsat": "QA_RADSAT"}
WORLDCOVER = {10: ("Tree cover", "#006400"), 20: ("Shrubland", "#ffbb22"), 30: ("Grassland", "#ffff4c"), 40: ("Cropland", "#f096ff"),
              50: ("Built-up", "#fa0000"), 60: ("Bare / sparse vegetation", "#b4b4b4"), 70: ("Snow and ice", "#f0f0f0"),
              80: ("Permanent water bodies", "#0064c8"), 90: ("Herbaceous wetland", "#0096a0"), 95: ("Mangroves", "#00cf75"),
              100: ("Moss and lichen", "#fae6a0")}


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------
def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def boundary(city):
    path = DATA / "processed" / city / "geographic_features" / "boundary.geojson"
    if not path.exists():
        raise SystemExit(f"Missing {path}. Run scripts/extract_osm_pbf.py first: the municipal boundary defines every study extent.")
    data = json.loads(path.read_text())
    return shape(data["features"][0]["geometry"]), path, data["metadata"]


def extent(city, buffer=0.01):
    w, s, e, n = boundary(city)[0].bounds
    return [w - buffer, s - buffer, e + buffer, n + buffer]


def catalog_client():
    import planetary_computer
    import pystac_client
    return pystac_client.Client.open(STAC, modifier=planetary_computer.sign_inplace)


def aligned_window(src, bounds_lonlat):
    """Pixel-aligned window of `src` covering a WGS84 bbox (native grid preserved)."""
    bounds = transform_bounds("EPSG:4326", src.crs, *bounds_lonlat, densify_pts=21)
    window = from_bounds(*bounds, transform=src.transform)
    col0, row0 = math.floor(window.col_off), math.floor(window.row_off)
    col1, row1 = math.ceil(window.col_off + window.width), math.ceil(window.row_off + window.height)
    col0, row0 = max(col0, 0), max(row0, 0)
    col1, row1 = min(col1, src.width), min(row1, src.height)
    if col1 <= col0 or row1 <= row0:
        raise ValueError("Study extent does not intersect the raster")
    return Window(col0, row0, col1 - col0, row1 - row0)


def save_window(href, bounds_lonlat, output: Path, window_bounds=None):
    """Copy the study window of a remote COG to a local GeoTIFF with identical dtype/CRS/grid/nodata."""
    with rasterio.open(href) as src:
        if window_bounds is not None:  # exact native-CRS bounds (used to align 10 m with 20 m grids)
            window = from_bounds(*window_bounds, transform=src.transform).round_offsets().round_lengths()
        else:
            window = aligned_window(src, bounds_lonlat)
        data = src.read(window=window)
        profile = src.profile.copy()
        profile.update(driver="GTiff", width=int(window.width), height=int(window.height), transform=src.window_transform(window),
                       compress="deflate", tiled=True, blockxsize=256, blockysize=256, BIGTIFF="IF_SAFER")
        profile.pop("photometric", None)
        output.parent.mkdir(parents=True, exist_ok=True)
        part = output.with_suffix(output.suffix + ".part")
        with rasterio.open(part, "w", **profile) as dst:
            dst.write(data)
            dst.update_tags(**{k: v for k, v in src.tags().items() if len(str(v)) < 2000})
            dst.update_tags(urbanpulse_source_window=json.dumps([int(window.col_off), int(window.row_off), int(window.width), int(window.height)]),
                            urbanpulse_source_note="Study-area window of the original product; values and grid unchanged")
            for band in range(1, src.count + 1):
                if src.descriptions[band - 1]:
                    dst.set_band_description(band, src.descriptions[band - 1])
        part.replace(output)
        return {"crs": str(src.crs), "transform": list(src.window_transform(window))[:6], "window": [int(window.col_off), int(window.row_off), int(window.width), int(window.height)],
                "source_size": [src.width, src.height], "dtype": src.dtypes[0], "nodata": src.nodata,
                "bounds_native": list(rasterio.windows.bounds(window, src.transform))}


def download(url, output: Path):
    output.parent.mkdir(parents=True, exist_ok=True)
    part = output.with_suffix(output.suffix + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": "UrbanPulseAI/0.4 research data acquisition"})
    with urllib.request.urlopen(request, timeout=120) as response, part.open("wb") as stream:
        while block := response.read(1 << 20):
            stream.write(block)
    part.replace(output)
    return output


def write_product(path: Path, values, crs, transform, unit, description, tags, dtype="float32", nodata=NODATA, overview_resampling="average"):
    path.parent.mkdir(parents=True, exist_ok=True)
    profile = {"driver": "GTiff", "width": values.shape[1], "height": values.shape[0], "count": 1, "dtype": dtype, "crs": crs,
               "transform": transform, "nodata": nodata, "compress": "deflate", "tiled": True, "blockxsize": 256, "blockysize": 256}
    if dtype == "float32":
        profile["predictor"] = 3
        values = np.where(np.isfinite(values), values, nodata).astype("float32")
    part = path.with_suffix(".tif.part")
    with rasterio.open(part, "w", **profile) as dst:
        dst.write(values, 1)
        dst.set_band_unit(1, unit)
        dst.set_band_description(1, description)
        dst.update_tags(**{k: (v if isinstance(v, str) else json.dumps(v)) for k, v in tags.items()})
        levels = [f for f in (2, 4, 8, 16) if min(values.shape) // f >= 16]
        if levels:
            dst.build_overviews(levels, getattr(rasterio.enums.Resampling, overview_resampling))
    part.replace(path)
    return path


def wgs84_bounds(crs, transform, shape_):
    h, w = shape_
    left, top = transform * (0, 0)
    right, bottom = transform * (w, h)
    return list(transform_bounds(crs, "EPSG:4326", left, bottom, right, top, densify_pts=21))


def stats(values, inside=None):
    """Statistics over valid pixels; percentages relative to the study (municipal) pixels when `inside` is given."""
    domain = inside if inside is not None else np.ones(values.shape, dtype=bool)
    valid = values[np.isfinite(values) & domain]
    total = int(domain.sum())
    if not valid.size:
        return {"valid_pixels": 0, "study_pixels": total, "valid_percent": 0.0, "missing_pixels": total}
    p2, p98 = np.percentile(valid, [2, 98])
    return {"valid_pixels": int(valid.size), "study_pixels": total, "valid_percent": 100 * valid.size / total,
            "missing_pixels": int(total - valid.size),
            "minimum": float(valid.min()), "maximum": float(valid.max()), "mean": float(valid.mean()),
            "median": float(np.median(valid)), "p2": float(p2), "p98": float(p98), "std": float(valid.std())}


def study_mask(city, crs, transform, shape_):
    geom = transform_geom("EPSG:4326", crs, mapping(boundary(city)[0]))
    return geometry_mask([geom], shape_, transform, invert=True)


# ---------------------------------------------------------------------------
# Landsat 8/9 Collection 2 Level-2
# ---------------------------------------------------------------------------
def landsat(cities, years, max_cloud=10.0, min_clear=0.9):
    client = catalog_client()
    for city in cities:
        geom, boundary_path, _ = boundary(city)
        bounds = extent(city)
        for year in years:
            existing = json.loads(CATALOG.read_text()) if CATALOG.exists() else {}
            if existing.get("layers", {}).get(city, {}).get("lst", {}).get("periods", {}).get(str(year)):
                print(f"[landsat] {city} {year}: already catalogued, skipping")
                continue
            items = list(client.search(collections=["landsat-c2-l2"], bbox=bounds, datetime=f"{year}-06-01/{year}-09-15",
                                       query={"eo:cloud_cover": {"lt": max_cloud}, "platform": {"in": ["landsat-8", "landsat-9"]}}).items())
            items.sort(key=lambda i: (i.properties["eo:cloud_cover"], -int(i.properties["datetime"][5:7])))
            print(f"[landsat] {city} {year}: {len(items)} candidates")
            done = False
            for item in items:
                if not shape(item.geometry).buffer(-0.02).covers(geom):
                    continue  # scene footprint must contain the whole municipality
                # Full LANDSAT_PRODUCT_ID (with processing date) comes from the original asset file name.
                from urllib.parse import urlparse
                product = Path(urlparse(item.assets["red"].href).path).name.removesuffix("_SR_B4.TIF")
                scene_dir = DATA / "raw" / "landsat" / city / product
                for asset, suffix in LANDSAT_ASSETS.items():
                    target = scene_dir / f"{product}_{suffix}.TIF"
                    if not target.exists():
                        save_window(item.assets[asset].href, bounds, target)
                mtl = scene_dir / f"{product}_MTL.txt"
                if not mtl.exists():
                    download(item.assets["mtl.txt"].href, mtl)
                # Quick clear-sky screening inside the municipality before full processing.
                with rasterio.open(scene_dir / f"{product}_QA_PIXEL.TIF") as qa:
                    values = qa.read(1)
                    inside = study_mask(city, qa.crs, qa.transform, values.shape)
                    clear = float((((values & 0b111111) == 0) & (values != 1))[inside].mean())
                record = {"product_id": product, "cloud_cover_scene": item.properties["eo:cloud_cover"], "clear_fraction_municipality": clear}
                (scene_dir / "acquisition.json").write_text(json.dumps({**record, "stac_item": item.get_self_href() or item.id, "collection": "landsat-c2-l2",
                    "provider": "Microsoft Planetary Computer (USGS Landsat Collection 2 Level-2 COGs)", "acquired_window_bounds_wgs84": bounds,
                    "retrieved_at": now(), "assets": LANDSAT_ASSETS, "note": "Study-area windows of the original COG bands; DN values and 30 m grid unchanged"}, indent=2))
                if clear < min_clear:
                    print(f"  reject {product}: clear fraction {clear:.2%}")
                    continue
                result = process_scene(scene_dir, boundary_path, DATA / "processed" / city / "landsat", CATALOG, city=city,
                                       replace_year=True, min_coverage=0.99, max_pixels=4_000_000)
                manifest = json.loads(Path(result["manifest"]).read_text())
                out = Path(result["output_dir"])
                for theme in ("lst", "ndvi", "ndbi"):
                    q = manifest["quality"][theme]
                    data_manifest.record({
                        "id": f"landsat-{theme}-{city}-{manifest['acquisition_date']}", "source": "USGS Landsat Collection 2 Level-2 (via Microsoft Planetary Computer)",
                        "dataset": product, "satellite": manifest["satellite"], "acquisition_date": manifest["acquired_at"], "city": city,
                        "theme": theme, "crs": manifest["output_grid"]["crs"], "resolution": manifest["output_grid"]["resolution"],
                        "units": "K (stored; displayed in °C)" if theme == "lst" else "dimensionless index",
                        "bounds": manifest["study_boundary"]["bounds"], "processing_status": "processed-validated",
                        "processing": manifest["method"], "paths": [out / f"{theme}.tif", out / "manifest.json", scene_dir / f"{product}_MTL.txt"],
                        "quality": {**q, "clear_fraction_municipality": clear, "scene_cloud_cover": item.properties["eo:cloud_cover"]},
                        "license": "Public domain (USGS)", "attribution": LANDSAT_ATTRIBUTION})
                print(f"  processed {product}: clear {clear:.1%}, LST valid {manifest['quality']['lst']['valid_percent']:.1f}%")
                done = True
                break
            if not done:
                print(f"  no acceptable Landsat scene for {city} {year}")


# ---------------------------------------------------------------------------
# Sentinel-2 L2A
# ---------------------------------------------------------------------------
S2_VALID_SCL = (4, 5, 6, 7)  # vegetation, bare soil, water, unclassified; excludes nodata, saturated, dark/shadow, clouds, cirrus, snow


def s2_reflectance(dn, baseline):
    dn = dn.astype("float64")
    offset = -1000.0 if baseline >= 4.0 else 0.0  # BOA_ADD_OFFSET introduced with processing baseline 04.00 (Jan 2022)
    return np.where(dn > 0, (dn + offset) / 10000.0, np.nan)


def normalized(a, b):
    with np.errstate(divide="ignore", invalid="ignore"):
        result = (a - b) / (a + b)
    return np.where(np.isfinite(result) & (np.abs(result) <= 1), result, np.nan)


def sentinel2(cities, years, max_cloud=5.0):
    client = catalog_client()
    for city in cities:
        geom, _, boundary_meta = boundary(city)
        bounds = extent(city)
        for year in years:
            existing = json.loads(CATALOG.read_text()) if CATALOG.exists() else {}
            if existing.get("layers", {}).get(city, {}).get("s2_ndvi", {}).get("periods", {}).get(str(year)):
                print(f"[sentinel2] {city} {year}: already catalogued, skipping")
                continue
            items = list(client.search(collections=["sentinel-2-l2a"], bbox=bounds, datetime=f"{year}-06-15/{year}-09-15",
                                       query={"eo:cloud_cover": {"lt": max_cloud}}).items())
            items = [i for i in items if shape(i.geometry).covers(box(*bounds))]
            items.sort(key=lambda i: (i.properties["eo:cloud_cover"], i.properties.get("s2:nodata_pixel_percentage", 0)))
            print(f"[sentinel2] {city} {year}: {len(items)} fully covering candidates")
            for item in items[:4]:
                product = item.id
                raw_dir = DATA / "raw" / "sentinel2" / city / product
                info = {}
                info["SCL"] = save_window(item.assets["SCL"].href, bounds, raw_dir / "SCL.tif")
                ref = info["SCL"]["bounds_native"]
                for band in ("B11", "B8A"):
                    info[band] = save_window(item.assets[band].href, bounds, raw_dir / f"{band}.tif", window_bounds=ref)
                for band in ("B04", "B08"):
                    info[band] = save_window(item.assets[band].href, bounds, raw_dir / f"{band}.tif", window_bounds=ref)
                baseline = float(item.properties.get("s2:processing_baseline", "0"))
                with rasterio.open(raw_dir / "SCL.tif") as scl_src, rasterio.open(raw_dir / "B04.tif") as red_src, \
                        rasterio.open(raw_dir / "B08.tif") as nir_src, rasterio.open(raw_dir / "B11.tif") as swir_src, rasterio.open(raw_dir / "B8A.tif") as nir20_src:
                    scl = scl_src.read(1)
                    scl10 = np.repeat(np.repeat(scl, 2, axis=0), 2, axis=1)[:red_src.height, :red_src.width]
                    valid10 = np.isin(scl10, S2_VALID_SCL)
                    valid20 = np.isin(scl, S2_VALID_SCL)
                    inside10 = study_mask(city, red_src.crs, red_src.transform, (red_src.height, red_src.width))
                    inside20 = study_mask(city, scl_src.crs, scl_src.transform, scl.shape)
                    clear = float(valid20[inside20].mean())
                    if clear < 0.9:
                        print(f"  reject {product}: clear fraction {clear:.2%}")
                        continue
                    red, nir = s2_reflectance(red_src.read(1), baseline), s2_reflectance(nir_src.read(1), baseline)
                    swir, nir20 = s2_reflectance(swir_src.read(1), baseline), s2_reflectance(nir20_src.read(1), baseline)
                    ndvi = np.where(valid10 & inside10, normalized(nir, red), np.nan)
                    ndbi = np.where(valid20 & inside20, normalized(swir, nir20), np.nan)
                    crs, t10, t20 = red_src.crs, red_src.transform, scl_src.transform
                acquired = item.properties["datetime"]
                out = DATA / "processed" / city / "sentinel2" / product
                common = {"product_id": product, "acquired_at": acquired, "data_kind": "processed-satellite-observation", "satellite": item.properties.get("platform"),
                          "processing_baseline": str(baseline), "attribution": "Contains modified Copernicus Sentinel data " + acquired[:4] + " (ESA), processed by UrbanPulse",
                          "processing_version": "s2-l2a-indices-v1"}
                write_product(out / "ndvi.tif", ndvi, crs, t10, "dimensionless", "NDVI (B08,B04) 10 m", common)
                write_product(out / "ndbi.tif", ndbi, crs, t20, "dimensionless", "NDBI (B11,B8A) 20 m", common)
                method = (f"Sentinel-2 L2A BOA reflectance = (DN{' - 1000' if baseline >= 4 else ''})/10000 (processing baseline {baseline:.2f}); "
                          "SCL classes 4,5,6,7 retained (clouds, shadows, cirrus, snow, saturated and dark pixels masked); "
                          "NDVI=(B08-B04)/(B08+B04) at 10 m; NDBI=(B11-B8A)/(B11+B8A) at 20 m; native UTM grid, clipped to the municipal boundary.")
                quality = {"ndvi": stats(ndvi, inside10), "ndbi": stats(ndbi, inside20), "clear_fraction_municipality": clear, "scene_cloud_cover": item.properties["eo:cloud_cover"]}
                manifest = {**common, "city": city, "stac_item": product, "collection": "sentinel-2-l2a", "mgrs_tile": item.properties.get("s2:mgrs_tile"),
                            "provider": "Microsoft Planetary Computer (ESA Copernicus Sentinel-2 L2A COGs)", "crs": str(crs), "method": method, "quality": quality,
                            "inputs": info, "study_boundary": boundary_meta, "processed_at": now(),
                            "limitations": ["Optical indices only; Sentinel-2 has no thermal band and provides no land surface temperature",
                                            "SCL is a scene-classification heuristic; residual cloud edges are possible"]}
                (out / "manifest.json").write_text(json.dumps(manifest, indent=2))
                year_key = acquired[:4]
                entries = {}
                for theme, values, transform, res, colors, rng in (("s2_ndvi", ndvi, t10, 10, NDVI_COLORS, [-0.1, 0.8]), ("s2_ndbi", ndbi, t20, 20, NDBI_COLORS, [-0.4, 0.4])):
                    name = theme.split("_")[1]
                    entries[theme] = {"type": "raster", "tiles": [f"/api/geo/tiles/{theme}/{year_key}/{{z}}/{{x}}/{{y}}.png?city={city}"], "tile_size": 256,
                                      "sample_path": str((out / f"{name}.tif").resolve()), "band": 1, "origin": product, "attribution": common["attribution"],
                                      "acquired_at": acquired, "data_kind": "processed-satellite-observation", "product_id": product, "satellite": common["satellite"],
                                      "crs": str(crs), "resolution": [res, res], "resolution_unit": "m", "unit": "dimensionless", "range": rng, "colors": colors,
                                      "display_range_method": "Fixed index display range shared by all acquisitions", "method": method, "quality": quality[name],
                                      "data_range": [quality[name].get("minimum"), quality[name].get("maximum")], "manifest_path": str((out / "manifest.json").resolve()),
                                      "processing_version": common["processing_version"], "study_boundary": boundary_meta, "bounds": wgs84_bounds(crs, transform, values.shape)}
                register_catalog(CATALOG, entries, year_key, replace_year=True, city=city)
                for theme in ("ndvi", "ndbi"):
                    data_manifest.record({"id": f"sentinel2-{theme}-{city}-{acquired[:10]}", "source": "ESA Copernicus Sentinel-2 L2A (via Microsoft Planetary Computer)",
                                          "dataset": product, "acquisition_date": acquired, "city": city, "theme": theme, "crs": str(crs),
                                          "resolution": [10, 10] if theme == "ndvi" else [20, 20], "units": "dimensionless index",
                                          "bounds": entries["s2_" + theme]["bounds"], "processing_status": "processed-validated", "processing": method,
                                          "paths": [out / f"{theme}.tif", out / "manifest.json"], "quality": quality[theme],
                                          "license": "Copernicus Sentinel data terms (free, full and open)", "attribution": common["attribution"]})
                print(f"  processed {product}: clear {clear:.1%}, NDVI mean {quality['ndvi'].get('mean'):.3f}")
                break


# ---------------------------------------------------------------------------
# Copernicus DEM GLO-30 (terrain)
# ---------------------------------------------------------------------------
def dem():
    from rasterio.merge import merge
    client = catalog_client()
    region = [-6.0, 33.55, -4.6, 34.4]  # both cities with ~35-45 km terrain context
    items = list(client.search(collections=["cop-dem-glo-30"], bbox=region).items())
    print(f"[dem] {len(items)} Copernicus DEM tiles: {[i.id for i in items]}")
    sources = [rasterio.open(i.assets["data"].href) for i in items]
    mosaic, transform = merge(sources, bounds=region, nodata=-32767.0)
    crs = sources[0].crs
    raw = DATA / "raw" / "dem" / "copernicus_glo30_meknes_fes_region.tif"
    write_product(raw, mosaic[0].astype("float32"), crs, transform, "m",
                  "Copernicus DEM GLO-30 surface elevation (EGM2008 heights)",
                  {"source_tiles": json.dumps([i.id for i in items]), "horizontal_crs": "EPSG:4326 (WGS84)", "vertical_datum": "EGM2008 (EPSG:3855)",
                   "attribution": "© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA",
                   "surface_model": "DSM (includes buildings and vegetation canopy)"}, nodata=-32767.0, overview_resampling="average")
    for src in sources:
        src.close()
    values = mosaic[0][mosaic[0] > -1000]
    print(f"  mosaic {mosaic.shape[2]}x{mosaic.shape[1]} px, elevation {values.min():.0f}–{values.max():.0f} m")
    data_manifest.record({"id": "copernicus-dem-glo30-region", "source": "Copernicus DEM GLO-30 (ESA/Airbus) via Microsoft Planetary Computer",
                          "dataset": ", ".join(i.id for i in items), "acquisition_date": "2011-2015 (TanDEM-X acquisitions; GLO-30 release 2021)", "city": "meknes,fes",
                          "crs": "EPSG:4326 horizontal; EGM2008 vertical", "resolution": [1 / 3600, 1 / 3600], "units": "m",
                          "bounds": region, "processing_status": "mosaicked-clipped", "processing": "Tiles mosaicked and clipped to region; values unchanged",
                          "paths": [raw], "quality": {"minimum_m": float(values.min()), "maximum_m": float(values.max()), "mean_m": float(values.mean())},
                          "license": "Copernicus DEM licence (free use with attribution)",
                          "attribution": "© DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the EU and ESA"})
    for city in CITIES:
        with rasterio.open(raw) as src:
            window = aligned_window(src, extent(city, 0.02))
            values = src.read(1, window=window, masked=True).filled(np.nan).astype("float32")
            transform = src.window_transform(window)
            out = DATA / "processed" / city / "terrain" / "elevation.tif"
            write_product(out, values, src.crs, transform, "m", "Copernicus DEM GLO-30 elevation (EGM2008)",
                          {"source": raw.name, "vertical_datum": "EGM2008", "surface_model": "DSM"})
            slope = slope_degrees(values, transform)
            write_product(DATA / "processed" / city / "terrain" / "slope.tif", slope, src.crs, transform, "degree", "Slope from Copernicus DEM (Horn)",
                          {"source": raw.name, "method": "Horn (1981) 3x3 finite differences with geodesic pixel sizes"})
        data_manifest.record({"id": f"terrain-{city}", "source": "Copernicus DEM GLO-30", "city": city, "crs": "EPSG:4326", "units": "m / degree",
                              "bounds": extent(city, 0.02), "processing_status": "clipped+derived", "processing": "Elevation clipped; slope (Horn) derived",
                              "paths": [out, out.with_name("slope.tif")], "license": "Copernicus DEM licence", "attribution": "Copernicus DEM GLO-30 © DLR e.V. / Airbus, ESA"})
        print(f"  terrain {city}: {values.shape}")


def slope_degrees(z, transform):
    lat0 = transform.f
    rows = np.arange(z.shape[0])
    lat = np.radians(lat0 + (rows + 0.5) * transform.e)
    dy = abs(transform.e) * 111320.0
    dx = (abs(transform.a) * 111320.0 * np.cos(lat))[:, None]
    p = np.pad(z, 1, mode="edge")
    gx = ((p[:-2, 2:] + 2 * p[1:-1, 2:] + p[2:, 2:]) - (p[:-2, :-2] + 2 * p[1:-1, :-2] + p[2:, :-2])) / (8 * dx)
    gy = ((p[2:, :-2] + 2 * p[2:, 1:-1] + p[2:, 2:]) - (p[:-2, :-2] + 2 * p[:-2, 1:-1] + p[:-2, 2:])) / (8 * dy)
    return np.degrees(np.arctan(np.hypot(gx, gy))).astype("float32")


# ---------------------------------------------------------------------------
# ESA WorldCover 2021
# ---------------------------------------------------------------------------
def worldcover():
    client = catalog_client()
    for city in CITIES:
        bounds = extent(city)
        items = [i for i in client.search(collections=["esa-worldcover"], bbox=bounds).items() if i.properties.get("esa_worldcover:product_version", "").startswith("2")]
        items = items or list(client.search(collections=["esa-worldcover"], bbox=bounds).items())
        item = sorted(items, key=lambda i: i.properties["datetime"] or i.properties.get("start_datetime"))[-1]
        raw = DATA / "raw" / "worldcover" / city / f"{item.id}_map.tif"
        info = save_window(item.assets["map"].href, bounds, raw)
        with rasterio.open(raw) as src:
            classes = src.read(1)
            inside = study_mask(city, src.crs, src.transform, classes.shape)
            classes = np.where(inside, classes, 0).astype("uint8")
            out = DATA / "processed" / city / "landcover" / "worldcover_2021.tif"
            year = int((item.properties.get("start_datetime") or item.properties["datetime"])[:4])
            write_product(out, classes, src.crs, src.transform, "class", "ESA WorldCover land-cover class",
                          {"source": item.id, "classes": json.dumps({str(k): v[0] for k, v in WORLDCOVER.items()}), "data_kind": "processed-landcover-classification",
                           "reference_year": str(year)}, dtype="uint8", nodata=0, overview_resampling="mode")
            pixel_area = abs(src.res[0] * src.res[1]) * (111320.0 ** 2) * math.cos(math.radians((bounds[1] + bounds[3]) / 2))
            counts = {WORLDCOVER[int(k)][0]: {"pixels": int(v), "area_km2": round(v * pixel_area / 1e6, 3)} for k, v in zip(*np.unique(classes[classes > 0], return_counts=True))}
            res = list(src.res)
        legend = [{"value": k, "label": v[0], "color": v[1]} for k, v in WORLDCOVER.items()]
        entry = {"type": "raster", "tiles": [f"/api/geo/tiles/landcover/{year}/{{z}}/{{x}}/{{y}}.png?city={city}"], "tile_size": 256,
                 "sample_path": str(out.resolve()), "band": 1, "origin": f"ESA WorldCover {year} ({item.id})",
                 "attribution": f"© ESA WorldCover project {year} / Contains modified Copernicus Sentinel data ({year}) processed by ESA WorldCover consortium",
                 "status": "derived", "data_status": "derived", "temporal_type": "annual-estimate", "reference_year": year, "acquired_at": None,
                 "data_kind": "processed-landcover-classification", "product_id": item.id, "crs": "EPSG:4326", "resolution": res, "resolution_unit": "degrees",
                 "unit": "class", "range": [0, 100], "colors": [v[1] for v in WORLDCOVER.values()], "legend": legend, "categorical": True,
                 "method": "ESA WorldCover v200 10 m classification (Sentinel-1/2), clipped to the municipal boundary; class codes unchanged",
                 "quality": {"class_area": counts, "valid_percent": 100.0 * float((classes > 0).sum()) / max(int(inside.sum()), 1),
                             "missing_pixels": int(inside.sum() - (classes > 0).sum()), "study_pixels": int(inside.sum()),
                             "producer_reported_overall_accuracy": "76.7% (global, v200 validation report)"},
                 "processing_version": "worldcover-clip-v1", "bounds": wgs84_bounds("EPSG:4326", rasterio.open(out).transform, classes.shape)}
        _register_any(city, "landcover", year, entry)
        data_manifest.record({"id": f"worldcover-{city}-{year}", "source": "ESA WorldCover (via Microsoft Planetary Computer)", "dataset": item.id,
                              "acquisition_date": f"{year} (annual classification)", "city": city, "crs": "EPSG:4326", "resolution": res, "units": "class code",
                              "bounds": entry["bounds"], "processing_status": "clipped", "processing": entry["method"], "paths": [out, raw],
                              "quality": entry["quality"], "license": "CC BY 4.0", "attribution": entry["attribution"]})
        print(f"[worldcover] {city}: {item.id} built-up {counts.get('Built-up', {}).get('area_km2')} km²")
        del info


def _register_any(city, theme, year, entry):
    """Catalog writer for non-Landsat themes (register_catalog only accepts Landsat/population kinds)."""
    existing = json.loads(CATALOG.read_text()) if CATALOG.exists() else {"layers": {}}
    existing.setdefault("layers", {}).setdefault(city, {}).setdefault(theme, {}).setdefault("periods", {})[str(year)] = entry
    with tempfile.NamedTemporaryFile("w", dir=CATALOG.parent, suffix=".json", delete=False) as stream:
        json.dump(existing, stream, indent=2, allow_nan=False)
    Path(stream.name).replace(CATALOG)


# ---------------------------------------------------------------------------
# WorldPop population (people per pixel -> density with geodesic pixel area)
# ---------------------------------------------------------------------------
# WorldPop Global 2000-2020 constrained (BSGM) 2020. The newer Global2 R2025A constrained rasters were
# evaluated and rejected: they allocate only ~62k people to Meknes municipality (census 2014: ~520k),
# while this release gives ~541k (see backend/data/catalogs/worldpop-r2025a-rejection.json).
WORLDPOP = {2020: "https://data.worldpop.org/GIS/Population/Global_2000_2020_Constrained/2020/BSGM/MAR/mar_ppp_2020_constrained.tif"}
WORLDPOP_RELEASE = "WorldPop Global 2000-2020 constrained (BSGM), 100 m, 2020, people per pixel (doi:10.5258/SOTON/WP00684)"


def worldpop(years=(2020,)):
    from pyproj import Geod
    geod = Geod(ellps="WGS84")
    for year in years:
        url = WORLDPOP[year]
        raw = DATA / "raw" / "worldpop" / Path(url).name
        if not raw.exists():
            download(url, raw)
        with rasterio.open(raw) as src:
            source_info = {"crs": str(src.crs), "res": list(src.res), "nodata": src.nodata, "size": [src.width, src.height], "tags": src.tags()}
            for city in CITIES:
                window = aligned_window(src, extent(city))
                counts = src.read(1, window=window, masked=True).astype("float64").filled(np.nan)
                transform = src.window_transform(window)
                counts[counts < 0] = np.nan
                inside = study_mask(city, src.crs, transform, counts.shape)
                # Geodesic area of each pixel row (cells are equal-angle, so area varies with latitude).
                areas = np.empty(counts.shape[0])
                for r in range(counts.shape[0]):
                    top = transform.f + r * transform.e
                    left = transform.c
                    lons = [left, left + transform.a, left + transform.a, left]
                    lats = [top, top, top + transform.e, top + transform.e]
                    areas[r] = abs(geod.polygon_area_perimeter(lons, lats)[0]) / 1e6
                # Constrained products leave unsettled cells empty (nodata): those are zero population within the study area.
                count_values = np.where(inside, np.nan_to_num(counts, nan=0.0), np.nan)
                density = count_values / areas[:, None]
                out = DATA / "processed" / city / "population"
                tags = {"source": raw.name, "reference_year": str(year), "release": WORLDPOP_RELEASE,
                        "data_kind": "processed-population-estimate", "origin": "WorldPop 2020 constrained (BSGM)"}
                write_product(out / f"population_count_{year}.tif", count_values.astype("float32"), src.crs, transform, "people/pixel", "Estimated people per ~100 m cell", tags)
                write_product(out / f"population_density_{year}.tif", density.astype("float32"), src.crs, transform, "people/km²",
                              "Population density = people per cell / geodesic cell area", {**tags, "method": "count / geodesic pixel area (WGS84 ellipsoid)"})
                total = float(np.nansum(count_values))
                qd = stats(np.where(density > 0, density, np.nan), inside)
                method = ("WorldPop 2020 constrained (BSGM) 100 m people-per-cell (Random-Forest dasymetric model of census totals onto settled cells). "
                          "Density = count / geodesic WGS84 area of each cell (≈0.0083° × 0.0083°, area varies by latitude). "
                          "Unsettled (nodata) cells inside the municipality are 0 people. Modelled estimate, not a census count.")
                entry = {"type": "raster", "tiles": [f"/api/geo/tiles/population/{year}/{{z}}/{{x}}/{{y}}.png?city={city}"], "tile_size": 256,
                         "sample_path": str((out / f"population_density_{year}.tif").resolve()), "band": 1, "origin": f"WorldPop {year} constrained (BSGM)",
                         "attribution": "WorldPop (www.worldpop.org), University of Southampton — Global 2000-2020 constrained (BSGM), CC BY 4.0", "status": "derived", "data_status": "derived",
                         "temporal_type": "annual-estimate", "reference_year": year, "acquired_at": None, "data_kind": "processed-population-estimate",
                         "product_id": raw.stem, "crs": "EPSG:4326", "resolution": list(src.res), "resolution_unit": "degrees", "unit": "people/km²",
                         "range": [0.0, float(max(qd.get("p98", 1.0), 1.0))], "colors": POPULATION_COLORS, "display_range_method": "0 to 98th percentile of settled cells",
                         "method": method, "processing_version": "worldpop-density-v1",
                         "quality": {"total_population_estimate": round(total), "settled_cells": qd.get("valid_pixels"), **qd},
                         "count_path": str((out / f"population_count_{year}.tif").resolve()),
                         "bounds": wgs84_bounds(src.crs, transform, counts.shape)}
                _register_any(city, "population", year, entry)
                data_manifest.record({"id": f"worldpop-{city}-{year}", "source": WORLDPOP_RELEASE, "dataset": raw.name,
                                      "acquisition_date": f"{year} (modelled annual estimate)", "city": city, "crs": str(src.crs), "resolution": list(src.res),
                                      "units": "people/pixel (count) and people/km² (density)", "bounds": entry["bounds"], "processing_status": "clipped+density",
                                      "processing": method, "paths": [out / f"population_count_{year}.tif", out / f"population_density_{year}.tif", raw],
                                      "quality": entry["quality"], "license": "CC BY 4.0", "attribution": entry["attribution"], "source_info": source_info})
                print(f"[worldpop] {city} {year}: total ≈ {total:,.0f} people; median settled density {qd.get('median', 0):,.0f}/km²")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=["landsat", "sentinel2", "dem", "worldcover", "worldpop", "all"])
    parser.add_argument("--city", choices=CITIES, action="append")
    parser.add_argument("--years", type=int, nargs="+")
    args = parser.parse_args()
    cities = args.city or list(CITIES)
    if args.step in ("landsat", "all"):
        landsat(cities, args.years or [2015, 2020, 2024, 2025])
    if args.step in ("sentinel2", "all"):
        sentinel2(cities, args.years if args.step == "sentinel2" and args.years else [2018, 2025])
    if args.step in ("dem", "all"):
        dem()
    if args.step in ("worldcover", "all"):
        worldcover()
    if args.step in ("worldpop", "all"):
        worldpop()
