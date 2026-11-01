"""Validation shared by OSM acquisition and the geographic snapshot reader."""
import math
from collections import Counter

from shapely.geometry import box, shape

KINDS = {
    'building': {'Polygon', 'MultiPolygon'},
    'road': {'LineString', 'MultiLineString'},
    'landcover': {'Polygon', 'MultiPolygon'},
    'waterway': {'LineString', 'MultiLineString', 'Polygon', 'MultiPolygon'},
    'boundary': {'LineString', 'MultiLineString', 'Polygon', 'MultiPolygon'},
    'poi': {'Point', 'MultiPoint', 'Polygon', 'MultiPolygon'},
}


def validate_snapshot(data, city, center=None):
    if not isinstance(data, dict) or data.get('type') != 'FeatureCollection':
        raise ValueError('OSM snapshot must be a FeatureCollection')
    features, metadata = data.get('features'), data.get('metadata')
    if not isinstance(features, list) or not features:
        raise ValueError('OSM snapshot has no features; incomplete imports cannot be published')
    if not isinstance(metadata, dict) or metadata.get('city') != city:
        raise ValueError('Snapshot city does not match the selected study area')
    if metadata.get('crs') != 'EPSG:4326' or not metadata.get('source'):
        raise ValueError('OSM snapshot must declare its WGS84 CRS and source')
    if data.get('crs') and (not isinstance(data['crs'],dict) or not isinstance(data['crs'].get('properties'),dict) or data['crs']['properties'].get('name') not in ('EPSG:4326', 'urn:ogc:def:crs:OGC:1.3:CRS84')):
        raise ValueError('OSM snapshot coordinates must be WGS84')
    identifiers, counts, geometries = set(), Counter(), []
    for feature in features:
        if not isinstance(feature, dict) or feature.get('type') != 'Feature':
            raise ValueError('Invalid OSM GeoJSON feature')
        properties = feature.get('properties')
        if not isinstance(properties, dict) or properties.get('kind') not in KINDS:
            raise ValueError('OSM feature has no supported kind')
        identifier = properties.get('id')
        if not isinstance(identifier, (str, int)) or isinstance(identifier, bool) or feature.get('id', identifier) != identifier or identifier in identifiers:
            raise ValueError('OSM feature IDs must be unique and consistent')
        identifiers.add(identifier)
        geometry = shape(feature['geometry'])
        if geometry.geom_type not in KINDS[properties['kind']] or geometry.is_empty or not geometry.is_valid:
            raise ValueError('Invalid or unsupported OSM feature geometry')
        w,s,e,n = geometry.bounds
        if not all(math.isfinite(v) for v in geometry.bounds) or not (-180<=w<=e<=180 and -90<=s<=n<=90):
            raise ValueError('OSM coordinates outside WGS84')
        geometries.append(geometry); counts[properties['kind']] += 1
    if center:
        lon,lat = center
        window = box(lon-.035, lat-.035, lon+.035, lat+.035)
        if not any(geometry.intersects(window) for geometry in geometries):
            raise ValueError('OSM geometry does not overlap the selected study area')
    extent = [min(g.bounds[0] for g in geometries), min(g.bounds[1] for g in geometries), max(g.bounds[2] for g in geometries), max(g.bounds[3] for g in geometries)]
    if metadata.get('snapshot_version') == 1:
        required = ('license','attribution','sha256','raw_path','retrieved_at','search_extent')
        if any(not metadata.get(key) for key in required):
            raise ValueError('OSM snapshot provenance is incomplete')
        if metadata.get('bbox') != extent or metadata.get('accepted_features') != len(features) or metadata.get('feature_counts') != dict(counts):
            raise ValueError('OSM snapshot extent or feature count disagrees with its geometry')
    return {'feature_count':len(features), 'feature_counts':dict(counts), 'bbox':extent}
