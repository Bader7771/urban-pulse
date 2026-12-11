"""Terrain tiles from the local Copernicus DEM GLO-30 mosaic (Terrarium encoding).

Elevation values are the DEM's own heights (EGM2008). Tiles outside the DEM extent are
not served; MapLibre then renders that area flat, which the UI states explicitly.
"""
from functools import lru_cache
from pathlib import Path

import numpy as np
from fastapi import APIRouter, HTTPException, Query, Response

from .raster_tiles import encode_png, tile_bounds

router = APIRouter(prefix="/api/geo/terrain", tags=["Terrain"])
DATA_DIR = Path(__file__).resolve().parents[1] / "data"
ATTRIBUTION = "Copernicus DEM GLO-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the EU and ESA"


def dem_path() -> Path:
    return DATA_DIR / "raw" / "dem" / "copernicus_glo30_meknes_fes_region.tif"


@lru_cache(maxsize=2)
def _bounds(path: str, mtime: int):
    import rasterio
    with rasterio.open(path) as src:
        return list(src.bounds)


def region_bounds():
    path = dem_path()
    return _bounds(str(path), path.stat().st_mtime_ns) if path.exists() else None


def terrarium(elevation: np.ndarray) -> np.ndarray:
    """Mapzen Terrarium: height = R*256 + G + B/256 - 32768."""
    value = np.clip(elevation + 32768.0, 0, 65535.996)
    r = np.floor(value / 256)
    g = np.floor(value - r * 256)
    b = np.floor((value - r * 256 - g) * 256)
    return np.dstack([r, g, b, np.full_like(r, 255)]).astype("uint8")


@lru_cache(maxsize=512)
def render(path: str, mtime: int, z: int, x: int, y: int) -> bytes | None:
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.transform import from_bounds
    from rasterio.vrt import WarpedVRT
    from rasterio.warp import transform_bounds
    bounds = tile_bounds(z, x, y)
    with rasterio.open(path) as src:
        west, south, east, north = transform_bounds("EPSG:3857", src.crs, *bounds)
        b = src.bounds
        if east <= b.left or west >= b.right or north <= b.bottom or south >= b.top:
            return None
        with WarpedVRT(src, crs="EPSG:3857", transform=from_bounds(*bounds, 256, 256), width=256, height=256,
                       resampling=Resampling.bilinear, dtype="float32", nodata=np.nan, src_nodata=src.nodata) as vrt:
            values = vrt.read(1, masked=True).filled(np.nan)
    # Pixels outside DEM coverage: copy the nearest valid DEM value along each row/column so the
    # tile edge does not drop to 0 m; tiles wholly outside are never served.
    if np.isnan(values).all():
        return None
    if np.isnan(values).any():
        from scipy import ndimage
        missing = np.isnan(values)
        _, (rows, cols) = ndimage.distance_transform_edt(missing, return_indices=True)
        values = values[rows, cols]
    return encode_png(terrarium(values))


@router.get("/{z}/{x}/{y}.png")
def terrain_tile(z: int, x: int, y: int):
    path = dem_path()
    if not path.exists():
        raise HTTPException(404, "No local DEM. Run scripts/acquire_data.py dem")
    try:
        tile_bounds(z, x, y)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    if z > 14:
        raise HTTPException(404, "DEM tiles end at zoom 14 (≈30 m source); MapLibre overzooms")
    payload = render(str(path), path.stat().st_mtime_ns, z, x, y)
    if payload is None:
        raise HTTPException(404, "Outside DEM coverage")
    return Response(payload, media_type="image/png", headers={"Cache-Control": "public, max-age=604800", "X-Data-Provenance": "Copernicus DEM GLO-30"})


@router.get("/sample")
def terrain_sample(lon: float = Query(..., ge=-180, le=180), lat: float = Query(..., ge=-90, le=90)):
    import rasterio
    path = dem_path()
    if not path.exists():
        return {"elevation_m": None, "reason": "No local DEM"}
    with rasterio.open(path) as src:
        b = src.bounds
        if not (b.left <= lon < b.right and b.bottom < lat <= b.top):
            return {"elevation_m": None, "reason": "Outside DEM coverage"}
        value = next(src.sample([(lon, lat)], masked=True))[0]
        elevation = None if np.ma.is_masked(value) else float(value)
        return {"elevation_m": elevation, "vertical_datum": "EGM2008", "horizontal_crs": "EPSG:4326", "resolution_arcsec": 1.0,
                "surface_model": "DSM (includes buildings/canopy)", "source": "Copernicus DEM GLO-30", "attribution": ATTRIBUTION,
                "sampling": "Nearest 1 arc-second DEM cell"}
