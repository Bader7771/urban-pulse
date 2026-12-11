"""Extract a validated OSM context snapshot for Meknes/Fes from a Geofabrik .osm.pbf extract.

Used instead of Overpass when public Overpass instances are unavailable or refuse the
client. Reads the PBF with GDAL's OSM driver (pyogrio), applies the same thematic
selection as scripts/ingest_osm.py, validates every geometry and publishes:

  backend/data/processed/<city>/geographic_features/boundary.geojson   municipal boundary (OSM admin_level 8)
  backend/data/processed/<city>/context.geojson                        validated GeoJSON snapshot
  backend/data/processed/<city>/geographic_features/osm_features.sqlite R-tree indexed store

Usage: python scripts/extract_osm_pbf.py --pbf backend/data/raw/osm/geofabrik/morocco-261209.osm.pbf meknes fes
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import math
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("OSM_MAX_TMPFILE_SIZE", "2000")  # MB of node cache before GDAL spills to disk

import pyogrio  # noqa: E402
from pyproj import Geod  # noqa: E402
from shapely.geometry import Point, box, mapping, shape  # noqa: E402

from backend.app.feature_store import build_store  # noqa: E402
from backend.app.osm_context import KINDS, validate_snapshot  # noqa: E402

DATA = ROOT / "backend" / "data"
CENTERS = {"meknes": (-5.554, 33.895), "fes": (-5.003, 34.035)}
RELATIONS = {"meknes": 2561177, "fes": 2799557}
BUFFER = 0.01  # degrees (~1 km) around the municipal boundary
TAG_PATTERN = re.compile(r'"((?:[^"\\]|\\.)*)"=>"((?:[^"\\]|\\.)*)"')
NATURAL = {"wood", "water", "scrub", "grassland", "wetland", "heath"}
LEISURE = {"park", "garden", "pitch", "recreation_ground", "golf_course", "nature_reserve"}
AMENITY_AREAS = {"school", "university", "hospital", "clinic", "place_of_worship", "marketplace", "college"}
SKIP_FIELDS = {"osm_id", "osm_way_id", "other_tags", "z_order", "geometry"}


def tags_of(row: dict) -> dict:
    tags = {k: str(v) for k, v in row.items() if k not in SKIP_FIELDS and v not in (None, "") and not (isinstance(v, float) and math.isnan(v))}
    if row.get("other_tags"):
        for key, value in TAG_PATTERN.findall(row["other_tags"]):
            tags[key.replace('\\"', '"')] = value.replace('\\"', '"')
    return tags


def classify(layer: str, tags: dict, geometry_type: str):
    """Return the snapshot kind, or None if the feature is outside the thematic selection."""
    if layer == "points":
        return "poi" if any(k in tags for k in ("amenity", "tourism", "historic")) else None
    if "building" in tags and layer == "multipolygons":
        return "building"
    if tags.get("boundary") == "administrative":
        return "boundary" if tags.get("admin_level") in ("8", "9", "10") else None
    if "highway" in tags and layer == "lines":
        return "road"
    if "waterway" in tags:
        return "waterway"
    if layer != "multipolygons":
        return None
    if tags.get("amenity") in AMENITY_AREAS or "historic" in tags:
        return "poi"
    if "landuse" in tags or tags.get("natural") in NATURAL or "water" in tags or tags.get("leisure") in LEISURE:
        return "landcover"
    return None


def parse_number(value, upper):
    try:
        number = float(str(value).strip().removesuffix(" m").removesuffix("m"))
    except (TypeError, ValueError):
        return None
    return number if 0 < number < upper else None


def to_feature(layer: str, row: dict, geometry):
    tags = tags_of(row)
    kind = classify(layer, tags, geometry.geom_type)
    if kind is None:
        return None, "not_selected"
    if layer == "points":
        identifier = f"node/{row['osm_id']}"
    elif layer == "lines":
        identifier = f"way/{row['osm_id']}"
    else:
        identifier = f"way/{row['osm_way_id']}" if row.get("osm_way_id") else f"relation/{row['osm_id']}"
    if geometry is None or geometry.is_empty:
        return None, "empty_geometry"
    if not geometry.is_valid:
        return None, "invalid_geometry"  # never silently repaired
    if geometry.geom_type == "MultiPolygon" and len(geometry.geoms) == 1:
        geometry = geometry.geoms[0]
    if geometry.geom_type not in KINDS[kind]:
        return None, "unsupported_geometry"
    height = parse_number(tags.get("height"), 500)
    levels = parse_number(tags.get("building:levels"), 121)
    source = "OSM height tag" if height is not None else "OSM building:levels tag" if levels is not None else None
    properties = {"id": identifier, "name": tags.get("name") or tags.get("name:fr") or tags.get("name:en"), "kind": kind,
                  "tags": tags, "height_m": height, "levels": levels, "height_source": source,
                  "observed_at": None, "source": "OpenStreetMap", "environmental_metrics": None}
    return {"type": "Feature", "id": identifier, "geometry": mapping(geometry), "properties": properties}, None


def read_layer(pbf: Path, layer: str, bbox):
    started = time.time()
    frame = pyogrio.read_dataframe(pbf, layer=layer, bbox=tuple(bbox), use_arrow=False)
    print(f"  read {layer}: {len(frame)} rows in {time.time() - started:.0f}s", flush=True)
    return frame


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def write_boundary(city: str, frame, pbf_meta: dict) -> Path:
    relation = str(RELATIONS[city])
    match = frame[(frame["osm_id"].astype(str) == relation)]
    if match.empty:
        raise ValueError(f"OSM relation {relation} not found in the extract")
    row = match.iloc[0]
    geometry = row.geometry
    lon, lat = CENTERS[city]
    if not geometry.is_valid or not geometry.covers(Point(lon, lat)):
        raise ValueError("Boundary relation geometry is invalid or does not contain the registered center")
    tags = tags_of(row.to_dict())
    name = tags.get("name:fr") or tags.get("name")
    area = abs(Geod(ellps="WGS84").geometry_area_perimeter(geometry)[0]) / 1e6
    collection = {"type": "FeatureCollection",
                  "features": [{"type": "Feature", "id": f"relation/{relation}", "geometry": mapping(geometry),
                                "properties": {"id": f"relation/{relation}", "name": name, "admin_level": tags.get("admin_level"),
                                               "osm_relation": int(relation), "tags": tags}}],
                  "metadata": {"name": name, "source": f"OpenStreetMap relation {relation} via Geofabrik extract",
                               "license": "ODbL-1.0", "attribution": "© OpenStreetMap contributors",
                               "boundary_type": "administrative", "admin_level": tags.get("admin_level"),
                               "crs": "EPSG:4326", "area_km2": round(area, 3), **pbf_meta,
                               "limitations": "OSM municipal (commune) boundary as mapped by contributors; not an official cadastral survey."}}
    path = DATA / "processed" / city / "geographic_features" / "boundary.geojson"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(collection, ensure_ascii=False))
    print(f"  boundary {city}: {name} admin_level={tags.get('admin_level')} area={area:.1f} km² bounds={tuple(round(v, 4) for v in geometry.bounds)}")
    return path


def main(pbf: Path, cities: list[str], snapshot_date: str):
    pbf = pbf.resolve()
    digest = sha256(pbf)
    pbf_meta = {"extract": pbf.name, "extract_provider": "Geofabrik GmbH (download.geofabrik.de)", "extract_sha256": digest,
                "osm_data_date": snapshot_date, "retrieved_at": datetime.datetime.fromtimestamp(pbf.stat().st_mtime, datetime.timezone.utc).isoformat()}
    region = [min(CENTERS[c][0] for c in cities) - 0.2, min(CENTERS[c][1] for c in cities) - 0.2,
              max(CENTERS[c][0] for c in cities) + 0.2, max(CENTERS[c][1] for c in cities) + 0.2]
    print("Reading boundaries…", flush=True)
    boundaries = read_layer(pbf, "multipolygons", region)
    boundaries = boundaries[boundaries["boundary"] == "administrative"]
    extents = {}
    for city in cities:
        path = write_boundary(city, boundaries, pbf_meta)
        w, s, e, n = shape(json.loads(path.read_text())["features"][0]["geometry"]).bounds
        extents[city] = [round(w - BUFFER, 5), round(s - BUFFER, 5), round(e + BUFFER, 5), round(n + BUFFER, 5)]
    union = [min(v[0] for v in extents.values()), min(v[1] for v in extents.values()),
             max(v[2] for v in extents.values()), max(v[3] for v in extents.values())]
    print(f"Reading thematic layers for {union}…", flush=True)
    frames = {layer: read_layer(pbf, layer, union) for layer in ("points", "lines", "multipolygons")}
    for city in cities:
        publish(city, frames, extents[city], pbf, pbf_meta)


def publish(city, frames, extent, pbf, pbf_meta):
    window = box(*extent)
    features, rejected, seen = [], Counter(), set()
    for layer, frame in frames.items():
        subset = frame.iloc[frame.sindex.query(window, predicate="intersects")]
        for row in subset.to_dict("records"):
            geometry = row.pop("geometry")
            feature, reason = to_feature(layer, row, geometry)
            if reason:
                rejected[reason] += 1
                continue
            if feature["id"] in seen:
                rejected["duplicate_id"] += 1
                continue
            seen.add(feature["id"])
            features.append(feature)
    geometries = [shape(f["geometry"]) for f in features]
    bbox = [min(g.bounds[0] for g in geometries), min(g.bounds[1] for g in geometries),
            max(g.bounds[2] for g in geometries), max(g.bounds[3] for g in geometries)]
    counts = Counter(f["properties"]["kind"] for f in features)
    snapshot = {"type": "FeatureCollection", "features": features, "metadata": {
        "snapshot_version": 1, "source": "OpenStreetMap contributors", "license": "ODbL-1.0", "attribution": "© OpenStreetMap contributors",
        "endpoint": "Geofabrik extract " + pbf.name, "query": "GDAL OSM driver: buildings, highways, landuse, natural~wood|water|scrub|grassland|wetland|heath, water, leisure parks/gardens/pitches, waterways, admin boundaries 8-10, amenity/tourism/historic POIs",
        "processing_requested_query": "bbox " + ",".join(map(str, extent)), "retrieved_at": pbf_meta["retrieved_at"],
        "osm_base_timestamp": pbf_meta["osm_data_date"], "sha256": pbf_meta["extract_sha256"],
        "raw_path": str(pbf.relative_to(DATA)), "crs": "EPSG:4326", "city": city, "bbox": bbox, "search_extent": extent,
        "processing_status": "validated_geometry", "feature_counts": dict(counts), "accepted_features": len(features),
        "rejected_elements": sum(rejected.values()), "rejection_reasons": dict(rejected),
        "extract_provider": pbf_meta["extract_provider"],
        "limitations": "Municipal boundary bbox + ~1 km buffer, not the boundary itself. Whole source ways/relations can extend beyond the extent. "
                       "OSM tags are not environmental observations; missing building heights are never inferred. Invalid OSM geometries are rejected, not repaired."}}
    validate_snapshot(snapshot, city, CENTERS[city])
    output = DATA / "processed" / city / "context.geojson"
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(".geojson.tmp")
    temporary.write_text(json.dumps(snapshot, separators=(",", ":"), ensure_ascii=False))
    temporary.replace(output)
    store = output.parent / "geographic_features" / "osm_features.sqlite"
    summary = build_store(snapshot, store)
    audit = {"kind": "acquisition-report", "city": city, "source": "OpenStreetMap (Geofabrik extract)", "status": "downloaded_and_processed",
             "downloaded": True, "processed": True, "raw_path": str(pbf), "processed_path": str(output), "store_path": str(store),
             "search_extent": extent, "feature_counts": dict(counts), "accepted_features": len(features), "rejection_reasons": dict(rejected),
             "store_summary": summary, **pbf_meta}
    (DATA / "catalogs" / f"osm-{city}-acquisition.json").write_text(json.dumps(audit, indent=2, ensure_ascii=False))
    print(json.dumps({"city": city, "features": len(features), "counts": dict(counts), "rejected": dict(rejected),
                      "geojson_mb": round(output.stat().st_size / 1e6, 1), "store_mb": round(store.stat().st_size / 1e6, 1)}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pbf", required=True, type=Path)
    parser.add_argument("--osm-data-date", default=None, help="Extract data date (default: from Geofabrik file name YYMMDD)")
    parser.add_argument("cities", nargs="+", choices=sorted(CENTERS))
    args = parser.parse_args()
    date = args.osm_data_date
    if not date:
        match = re.search(r"(\d{2})(\d{2})(\d{2})\.osm\.pbf$", args.pbf.name)
        date = f"20{match[1]}-{match[2]}-{match[3]}" if match else None
    main(args.pbf, args.cities, date)
