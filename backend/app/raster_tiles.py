"""Bounded local GeoTIFF XYZ rendering. Colorized PNGs are display products only."""
from functools import lru_cache
import math
import struct
import zlib

import numpy as np


def tile_bounds(z, x, y):
    if not (0 <= z <= 22 and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
        raise ValueError("Invalid XYZ tile address")
    edge = 20037508.342789244
    step = 2 * edge / 2 ** z
    return (-edge + x * step, edge - (y + 1) * step, -edge + (x + 1) * step, edge - y * step)


def colorize(values, limits, colors):
    if len(limits) != 2 or not all(math.isfinite(v) for v in limits) or limits[0] >= limits[1] or not math.isfinite(limits[1]-limits[0]):
        raise ValueError("Finite increasing palette range required")
    if len(colors) < 2:
        raise ValueError("At least two palette colors required")
    try:
        palette = np.array([[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in colors if len(c) == 7 and c[0] == "#"])
        if len(palette) != len(colors):
            raise ValueError()
    except (TypeError, ValueError, IndexError) as exc:
        raise ValueError("Palette must contain #RRGGBB colors") from exc
    values = np.asarray(values, dtype=float)
    valid = np.isfinite(values)
    t = np.clip((np.where(valid, values, limits[0]) - limits[0]) / (limits[1] - limits[0]), 0, 1)
    channels = [np.interp(t, np.linspace(0, 1, len(palette)), palette[:, i]) for i in range(3)]
    return np.dstack([*channels, valid.astype("uint8") * 255]).astype("uint8")


def encode_png(pixels):
    h, w, _ = pixels.shape
    def chunk(kind, data):
        return struct.pack("!I", len(data)) + kind + data + struct.pack("!I", zlib.crc32(kind + data) & 0xffffffff)
    raw = b"".join(b"\x00" + row.tobytes() for row in pixels)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack("!2I5B", w, h, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def categorical(values, legend):
    """Exact class-code colouring; unknown codes and nodata stay transparent."""
    pixels = np.zeros(values.shape + (4,), dtype="uint8")
    for value, color in legend:
        hit = values == value
        pixels[hit] = [int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16), 255]
    return pixels


@lru_cache(maxsize=256)
def render_tile(path, mtime_ns, file_size, z, x, y, limits, colors, band=1, scale=1, offset=0, legend=None, smooth=False):
    # mtime/size participate in the cache key so replaced products do not retain old tiles.
    from .landsat import require_rasterio
    rasterio = require_rasterio()
    from rasterio.enums import Resampling
    from rasterio.transform import from_bounds
    from rasterio.vrt import WarpedVRT
    bounds = tile_bounds(z, x, y)
    with rasterio.open(path) as src:
        if not src.crs:
            raise ValueError("Raster CRS required")
        # Nearest keeps the original pixel blocks (inspection); bilinear is a display-only interpolation.
        method = Resampling.bilinear if smooth and not legend else Resampling.nearest
        with WarpedVRT(src, crs="EPSG:3857", transform=from_bounds(*bounds, 256, 256), width=256, height=256,
                       resampling=method, dtype="float32", nodata=np.nan) as vrt:
            values = vrt.read(band, masked=True).filled(np.nan)
    if legend:
        return encode_png(categorical(values, legend))
    values = values.astype(float) * scale + offset
    return encode_png(colorize(values, limits, colors))
