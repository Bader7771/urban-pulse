"""Local Landsat 8/9 Collection 2 L2SP processing; no download or synthetic fallback."""
from contextlib import ExitStack
from datetime import date, datetime, timezone
import hashlib
import json
import math
import platform
from pathlib import Path
import re
import tempfile

import numpy as np
from shapely.geometry import Point, mapping, shape
from shapely.ops import unary_union

VERSION = "landsat-c2-l2-v2-kelvin"
from .study_areas import INITIAL as STUDY_AREAS
ATTRIBUTION = "USGS / NASA Landsat 8-9 Collection 2 Level-2; USGS EROS, public domain; doi:10.5066/P9OGBGM6"
SR_MULT, SR_ADD = 0.0000275, -0.2
ST_MULT, ST_ADD = 0.00341802, 149.0
NODATA = -9999.0
BANDS = {"temperature": "ST_B10", "red": "SR_B4", "nir": "SR_B5", "swir": "SR_B6", "qa": "QA_PIXEL", "saturation": "QA_RADSAT"}
from .palettes import THERMAL_COLORS, NDVI_COLORS, NDBI_COLORS
SCALES = {"lst": {"unit": "K", "range": [263.15, 333.15], "colors": THERMAL_COLORS},
          "ndvi": {"unit": "dimensionless", "range": [-0.1, 0.8], "colors": NDVI_COLORS},
          "ndbi": {"unit": "dimensionless", "range": [-0.4, 0.4], "colors": NDBI_COLORS}}


def require_rasterio():
    try:
        import rasterio
        return rasterio
    except ImportError as exc:
        raise RuntimeError("Landsat processing requires Rasterio. Install backend/requirements.txt in this Python environment.") from exc


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_mtl(path):
    """Read JSON or ODL text MTL, preserving groups (L1 and L2 keys overlap)."""
    path = Path(path)
    if path.suffix.lower() == ".json":
        content = json.loads(path.read_text())
    elif path.suffix.lower() == ".txt":
        content, stack = {}, []
        current = content
        for line in path.read_text().splitlines():
            if "=" not in line:
                continue
            key, value = (part.strip() for part in line.split("=", 1))
            value = value.strip('"')
            if key == "GROUP":
                child = {}
                current[value] = child
                stack.append((current, value))
                current = child
            elif key == "END_GROUP":
                if not stack or stack[-1][1] != value:
                    raise ValueError("Unbalanced MTL groups")
                current, _ = stack.pop()
            else:
                current[key] = value
        if stack:
            raise ValueError("Unclosed MTL group")
    else:
        raise ValueError("Provide a USGS _MTL.json or _MTL.txt file")
    root = content.get("LANDSAT_METADATA_FILE") if isinstance(content, dict) else None
    if not isinstance(root, dict):
        raise ValueError("LANDSAT_METADATA_FILE group required")
    return root


def validate_metadata(root):
    product = root.get("PRODUCT_CONTENTS", {})
    image = root.get("IMAGE_ATTRIBUTES", {})
    if not isinstance(product, dict) or not isinstance(image, dict):
        raise ValueError("MTL product and image attribute groups must be objects")
    identifier = product.get("LANDSAT_PRODUCT_ID", "")
    if not isinstance(identifier, str):
        raise ValueError("LANDSAT_PRODUCT_ID must be a string")
    match = re.fullmatch(r"LC0([89])_L2SP_\d{6}_(\d{8})_(\d{8})_02_T[12]", identifier)
    if not match or product.get("PROCESSING_LEVEL") != "L2SP" or str(product.get("COLLECTION_NUMBER")).zfill(2) != "02":
        raise ValueError("Only Landsat 8/9 Collection 2 scene-based L2SP T1/T2 products are supported (not L1, L2SR or ARD)")
    try:
        acquired = date.fromisoformat(image.get("DATE_ACQUIRED", ""))
    except (TypeError, ValueError) as exc:
        raise ValueError("Valid DATE_ACQUIRED required") from exc
    if acquired.strftime("%Y%m%d") != match[2] or acquired > date.today():
        raise ValueError("Acquisition date disagrees with product ID or is in the future")
    if datetime.strptime(match[3], "%Y%m%d").date() < acquired:
        raise ValueError("Product processing date precedes acquisition")
    satellite = image.get("SPACECRAFT_ID")
    if satellite != f"LANDSAT_{match[1]}" or image.get("SENSOR_ID") != "OLI_TIRS":
        raise ValueError("SPACECRAFT_ID/SENSOR_ID disagree with supported product")
    # Missing calibration metadata is an error, never an assumption about L1 values.
    for group, prefix, bands, expected in [
        ("LEVEL2_SURFACE_REFLECTANCE_PARAMETERS", "REFLECTANCE", ["4", "5", "6"], (SR_MULT, SR_ADD)),
        ("LEVEL2_SURFACE_TEMPERATURE_PARAMETERS", "TEMPERATURE", ["ST_B10"], (ST_MULT, ST_ADD)),
    ]:
        for band in bands:
            for operation, factor in zip(("MULT", "ADD"), expected):
                key = f"{prefix}_{operation}_BAND_{band}"
                try:
                    value = float(root[group][key])
                except (KeyError, TypeError, ValueError) as exc:
                    raise ValueError(f"Missing/invalid Level-2 calibration: {key}") from exc
                if not math.isclose(value, factor, rel_tol=1e-8, abs_tol=1e-10):
                    raise ValueError(f"Unexpected Collection 2 calibration: {key}={value}")
    center_time = image.get("SCENE_CENTER_TIME")
    if not center_time:
        raise ValueError("SCENE_CENTER_TIME required")
    try:
        # Python accepts USGS fractional seconds beyond microseconds.
        timestamp = datetime.fromisoformat(f"{acquired.isoformat()}T{center_time}".replace("Z", "+00:00"))
        if timestamp.utcoffset() is None or timestamp.utcoffset().total_seconds() != 0:
            raise ValueError()
    except ValueError as exc:
        raise ValueError("SCENE_CENTER_TIME must be valid UTC time") from exc
    return {"product_id": identifier, "satellite": satellite, "sensor": image["SENSOR_ID"],
            "acquired_at": timestamp.isoformat(), "acquisition_date": acquired.isoformat(), "collection": "02", "processing_level": "L2SP"}


def load_boundary(path,city="meknes"):
    """Require a supplied attributed study boundary; never fabricate a Meknes polygon."""
    data = json.loads(Path(path).read_text())
    if data.get("type") != "FeatureCollection" or not data.get("features"):
        raise ValueError("Boundary must be a nonempty WGS84 GeoJSON FeatureCollection")
    crs = data.get("crs")
    if crs and crs.get("properties", {}).get("name") not in ("EPSG:4326", "urn:ogc:def:crs:OGC:1.3:CRS84"):
        raise ValueError("Boundary must be RFC 7946 longitude/latitude WGS84")
    metadata = data.get("metadata", {})
    if not isinstance(metadata, dict):
        raise ValueError("Boundary metadata must be an object")
    if not all(isinstance(metadata.get(k), str) and metadata[k].strip() for k in ("name", "source", "license", "boundary_type")):
        raise ValueError("Boundary metadata requires name, source, license and boundary_type")
    if metadata["boundary_type"] not in ("administrative", "analytical-study-area"):
        raise ValueError("boundary_type must be administrative or analytical-study-area")
    if metadata["boundary_type"] == "analytical-study-area" and not metadata.get("method"):
        raise ValueError("An analytical study area requires its delineation method")
    geometries = []
    for feature in data["features"]:
        geometry = shape(feature["geometry"])
        if geometry.geom_type not in ("Polygon", "MultiPolygon") or geometry.is_empty or not geometry.is_valid:
            raise ValueError("Boundary geometry must be valid nonempty polygons; no automatic repair")
        w, s, e, n = geometry.bounds
        if not all(math.isfinite(v) for v in geometry.bounds) or not (-180 <= w <= e <= 180 and -90 <= s <= n <= 90):
            raise ValueError("Boundary coordinates outside WGS84")
        geometries.append(geometry)
    boundary = unary_union(geometries)
    # Reference point is an existing project city coordinate, not a city boundary.
    if city not in STUDY_AREAS:raise ValueError("Only Meknes and Fes are supported by this Landsat workflow")
    center=STUDY_AREAS[city]["center"]
    if not boundary.covers(Point(*center)):
        raise ValueError(f"{city.title()} study area must include the project {city.title()} reference point {tuple(center)}")
    return boundary, metadata


def normalized_index(a, b):
    """Return NaN for unavailable, zero-denominator or outside [-1,1] values."""
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    result = np.full(a.shape, np.nan)
    valid = np.isfinite(a) & np.isfinite(b) & (np.abs(a + b) > 1e-12)
    np.divide(a - b, a + b, out=result, where=valid)
    return np.where(np.isfinite(result) & (result >= -1) & (result <= 1), result, np.nan)


def indicators(bands, masks=None, lst_range=(-80.0, 80.0)):
    """Compute on the aligned native grid before reprojection; pure NumPy for unit tests."""
    if set(bands) != set(BANDS):
        raise ValueError("All six Landsat bands are required")
    arrays = {k: np.asarray(v) for k, v in bands.items()}
    dimensions = {v.shape for v in arrays.values()}
    if len(dimensions) != 1 or any(v.ndim != 2 for v in arrays.values()):
        raise ValueError("Landsat bands must share two-dimensional shape")
    for key, a in arrays.items():
        if a.dtype != np.dtype("uint16"):
            raise ValueError(f"{key}: original uint16 Landsat DN/QA band required, not pre-scaled reflectance")
    if len(lst_range) != 2 or not all(math.isfinite(v) for v in lst_range) or lst_range[0] >= lst_range[1]:
        raise ValueError("Invalid LST screening range")
    valid = {k: np.ones(v.shape, dtype=bool) for k, v in arrays.items()}
    if masks is not None:
        if set(masks) != set(BANDS) or any(np.asarray(masks[k]).shape != arrays[k].shape for k in BANDS):
            raise ValueError("One aligned validity mask required per input band")
        valid = {k: np.asarray(masks[k], dtype=bool) for k in BANDS}
    qa, sat = arrays["qa"], arrays["saturation"]
    # QA_PIXEL 0..5: fill, dilated cloud, cirrus, cloud, shadow, snow.
    clear = ((qa & 63) == 0) & ((sat & (1 << 11)) == 0) & valid["qa"] & valid["saturation"]
    reflectance = {}
    reasons = {"qa_rejected_pixels": int(np.count_nonzero(~clear)), "bands": {}}
    for key, bit in (("red", 3), ("nir", 4), ("swir", 5)):
        dn = arrays[key]
        band_valid = clear & valid[key] & (dn >= 7273) & (dn <= 43636) & ((sat & (1 << bit)) == 0)
        reflectance[key] = np.where(band_valid, dn.astype(float) * SR_MULT + SR_ADD, np.nan)
        reasons["bands"][key] = {"nodata_pixels": int(np.count_nonzero(~valid[key] | (dn == 0))),
                                   "outside_reflectance_dn_range": int(np.count_nonzero((dn != 0) & ((dn < 7273) | (dn > 43636)))),
                                   "saturated_pixels": int(np.count_nonzero(sat & (1 << bit)))}
    dn = arrays["temperature"]
    celsius = dn.astype(float) * ST_MULT + ST_ADD - 273.15
    temp_valid = clear & valid["temperature"] & (dn >= 293)
    plausible = (celsius >= lst_range[0]) & (celsius <= lst_range[1])
    reasons["temperature_outside_screening_range"] = int(np.count_nonzero(temp_valid & ~plausible))
    reasons["temperature_nodata_pixels"] = int(np.count_nonzero(~valid["temperature"] | (dn == 0)))
    result = {"lst": np.where(temp_valid & plausible, celsius + 273.15, np.nan),
              "ndvi": normalized_index(reflectance["nir"], reflectance["red"]),
              "ndbi": normalized_index(reflectance["swir"], reflectance["nir"])}
    return result, reasons


def validate_alignment(datasets):
    reference = datasets["temperature"]
    if reference.crs is None:
        raise ValueError("Raster CRS missing")
    for key, src in datasets.items():
        if src.crs is None or src.count != 1 or src.dtypes != ("uint16",):
            raise ValueError(f"{key}: a single-band uint16 raster with CRS is required")
        if src.crs != reference.crs or (src.width, src.height) != (reference.width, reference.height) or not src.transform.almost_equals(reference.transform, precision=1e-8):
            raise ValueError(f"{key}: source dimensions, CRS, resolution or pixel alignment differ; refusing implicit QA alignment")
    if reference.transform.b != 0 or reference.transform.d != 0 or reference.transform.a <= 0 or reference.transform.e >= 0:
        raise ValueError("North-up unrotated source grid required")
    if not reference.crs.is_projected or reference.crs.linear_units != "metre" or not np.allclose(reference.res, (30, 30), atol=0.01):
        raise ValueError("Expected the Collection 2 Level-2 30 metre projected delivery grid")


def quality_statistics(values, study_mask, covered_mask):
    total = int(study_mask.sum())
    if total == 0:
        raise ValueError("Study boundary contains no output pixel centers at this resolution")
    valid = study_mask & np.isfinite(values)
    count = int(valid.sum())
    samples = values[valid]
    return {"study_pixels": total, "scene_covered_pixels": int((study_mask & covered_mask).sum()),
            "valid_pixels": count, "missing_pixels": total - count, "valid_percent": 100 * count / total,
            "missing_percent": 100 * (total - count) / total,
            "minimum": float(samples.min()) if count else None, "maximum": float(samples.max()) if count else None,
            "mean": float(samples.mean()) if count else None}


def catalog_entries(manifest, paths):
    year = manifest["acquisition_date"][:4]
    entries = {}
    for theme, path in paths.items():
        entries[theme] = {"type": "raster", "tiles": [f"/api/geo/tiles/{theme}/{year}/{{z}}/{{x}}/{{y}}.png?city={manifest.get('city','meknes')}"],
                          "tile_size": 256, "sample_path": str(path.resolve()), "band": 1,
                          "origin": manifest["product_id"], "attribution": ATTRIBUTION,
                          "acquired_at": manifest["acquired_at"], "data_kind": manifest["data_kind"],
                          "product_id": manifest["product_id"], "satellite": manifest["satellite"],
                          "crs": manifest["output_grid"]["crs"], "resolution": manifest["output_grid"]["resolution"], "resolution_unit":"m",
                          "unit": SCALES[theme]["unit"], "range": manifest.get("display_scales",{}).get(theme,SCALES[theme])["range"], "colors": SCALES[theme]["colors"],
                          "display_range_method": manifest.get("display_scales",{}).get(theme,{}).get("method","Documented processor display parameters"),
                          "method": manifest["method"], "quality": manifest["quality"][theme],
                          "data_range": [manifest['quality'][theme]['minimum'],manifest['quality'][theme]['maximum']],
                          "manifest_path": str(path.parent / "manifest.json"), "processing_version": VERSION,
                          "study_boundary": manifest["study_boundary"]}
    return entries


def register_catalog(path, entries, year, replace_year=False,city="meknes"):
    if any(d.get("data_kind") not in ("processed-satellite-observation", "processed-population-estimate") for d in entries.values()):
        raise ValueError("Test fixtures may not be registered as environmental observations")
    path = Path(path)
    existing = json.loads(path.read_text()) if path.exists() else {"layers": {}}
    if not isinstance(existing, dict) or not isinstance(existing.get("layers", {}), dict):
        raise ValueError("Catalog must be a JSON object with a layers object")
    # Work on a copy; preserve unrelated cities/themes/years.
    city_layers = existing.setdefault("layers", {}).setdefault(city, {})
    for theme, entry in entries.items():
        periods = city_layers.setdefault(theme, {}).setdefault("periods", {})
        old = periods.get(str(year))
        if old and old != entry and not replace_year:
            raise ValueError(f"{theme}: acquisition already catalogued for {year}; annual catalog supports one scene per year. Use --replace-year deliberately.")
        periods[str(year)] = entry
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, suffix=".json", delete=False) as stream:
        temporary = Path(stream.name)
        json.dump(existing, stream, indent=2, allow_nan=False)
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def process_scene(scene_dir, boundary_path, output_dir, catalog_path=None, *, mtl_path=None,
                  target_crs="EPSG:32630", resolution=30.0, min_coverage=0.95,
                  min_valid_percent=1.0, lst_range=(-80.0, 80.0), resampling="nearest",
                  replace_year=False, test_fixture=False, max_pixels=4_000_000,city="meknes"):
    """Process only the source AOI window, stage outputs, then register a successful run."""
    rasterio = require_rasterio()
    from rasterio.crs import CRS
    from rasterio.features import geometry_mask, geometry_window
    from rasterio.transform import from_origin
    from rasterio.warp import Resampling, reproject, transform_geom

    scene_dir, output_dir, boundary_path = Path(scene_dir).resolve(), Path(output_dir).resolve(), Path(boundary_path).resolve()
    if not math.isfinite(resolution) or resolution < 30:
        raise ValueError("Output resolution must be at least 30 metres; finer pixels imply no extra Landsat information")
    if not 0 <= min_coverage <= 1 or not 0 <= min_valid_percent <= 100 or resampling not in ("nearest", "bilinear"):
        raise ValueError("Invalid coverage/validity threshold or resampling")
    if test_fixture and catalog_path:
        raise ValueError("Test fixture outputs cannot be registered in a catalog")
    if not test_fixture and not catalog_path:
        raise ValueError("Provide --catalog to register real outputs (or --test-fixture only for tests)")
    if mtl_path is None:
        candidates = sorted(scene_dir.glob("*_MTL.json")) or sorted(scene_dir.glob("*_MTL.txt"))
        if len(candidates) != 1:
            raise ValueError("Exactly one scene MTL required, or pass --mtl explicitly")
        mtl_path = candidates[0]
    mtl_path = Path(mtl_path).resolve()
    root = read_mtl(mtl_path)
    meta = validate_metadata(root)
    if root.get("URBANPULSE_TEST_FIXTURE") and not test_fixture:
        raise ValueError("Synthetic test MTL requires --test-fixture and cannot publish observations")
    boundary, boundary_meta = load_boundary(boundary_path,city)
    target = CRS.from_user_input(target_crs)
    if not target.is_projected or target.linear_units != "metre":
        raise ValueError("Output CRS must be projected with metre units")
    native_paths = {key: scene_dir / f'{meta["product_id"]}_{suffix}.TIF' for key, suffix in BANDS.items()}
    metadata_keys = {"red": "FILE_NAME_BAND_4", "nir": "FILE_NAME_BAND_5", "swir": "FILE_NAME_BAND_6",
                     "temperature": "FILE_NAME_BAND_ST_B10", "qa": "FILE_NAME_QUALITY_L1_PIXEL", "saturation": "FILE_NAME_QUALITY_L1_RADIOMETRIC_SATURATION"}
    for key, path in native_paths.items():
        declared = root["PRODUCT_CONTENTS"].get(metadata_keys[key])
        if declared and declared != path.name:
            raise ValueError(f"{key}: MTL filename disagrees with product identity")
        if not path.is_file():
            raise ValueError(f"Missing original {key} band: {path.name}")
    final_dir = output_dir / meta["product_id"]
    if final_dir.exists():
        raise ValueError(f"Output exists; use a different output directory: {final_dir}")
    if catalog_path:
        catalog_path = Path(catalog_path).resolve()
        if catalog_path.suffix.lower() != ".json" or catalog_path in [mtl_path, boundary_path, *native_paths.values()] or catalog_path.is_relative_to(final_dir):
            raise ValueError("Catalog must be a separate .json configuration outside the product directory and source inputs")
        if catalog_path.exists():
            existing = json.loads(catalog_path.read_text())
            if not isinstance(existing, dict) or not isinstance(existing.get("layers", {}), dict):
                raise ValueError("Catalog must contain a layers object")
            for theme in SCALES:
                if existing.get("layers", {}).get(city, {}).get(theme, {}).get("periods", {}).get(meta["acquisition_date"][:4]) and not replace_year:
                    raise ValueError(f"{theme}: acquisition already catalogued for this year; use --replace-year deliberately")
    boundary_target = shape(transform_geom("EPSG:4326", target, mapping(boundary)))
    w, s, e, n = boundary_target.bounds
    w, s, e, n = math.floor(w / resolution) * resolution, math.floor(s / resolution) * resolution, math.ceil(e / resolution) * resolution, math.ceil(n / resolution) * resolution
    width, height = int(round((e - w) / resolution)), int(round((n - s) / resolution))
    if width * height > max_pixels or width < 1 or height < 1:
        raise ValueError("Output study grid exceeds pixel resource limit")
    target_transform = from_origin(w, n, resolution, resolution)
    study_mask = geometry_mask([mapping(boundary_target)], (height, width), target_transform, invert=True)
    with ExitStack() as stack:
        sources = {key: stack.enter_context(rasterio.open(path)) for key, path in native_paths.items()}
        validate_alignment(sources)
        reference = sources["temperature"]
        native_boundary = transform_geom("EPSG:4326", reference.crs, mapping(boundary))
        try:
            window = geometry_window(reference, [native_boundary], pad_x=1, pad_y=1)
        except rasterio.errors.WindowError as exc:
            raise ValueError("Landsat scene does not intersect the supplied study area") from exc
        if window.width * window.height > max_pixels:
            raise ValueError("Source AOI window exceeds pixel resource limit")
        arrays = {key: src.read(1, window=window) for key, src in sources.items()}
        masks = {key: src.read_masks(1, window=window) > 0 for key, src in sources.items()}
        # Zero QA values mean no flags, not nodata. USGS QA normally has no nodata declaration.
        # Honor explicit source masks; do not invent masks from QA==0.
        products, source_quality = indicators(arrays, masks, lst_range)
        source_transform = reference.window_transform(window)
        covered = np.zeros((height, width), dtype="uint8")
        reproject(np.ones(arrays["qa"].shape, dtype="uint8"), covered, src_transform=source_transform, src_crs=reference.crs,
                  dst_transform=target_transform, dst_crs=target, resampling=Resampling.nearest)
        coverage = float(np.count_nonzero(study_mask & (covered > 0))) / max(int(study_mask.sum()), 1)
        if not study_mask.any() or coverage < min_coverage:
            raise ValueError(f"Scene covers {coverage:.2%} of study pixel centers; required {min_coverage:.2%}")
        processed, quality = {}, {}
        for theme, values in products.items():
            destination = np.full((height, width), np.nan, dtype="float32")
            reproject(values.astype("float32"), destination, src_transform=source_transform, src_crs=reference.crs,
                      src_nodata=np.nan, dst_transform=target_transform, dst_crs=target, dst_nodata=np.nan,
                      resampling=getattr(Resampling, resampling))
            # Preserve missing/cloud holes with nearest validity even when bilinear is requested.
            validity = np.zeros((height, width), dtype="uint8")
            reproject(np.isfinite(values).astype("uint8"), validity, src_transform=source_transform, src_crs=reference.crs,
                      dst_transform=target_transform, dst_crs=target, resampling=Resampling.nearest)
            destination[~study_mask | (validity == 0)] = np.nan
            quality[theme] = quality_statistics(destination, study_mask, covered > 0)
            if quality[theme]["valid_pixels"] == 0 or quality[theme]["valid_percent"] < min_valid_percent:
                raise ValueError(f"{theme}: {quality[theme]['valid_percent']:.2f}% valid study pixels; required {min_valid_percent}% and at least one valid pixel")
            processed[theme] = destination
        input_grid = {"crs": str(reference.crs), "resolution": list(reference.res), "width": reference.width,
                      "height": reference.height, "transform": list(reference.transform), "window": list(window.flatten())}
    manifest = {**meta, "city":city, "processing_version": VERSION, "processed_at": datetime.now(timezone.utc).isoformat(),
                "data_kind": "synthetic-test-fixture" if test_fixture else "processed-satellite-observation",
                "processor_sha256": sha256(__file__),
                "runtime": {"python": platform.python_version(), "numpy": np.__version__, "rasterio": rasterio.__version__, "gdal": rasterio.__gdal_version__},
                "attribution": ATTRIBUTION, "source_metadata": root,
                "source_metadata_sha256": sha256(mtl_path),
                "inputs": {key: {"filename": path.name, "sha256": sha256(path), "metadata": inspect_input(path)} for key, path in native_paths.items()},
                "study_boundary": {**boundary_meta, "sha256": sha256(boundary_path), "crs": "EPSG:4326", "bounds": list(boundary.bounds)},
                "input_grid": input_grid, "output_grid": {"crs": str(target), "resolution": [resolution, resolution], "width": width,
                                                           "height": height, "transform": list(target_transform), "bounds": [w, s, e, n]},
                "parameters": {"qa_pixel_rejected_bits": [0, 1, 2, 3, 4, 5], "qa_radsat_terrain_bit": 11,
                               "reflectance_saturation_bits": {"red": 3, "nir": 4, "swir": 5}, "reflectance_dn_range": [7273, 43636],
                               "reflectance_scale": [SR_MULT, SR_ADD], "temperature_scale_kelvin": [ST_MULT, ST_ADD],
                               "lst_screening_range_celsius": list(lst_range), "minimum_coverage_fraction": min_coverage,
                               "minimum_valid_percent": min_valid_percent, "resampling": resampling, "clip_all_touched": False,
                               "output_nodata": NODATA},
                "scene_coverage_fraction": coverage, "source_window_quality": source_quality, "quality": quality,
                "method": "Kelvin storage; Celsius display only. USGS C2 L2SP scaling; QA_PIXEL fill/cloud/cirrus/shadow/snow and QA_RADSAT masking; NDVI=(NIR-red)/(NIR+red), NDBI=(SWIR1-NIR)/(SWIR1+NIR); explicit reflectance/LST screening; native-grid indices, reprojected and boundary-clipped.",
                "limitations": ["No gap filling or uncertainty inference", "30m delivered grid does not imply 30m native thermal resolution",
                                "ST_QA and aerosol confidence are not filtered; cloud-adjacency/ASTER emissivity limitations remain",
                                "Per-scene results, not an annual composite", "Study boundary authority is supplied by the user, not independently verified"]}
    # Derive LST display limits from this acquisition's valid clipped pixels.
    lst_valid=processed["lst"][np.isfinite(processed["lst"])]
    lo,hi=(float(v) for v in np.percentile(lst_valid,[2,98]))
    manifest["display_scales"]={key:{**scale,"method":"Fixed index display range shared by all acquisitions (values outside are clamped in display only)"} for key,scale in SCALES.items()}
    manifest["display_scales"]["lst"]={**SCALES["lst"],"range":[lo,hi] if lo<hi else [lo-.5,hi+.5],
                                         "method":"2nd–98th percentile of valid clipped LST pixels (display only; outliers clamped, values unchanged)"}
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".landsat-", dir=output_dir) as stage_name:
        stage = Path(stage_name)
        paths = {theme: final_dir / f"{theme}.tif" for theme in processed}
        for theme, values in processed.items():
            path = stage / f"{theme}.tif"
            profile = {"driver": "GTiff", "width": width, "height": height, "count": 1, "dtype": "float32", "crs": target,
                       "transform": target_transform, "nodata": NODATA, "compress": "deflate", "predictor": 3, "tiled": True,
                       "blockxsize": 256, "blockysize": 256}
            with rasterio.open(path, "w", **profile) as dst:
                dst.write(np.where(np.isfinite(values), values, NODATA).astype("float32"), 1)
                dst.set_band_description(1, theme.upper())
                dst.set_band_unit(1, SCALES[theme]["unit"])
                dst.update_tags(product_id=meta["product_id"], satellite=meta["satellite"], acquired_at=meta["acquired_at"],
                                units=SCALES[theme]["unit"], attribution=ATTRIBUTION, data_kind=manifest["data_kind"],
                                processing_version=VERSION, display_parameters=json.dumps(manifest["display_scales"][theme]), processing_parameters=json.dumps(manifest["parameters"]),
                                study_boundary=json.dumps(manifest["study_boundary"]), source_metadata_sha256=manifest["source_metadata_sha256"],
                                source_inputs=json.dumps(manifest["inputs"]), quality=json.dumps(quality[theme]))
                levels = [factor for factor in (2, 4, 8, 16) if min(width, height) // factor >= 1]
                if levels:
                    dst.build_overviews(levels, Resampling.nearest)
                    dst.update_tags(ns="rio_overview", resampling="nearest")
        manifest["outputs"] = {theme: {"filename": f"{theme}.tif", "sha256": sha256(stage / f"{theme}.tif"), "unit": SCALES[theme]["unit"], "nodata": NODATA} for theme in processed}
        (stage / "manifest.json").write_text(json.dumps(manifest, indent=2, allow_nan=False))
        (stage / mtl_path.name).write_bytes(mtl_path.read_bytes())
        (stage / "study-boundary.geojson").write_bytes(boundary_path.read_bytes())
        # Rename is same-filesystem and only occurs after every product passes validation.
        stage.rename(final_dir)
    if catalog_path:
        try:
            register_catalog(catalog_path, catalog_entries(manifest, paths), meta["acquisition_date"][:4], replace_year,city=city)
        except (OSError, ValueError) as exc:
            raise RuntimeError(f"Products validated and retained at {final_dir}, but catalog registration failed: {exc}") from exc
    return {"output_dir": str(final_dir), "manifest": str(final_dir / "manifest.json"), "catalog": str(Path(catalog_path).resolve()) if catalog_path else None,
            "data_kind": manifest["data_kind"], "quality": quality}


def inspect_input(path):
    rasterio = require_rasterio()
    with rasterio.open(path) as src:
        return {"crs": str(src.crs), "width": src.width, "height": src.height, "resolution": list(src.res), "transform": list(src.transform),
                "dtype": src.dtypes[0], "nodata": src.nodata, "bounds": list(src.bounds), "count": src.count}
