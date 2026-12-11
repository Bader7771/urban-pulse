"""Spatially indexed store for validated OpenStreetMap snapshots.

A processed snapshot (``context.geojson``) is copied into a SQLite database with an
R-tree index so the API can answer viewport queries, vector tiles, search and
statistics without holding a whole city in memory. SQLite with R-tree ships with
Python and needs no server. A PostGIS backend is not implemented: PostGIS was not
available on the development machine, so no untested loader is shipped.
"""
from __future__ import annotations

import json
import math
import sqlite3
import threading
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

import numpy as np
import shapely
from pyproj import Geod
from shapely.geometry import box, mapping, shape

GEOD = Geod(ellps="WGS84")
SCHEMA_VERSION = 2

# Map classes used for styling/statistics. Derived only from OSM tags.
GREEN = {"park", "garden", "recreation_ground", "grass", "village_green", "forest", "wood", "scrub",
         "grassland", "meadow", "orchard", "vineyard", "allotments", "cemetery", "golf_course", "pitch",
         "nature_reserve", "heath", "plant_nursery"}
WATER = {"water", "reservoir", "basin", "riverbank", "wetland"}
MAJOR_ROADS = {"motorway", "trunk", "primary", "secondary", "motorway_link", "trunk_link", "primary_link", "secondary_link"}


def category_for(properties: dict) -> str:
    tags = properties.get("tags") or {}
    kind = properties.get("kind")
    if kind == "building":
        return "building"
    if kind == "road":
        highway = tags.get("highway", "")
        if highway in MAJOR_ROADS:
            return "major_road"
        if highway in ("tertiary", "tertiary_link", "unclassified", "residential", "living_street", "service"):
            return "minor_road"
        if highway in ("footway", "path", "pedestrian", "steps", "cycleway", "track", "bridleway"):
            return "path"
        return "minor_road"
    if kind == "waterway":
        return "water"
    if kind == "boundary":
        return "boundary"
    if kind == "poi":
        return "poi"
    values = {tags.get(k) for k in ("leisure", "landuse", "natural", "water")}
    if values & WATER or tags.get("natural") == "water":
        return "water"
    if tags.get("leisure") in ("park", "garden"):
        return "park"
    if values & GREEN or tags.get("landuse") in ("farmland", "farmyard", "meadow"):
        return "green"
    landuse = tags.get("landuse")
    if landuse in ("residential", "commercial", "retail", "industrial", "military", "railway", "construction",
                   "education", "religious", "brownfield", "greenfield"):
        return landuse
    return "other_landuse"


def measures(geometry) -> tuple[float | None, float | None]:
    """Geodesic area (m²) for polygons and length (m) for lines on WGS84."""
    if geometry.geom_type in ("Polygon", "MultiPolygon"):
        return abs(GEOD.geometry_area_perimeter(geometry)[0]), None
    if geometry.geom_type in ("LineString", "MultiLineString"):
        return None, GEOD.geometry_length(geometry)
    return None, None


def flat_properties(properties: dict) -> dict:
    """Scalar attributes suitable for vector tiles (full tags stay in the store)."""
    tags = properties.get("tags") or {}
    result = {"id": str(properties["id"]), "kind": properties["kind"], "category": properties.get("category") or category_for(properties)}
    if properties.get("name"):
        result["name"] = str(properties["name"])
    for key in ("highway", "building", "leisure", "landuse", "natural", "amenity", "waterway", "shop", "tourism", "historic"):
        if tags.get(key):
            result[key] = str(tags[key])
    if properties.get("height_m") is not None:
        result["height_m"] = float(properties["height_m"])
    if properties.get("levels") is not None:
        result["levels"] = float(properties["levels"])
    result["height_source"] = properties.get("height_source") or "none"
    return result


def build_store(snapshot: dict, path: Path) -> dict:
    """Write a new store atomically; returns summary statistics."""
    path = Path(path)
    temporary = path.with_suffix(".sqlite.tmp")
    temporary.unlink(missing_ok=True)
    con = sqlite3.connect(temporary)
    try:
        con.executescript(
            """
            CREATE TABLE features(rid INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, kind TEXT NOT NULL,
                category TEXT NOT NULL, name TEXT, search TEXT, properties TEXT NOT NULL, geometry TEXT NOT NULL,
                area_m2 REAL, length_m REAL, height_m REAL, levels REAL);
            CREATE VIRTUAL TABLE features_rtree USING rtree(rid, minx, maxx, miny, maxy);
            CREATE INDEX features_kind ON features(kind, category);
            CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            """
        )
        counts, categories = Counter(), Counter()
        area_by_category, length_by_category = defaultdict(float), defaultdict(float)
        heights = Counter()
        for rid, feature in enumerate(snapshot["features"], start=1):
            properties = dict(feature["properties"])
            geometry = shape(feature["geometry"])
            category = category_for(properties)
            properties["category"] = category
            area, length = measures(geometry)
            tags = properties.get("tags") or {}
            names = " ".join(str(v) for k, v in tags.items() if k == "name" or k.startswith("name:") or k in ("alt_name", "old_name"))
            con.execute(
                "INSERT INTO features VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (rid, str(properties["id"]), properties["kind"], category, properties.get("name"), names.casefold() or None,
                 json.dumps(properties, ensure_ascii=False, separators=(",", ":")),
                 json.dumps(feature["geometry"], separators=(",", ":")), area, length,
                 properties.get("height_m"), properties.get("levels")),
            )
            w, s, e, n = geometry.bounds
            con.execute("INSERT INTO features_rtree VALUES (?,?,?,?,?)", (rid, w, e, s, n))
            counts[properties["kind"]] += 1
            categories[category] += 1
            if area:
                area_by_category[category] += area
            if length:
                length_by_category[category] += length
            if properties["kind"] == "building":
                heights[properties.get("height_source") or "none"] += 1
        summary = {
            "schema_version": SCHEMA_VERSION,
            "feature_counts": dict(counts),
            "category_counts": dict(categories),
            "area_m2_by_category": {k: round(v, 1) for k, v in area_by_category.items()},
            "length_m_by_category": {k: round(v, 1) for k, v in length_by_category.items()},
            "building_height_sources": dict(heights),
        }
        metadata = {**snapshot.get("metadata", {}), "store": summary}
        con.execute("INSERT INTO metadata VALUES ('snapshot', ?)", (json.dumps(metadata, ensure_ascii=False),))
        con.commit()
    finally:
        con.close()
    temporary.replace(path)
    return summary


class FeatureStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._local = threading.local()
        self.metadata = json.loads(self.con.execute("SELECT value FROM metadata WHERE key='snapshot'").fetchone()[0])

    @property
    def con(self) -> sqlite3.Connection:
        """One read-only connection per thread: FastAPI serves sync endpoints from a thread pool,
        and a shared sqlite3 connection is not safe for concurrent cursors."""
        con = getattr(self._local, "con", None)
        if con is None:
            con = self._local.con = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True)
        return con

    def _rows(self, bounds, kinds=None, limit=None, order=True):
        w, s, e, n = bounds
        sql = ("SELECT f.rid, f.id, f.kind, f.category, f.properties, f.geometry, f.area_m2 FROM features_rtree r "
               "JOIN features f ON f.rid=r.rid WHERE r.maxx>=? AND r.minx<=? AND r.maxy>=? AND r.miny<=?")
        params: list = [w, e, s, n]
        if kinds:
            sql += " AND f.kind IN (%s)" % ",".join("?" * len(kinds))
            params += list(kinds)
        if order:
            sql += (" ORDER BY CASE f.kind WHEN 'boundary' THEN 0 WHEN 'landcover' THEN 1 WHEN 'waterway' THEN 2 "
                    "WHEN 'road' THEN 2 WHEN 'poi' THEN 3 ELSE 4 END, f.id")
        if limit:
            sql += " LIMIT ?"
            params.append(limit)
        return self.con.execute(sql, params).fetchall()

    def count(self, bounds, kinds=None):
        w, s, e, n = bounds
        sql = "SELECT f.kind, COUNT(*) FROM features_rtree r JOIN features f ON f.rid=r.rid WHERE r.maxx>=? AND r.minx<=? AND r.maxy>=? AND r.miny<=?"
        params = [w, e, s, n]
        if kinds:
            sql += " AND f.kind IN (%s)" % ",".join("?" * len(kinds))
            params += list(kinds)
        return dict(self.con.execute(sql + " GROUP BY f.kind", params).fetchall())

    def features(self, bounds, kinds=None, limit=3500):
        """Exact-intersection GeoJSON features for a WGS84 bbox."""
        window = box(*bounds)
        result = []
        for _, identifier, kind, category, properties, geometry, _area in self._rows(bounds, kinds, None):
            geom = json.loads(geometry)
            if not shape(geom).intersects(window):
                continue
            props = json.loads(properties)
            result.append({"type": "Feature", "id": identifier, "geometry": geom, "properties": props})
        matched = len(result)
        return result[:limit], matched

    def get(self, identifier: str):
        row = self.con.execute("SELECT properties, geometry, area_m2, length_m FROM features WHERE id=?", (identifier,)).fetchone()
        if not row:
            return None
        properties = json.loads(row[0])
        properties["area_m2"], properties["length_m"] = row[2], row[3]
        return {"type": "Feature", "id": identifier, "geometry": json.loads(row[1]), "properties": properties}

    def search(self, query: str, limit=12):
        text = "%" + query.casefold().replace("%", "").replace("_", "") + "%"
        rows = self.con.execute(
            "SELECT id, kind, category, name, geometry FROM features WHERE search LIKE ? "
            "ORDER BY CASE kind WHEN 'poi' THEN 0 WHEN 'landcover' THEN 1 WHEN 'road' THEN 2 ELSE 3 END, LENGTH(name) LIMIT ?",
            (text, limit * 3)).fetchall()
        results, seen = [], set()
        for identifier, kind, category, name, geometry in rows:
            key = (name, kind)
            if key in seen:
                continue
            seen.add(key)
            geom = shape(json.loads(geometry))
            point = geom.representative_point()
            results.append({"id": identifier, "name": name, "kind": kind, "category": category,
                            "center": [point.x, point.y], "bbox": list(geom.bounds)})
            if len(results) >= limit:
                break
        return results

    def statistics(self, bounds=None):
        """Counts, footprint area and network length inside a bbox (geodesic, by bbox intersection)."""
        if bounds is None:
            return self.metadata.get("store", {})
        w, s, e, n = bounds
        rows = self.con.execute(
            "SELECT f.kind, f.category, COUNT(*), SUM(f.area_m2), SUM(f.length_m), SUM(f.height_m IS NOT NULL), SUM(f.levels IS NOT NULL) "
            "FROM features_rtree r JOIN features f ON f.rid=r.rid WHERE r.maxx>=? AND r.minx<=? AND r.maxy>=? AND r.miny<=? "
            "GROUP BY f.kind, f.category", (w, e, s, n)).fetchall()
        lon = (w + e) / 2
        bbox_area = abs(GEOD.geometry_area_perimeter(box(w, s, e, n))[0])
        stats = {"bbox": [w, s, e, n], "bbox_area_m2": bbox_area, "by_category": {}, "method":
                 "Features whose bounding boxes intersect the viewport; areas/lengths are whole-feature geodesic WGS84 measures (not clipped)."}
        for kind, category, count, area, length, heights, levels in rows:
            stats["by_category"][category] = {"kind": kind, "count": count, "area_m2": area, "length_m": length,
                                              "with_height_tag": heights, "with_levels_tag": levels}
        buildings = stats["by_category"].get("building")
        if buildings and buildings["area_m2"] and bbox_area:
            stats["building_coverage_ratio"] = min(1.0, buildings["area_m2"] / bbox_area)
        del lon
        return stats


@lru_cache(maxsize=8)
def open_store(path: str, mtime_ns: int) -> FeatureStore:
    return FeatureStore(Path(path))


# ---------------------------------------------------------------------------
# Mapbox Vector Tiles
# ---------------------------------------------------------------------------
EARTH = 20037508.342789244


def tile_bounds_3857(z, x, y):
    step = 2 * EARTH / 2 ** z
    return (-EARTH + x * step, EARTH - (y + 1) * step, -EARTH + (x + 1) * step, EARTH - y * step)


def tile_bounds_4326(z, x, y):
    n = 2 ** z
    west = x / n * 360 - 180
    east = (x + 1) / n * 360 - 180
    north = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    south = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (y + 1) / n))))
    return west, south, east, north


def to_mercator(coords: np.ndarray) -> np.ndarray:
    lon = np.radians(coords[:, 0])
    lat = np.radians(np.clip(coords[:, 1], -85.05112878, 85.05112878))
    return np.column_stack((6378137.0 * lon, 6378137.0 * np.log(np.tan(np.pi / 4 + lat / 2))))


def kinds_for_zoom(z: int):
    if z < 11:
        return ("boundary", "waterway", "landcover")
    if z < 13:
        return ("boundary", "waterway", "landcover", "road")
    if z < 14:
        return ("boundary", "waterway", "landcover", "road", "poi")
    return ("boundary", "waterway", "landcover", "road", "poi", "building")


def keep_feature(kind, category, properties, z, area):
    if kind == "road" and z < 13 and category != "major_road":
        return False
    if kind == "road" and z < 14 and category == "path":
        return False
    if kind == "landcover" and z < 13 and (area or 0) < 20000:
        return False
    return True


def render_vector_tile(store: FeatureStore, z: int, x: int, y: int) -> bytes:
    import mapbox_vector_tile

    lon_bounds = tile_bounds_4326(z, x, y)
    merc_bounds = tile_bounds_3857(z, x, y)
    # 4096-unit tile with a small buffer to hide clipping seams.
    span = merc_bounds[2] - merc_bounds[0]
    pad = span * 64 / 4096
    clip = box(merc_bounds[0] - pad, merc_bounds[1] - pad, merc_bounds[2] + pad, merc_bounds[3] + pad)
    tolerance = span / 4096 * (0.5 if z >= 15 else 1.0)
    origin, scale = np.array(merc_bounds[:2]), 4096 / span
    layers = defaultdict(list)
    for rid, identifier, kind, category, properties, geometry, area in store._rows(lon_bounds, kinds_for_zoom(z), None, order=False):
        geom = shapely.from_geojson(geometry)
        props = json.loads(properties)
        if geom.geom_type not in ("Polygon", "MultiPolygon"):
            area = None
        if not keep_feature(kind, category, props, z, area):
            continue
        geom = shapely.transform(geom, to_mercator)
        if z < 16:
            geom = shapely.simplify(geom, tolerance, preserve_topology=True)
        geom = shapely.intersection(geom, clip)
        if geom.is_empty:
            continue
        # Quantise to tile units here (vectorised) instead of the encoder's deprecated per-feature transform.
        geom = shapely.transform(geom, lambda c: (c - origin) * scale)
        attributes = flat_properties({**props, "category": category})
        if area:
            attributes["area_m2"] = round(area, 1)
        layers[kind].append({"geometry": geom, "properties": attributes, "id": rid})
    payload = [{"name": name, "features": features} for name, features in layers.items()]
    if not payload:
        return b""
    return mapbox_vector_tile.encode(payload, default_options={"extents": 4096, "y_coord_down": False})


@lru_cache(maxsize=512)
def cached_tile(path: str, mtime_ns: int, z: int, x: int, y: int) -> bytes:
    return render_vector_tile(open_store(path, mtime_ns), z, x, y)
