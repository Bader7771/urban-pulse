"""Download bounded OSM context snapshots; never infer environmental observations."""
import argparse, datetime, hashlib, json, logging, math, pathlib, shutil, sys, time, urllib.error, urllib.parse, urllib.request
from collections import Counter
from shapely.geometry import Polygon, LineString, Point, box, mapping, shape
from shapely.ops import polygonize_full, unary_union
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.app.osm_context import KINDS, validate_snapshot
CENTERS={"meknes":(-5.554,33.895),"fes":(-5.003,34.035)}
def convert(element):
    tags=element.get("tags",{})
    if element['type']=='node':
        if not any(key in tags for key in ('amenity','tourism','historic')):return None
        geometry=Point(element['lon'],element['lat'])
    elif element["type"]=="relation":
        outer=[];inner=[]
        for m in element.get("members",[]):
            if m.get('type')!='way' or m.get('role','') not in ('','outer','inner'):continue
            coords=[(p["lon"],p["lat"]) for p in m.get("geometry",[]) if "lon" in p]
            if len(coords)<2:return None
            if len(coords)>1: (inner if m.get("role")=="inner" else outer).append(LineString(coords))
        polygons,cuts,dangles,invalid=polygonize_full(unary_union(outer))
        if not all(part.is_empty for part in (cuts,dangles,invalid)):return None
        polygons=list(polygons.geoms)
        if not polygons:return None
        geometry=unary_union(polygons)
        hole_polygons,cuts,dangles,invalid=polygonize_full(unary_union(inner))
        if not all(part.is_empty for part in (cuts,dangles,invalid)):return None
        holes=list(hole_polygons.geoms)
        if holes:geometry=geometry.difference(unary_union(holes))
    else:
        coords=[(p["lon"],p["lat"]) for p in element.get("geometry",[]) if "lon" in p]
        if len(coords)<2:return None
        area=coords[0]==coords[-1] and tags.get('area')!='no' and any(k in tags for k in ["building","landuse","natural","leisure","amenity","tourism","historic"])
        geometry=Polygon(coords) if area and len(coords)>=4 else LineString(coords)
    if geometry.is_empty or not geometry.is_valid:return None
    west,south,east,north=geometry.bounds
    if not all(math.isfinite(v) for v in geometry.bounds) or not (-180<=west<=east<=180 and -90<=south<=north<=90):return None
    if element['type']=='node':kind='poi'
    elif "building" in tags:kind="building"
    elif tags.get("boundary")=="administrative":kind="boundary"
    elif "highway" in tags:kind="road"
    elif "waterway" in tags:kind="waterway"
    elif any(key in tags for key in ('amenity','tourism','historic')):kind='poi'
    else:kind="landcover"
    if geometry.geom_type not in KINDS[kind]:return None
    height=None
    try:
        value=tags.get("height","").strip()
        height=float(value.removesuffix(" m").removesuffix("m"))
        if not 0<height<500:height=None
    except ValueError:pass
    props={"id":f'{element["type"]}/{element["id"]}',"name":tags.get("name") or tags.get("name:en"),
           "kind":kind,"tags":tags,"height_m":height,"height_source":"OSM height tag" if height is not None else None,
           "observed_at":None,"source":"OpenStreetMap","environmental_metrics":None}
    return {"type":"Feature","id":props["id"],"geometry":mapping(geometry),"properties":props}
def main(city, input_path=None, refresh=False, query_file=None, endpoint_override=None):
    data_root=ROOT/"backend"/"data"
    output=data_root/"processed"/city/"context.geojson"
    legacy=data_root/f"{city}.geojson"
    if not refresh:
        for existing in (output,legacy):
            if existing.exists():
                current=json.loads(existing.read_text())
                validate_snapshot(current,city,CENTERS[city])
                print(json.dumps({"status":"existing_snapshot_reused","city":city,"path":str(existing),"features":len(current["features"])}))
                return existing
    lon,lat=CENTERS[city];d=.035
    bbox=f"{lat-d},{lon-d},{lat+d},{lon+d}"
    query=f'''[out:json][timeout:120];(
way["building"]({bbox});
way["highway"]({bbox});
way["landuse"]({bbox});
way["natural"~"wood|water|scrub|grassland"]({bbox});
way["waterway"]({bbox});
way["leisure"~"park|garden"]({bbox});
relation["boundary"="administrative"]({bbox});
relation["building"]({bbox});
relation["landuse"]({bbox});
relation["natural"~"wood|water|scrub|grassland"]({bbox});
relation["leisure"~"park|garden"]({bbox});
relation["waterway"]({bbox});
node["amenity"]({bbox});
node["tourism"]({bbox});
node["historic"]({bbox});
);out tags geom;'''
    endpoints=[endpoint_override] if endpoint_override else ["https://overpass-api.de/api/interpreter","https://overpass.private.coffee/api/interpreter"]
    attempts=[];raw=None;data=None
    for endpoint in (["local Overpass JSON"] if input_path else endpoints):
        started=datetime.datetime.now(datetime.timezone.utc).isoformat()
        try:
            if input_path:
                raw=pathlib.Path(input_path).read_bytes()
                actual_query=pathlib.Path(query_file).read_text() if query_file else None
            else:
                actual_query=query
                request=urllib.request.Request(endpoint,data=urllib.parse.urlencode({"data":query}).encode(),headers={"User-Agent":"UrbanPulse-AI local research OSM snapshot/0.3"})
                with urllib.request.urlopen(request,timeout=160) as response:raw=response.read(100_000_001)
                if len(raw)>100_000_000:raise ValueError("OSM response exceeds the bounded snapshot size limit")
            data=json.loads(raw)
            if not isinstance(data,dict):raise ValueError('Overpass response must be an object')
            if data.get("remark"):raise ValueError(data["remark"])
            if not isinstance(data.get("elements"),list) or not data["elements"]:raise ValueError("No OSM elements returned")
            attempts.append({"endpoint":endpoint,"started_at":started,"status":"received"})
            break
        except Exception as exc:
            attempts.append({"endpoint":endpoint,"started_at":started,"status":"failed","error":str(exc)})
            logging.warning("OSM acquisition failed for %s at %s: %s",city,endpoint,exc)
            # No retry loop. Respect a rate/busy response before trying a different server.
            if isinstance(exc,urllib.error.HTTPError) and exc.code in (429,503,504):
                try:delay=min(30,max(5,int(exc.headers.get("Retry-After","5"))))
                except ValueError:delay=5
                time.sleep(delay)
            raw=None;data=None
    audit_dir=data_root/"catalogs";audit_dir.mkdir(parents=True,exist_ok=True)
    audit={"kind":"acquisition-attempt-report","city":city,"source":"OpenStreetMap","query":query,"search_extent":[lon-d,lat-d,lon+d,lat+d],
           "attempts":attempts,"downloaded":False,"processed":False,"acquired_at":None}
    audit_path=audit_dir/f"osm-{city}-acquisition.json"
    if data is None:
        audit["status"]="failed";audit_path.write_text(json.dumps(audit,indent=2))
        raise RuntimeError("OSM download failed; no geometry was generated. See "+str(audit_path))
    retrieved=datetime.datetime.now(datetime.timezone.utc).isoformat()
    digest=hashlib.sha256(raw).hexdigest()
    raw_dir=data_root/"raw"/"osm"/city;raw_dir.mkdir(parents=True,exist_ok=True)
    raw_path=raw_dir/f"overpass-{digest}.json"
    if not raw_path.exists():raw_path.write_bytes(raw)
    request_meta={"endpoint":endpoint,"retrieved_at":retrieved,"query":actual_query,"processing_requested_query":query,
                  "search_extent":[lon-d,lat-d,lon+d,lat+d],"license":"ODbL-1.0","attribution":"© OpenStreetMap contributors","sha256":digest}
    raw_path.with_suffix('.metadata.json').write_text(json.dumps(request_meta,indent=2))
    features=[];rejected=0
    window=box(lon-d,lat-d,lon+d,lat+d);seen=set()
    for element in data["elements"]:
        try:feature=convert(element)
        except (ValueError,KeyError,TypeError):feature=None
        if feature and feature['id'] not in seen and shape(feature['geometry']).intersects(window):
            seen.add(feature['id']);features.append(feature)
        else:rejected+=1
    if not features:
        audit.update(status="raw_downloaded_processing_failed",downloaded=True,raw_path=str(raw_path),error="No valid geometries")
        audit_path.write_text(json.dumps(audit,indent=2));raise ValueError("Raw OSM retained but no valid geometries could be published")
    geometries=[shape(feature['geometry']) for feature in features]
    extent=[min(g.bounds[0] for g in geometries),min(g.bounds[1] for g in geometries),max(g.bounds[2] for g in geometries),max(g.bounds[3] for g in geometries)]
    report={"type":"FeatureCollection","features":features,"metadata":{
        "snapshot_version":1,
        "source":"OpenStreetMap contributors","license":"ODbL-1.0","attribution":"© OpenStreetMap contributors",
        "endpoint":endpoint,"query":actual_query,"processing_requested_query":query,"retrieved_at":retrieved,
        "osm_base_timestamp":data.get("osm3s",{}).get("timestamp_osm_base"),"sha256":digest,"raw_path":str(raw_path.relative_to(data_root)),
        "crs":"EPSG:4326","city":city,"bbox":extent,"search_extent":[lon-d,lat-d,lon+d,lat+d],"processing_status":"validated_geometry",
        "feature_counts":dict(Counter(f['properties']['kind'] for f in features)),
        "accepted_features":len(features),"rejected_elements":rejected,
        "limitations":"Bounded OSM query extent, not a municipal boundary. Whole source ways/relations can extend beyond the query. OSM tags are not environmental observations; missing heights are never inferred."}}
    try:validate_snapshot(report,city,CENTERS[city])
    except (ValueError,KeyError,TypeError) as exc:
        audit.update(status='raw_downloaded_processing_failed',downloaded=True,raw_path=str(raw_path),error=str(exc))
        audit_path.write_text(json.dumps(audit,indent=2));raise
    output.parent.mkdir(parents=True,exist_ok=True)
    if output.exists():
        archive=output.parent/"snapshots";archive.mkdir(exist_ok=True)
        timestamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        shutil.copy2(output,archive/f"context-{timestamp}.geojson")
    temporary=output.with_suffix('.geojson.tmp');temporary.write_text(json.dumps(report,separators=(",",":"),ensure_ascii=False));temporary.replace(output)
    audit.update(status="downloaded_and_processed",downloaded=True,processed=True,raw_path=str(raw_path),processed_path=str(output),retrieved_at=retrieved,sha256=digest,feature_count=len(features))
    audit_path.write_text(json.dumps(audit,indent=2))
    print(json.dumps(audit,indent=2));return output

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("city",choices=CENTERS)
    parser.add_argument("--input",help="Offline raw Overpass JSON export");parser.add_argument("--query-file",help="Actual query used for the offline export (otherwise recorded unknown)")
    parser.add_argument("--refresh",action="store_true",help="Explicitly refresh; archive any prior processed snapshot")
    parser.add_argument('--endpoint',help='Alternative Overpass interpreter URL; used instead of default providers')
    args=parser.parse_args()
    if args.endpoint and (urllib.parse.urlsplit(args.endpoint).scheme not in ('http','https') or not urllib.parse.urlsplit(args.endpoint).hostname):parser.error('--endpoint must be an HTTP(S) interpreter URL')
    try:main(args.city,args.input,args.refresh,args.query_file,args.endpoint)
    except (OSError,ValueError,RuntimeError) as exc:parser.exit(1,str(exc)+"\n")
