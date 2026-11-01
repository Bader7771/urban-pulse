"""Real geographic context and explicitly synthetic map experiments."""
import datetime, json, logging, math, os, pathlib, struct, zlib
from functools import lru_cache
from collections import Counter
import numpy as np
from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import JSONResponse
from shapely.geometry import box, shape
from shapely.strtree import STRtree

def validate_features(data):
    """Reject invalid/non-WGS84 geometry instead of silently moving or repairing it."""
    if not isinstance(data,dict) or data.get("type") != "FeatureCollection" or not isinstance(data.get('features'),list):raise ValueError("FeatureCollection required")
    crs=data.get("crs")
    if crs and (not isinstance(crs,dict) or not isinstance(crs.get('properties'),dict) or crs['properties'].get("name") not in ("EPSG:4326","urn:ogc:def:crs:OGC:1.3:CRS84")):
        raise ValueError("Reproject to RFC 7946 WGS84 before connecting")
    for feature in data["features"]:
        if not isinstance(feature,dict) or not isinstance(feature.get('geometry'),dict):raise ValueError('Feature geometry must be an object')
        geometry=shape(feature["geometry"])
        if geometry.is_empty or not geometry.is_valid:raise ValueError("Invalid geometry")
        west,south,east,north=geometry.bounds
        if not all(math.isfinite(v) for v in geometry.bounds) or not (-180<=west<=east<=180 and -90<=south<=north<=90):raise ValueError("Coordinates outside WGS84")
    return data

from .analytics import CITIES, YEARS, demo, risk
from .study_areas import study_areas, public_area
from .catalog_metadata import public_dataset, metadata_errors, declared_status, raster_access_errors, prediction_errors
from .osm_context import validate_snapshot
from .palettes import THERMAL_COLORS
logger=logging.getLogger(__name__)
router=APIRouter(prefix="/api/geo",tags=["Geographic workspace"])
DATA_DIR=pathlib.Path(__file__).resolve().parents[1]/"data"
@lru_cache(maxsize=8)
def snapshot(path,mtime,size):
    data=validate_features(json.loads(pathlib.Path(path).read_text()))
    geometries=[shape(f["geometry"]) for f in data["features"]]
    return data,STRtree(geometries)
def load(city):
    area=study_areas().get(city)
    if not area:raise HTTPException(404,"Unknown study area")
    preferred=DATA_DIR/"processed"/city/"context.geojson"
    path=pathlib.Path(area.get("context_path") or (preferred if preferred.exists() else DATA_DIR/f"{city}.geojson"))
    if not path.exists():
        return None,None
    try:
        stat=path.stat()
        data,index=snapshot(str(path),stat.st_mtime_ns,stat.st_size)
        # Validate once per version/city without mutating the source metadata.
        validate_context(str(path),stat.st_mtime_ns,stat.st_size,city,tuple(area['center']))
        return data,index
    except OSError as exc:
        logger.exception("Geographic snapshot could not be read for %s",city)
        raise HTTPException(503,"Geographic snapshot could not be read") from exc
    except (ValueError,KeyError,TypeError) as exc:raise HTTPException(422,"Invalid geographic snapshot: "+str(exc))
@lru_cache(maxsize=8)
def validate_context(path,mtime,size,city,center):
    data,_=snapshot(path,mtime,size)
    return validate_snapshot(data,city,center)
@router.get("/context")
def context(city:str="meknes",bbox:str|None=None,zoom:float=Query(14,ge=0,le=24),limit:int=Query(3500,ge=1,le=6000)):
    bounds=None
    if bbox:
        try:
            bounds=[float(x) for x in bbox.split(",")]
            if len(bounds)!=4 or not all(math.isfinite(x) for x in bounds) or not (-180<=bounds[0]<bounds[2]<=180 and -90<=bounds[1]<bounds[3]<=90):raise ValueError()
        except ValueError:raise HTTPException(422,"bbox must be west,south,east,north in WGS84")
    data,index=load(city)
    if data is None:
        logger.warning("OSM context unavailable for study area %s: no snapshot connected",city)
        return JSONResponse(status_code=503,content={"type":"FeatureCollection","features":[],
            "detail":"No local OpenStreetMap snapshot is connected for "+city+". Import genuine OSM data; the external basemap remains independent.",
            "metadata":{"status":"unavailable","source":"OpenStreetMap","city":city,"reason":"snapshot_missing","limitations":"Run scripts/ingest_osm.py for this city; basemap remains available."}})
    indices=index.query(box(*bounds),predicate="intersects") if bounds else range(len(data["features"]))
    features=[data["features"][int(i)] for i in indices]
    if zoom<13:features=[f for f in features if f["properties"]["kind"]!="building"]
    priorities={"boundary":0,"landcover":1,"waterway":2,"road":2,"poi":3,"building":4}
    features.sort(key=lambda f:(priorities.get(f["properties"]["kind"],4),str(f["properties"]["id"])))
    return {"type":"FeatureCollection","features":features[:limit],"metadata":{**data["metadata"],"status":"available","returned":min(len(features),limit),"matched":len(features),"truncated":len(features)>limit,"viewport_feature_counts":dict(Counter(f["properties"]["kind"] for f in features[:limit])),"query_bbox":bounds}}
@router.get("/search")
def search(city:str="meknes",q:str=Query("",max_length=100),scope:str=Query("local",pattern="^(local|places)$")):
    if scope=="places":
        from .geocoding import search_places
        return search_places(q)
    data,_=load(city)
    if not data or len(q.strip())<2:return []
    return [{"id":f.get("id",f["properties"]["id"]),"name":f["properties"]["name"],"center":list(shape(f["geometry"]).representative_point().coords)[0],"kind":f["properties"]["kind"]} for f in data["features"] if q.casefold() in (f["properties"].get("name") or "").casefold()][:12]
THEMES={
 "lst":{"label":"Surface temperature","unit":"°C","range":[20,40],"colors":THERMAL_COLORS},
 "ndvi":{"label":"Vegetation / NDVI","unit":"NDVI","range":[0,1],"colors":["#e5eac3","#87c47f","#279966","#08634c"]},
 "ndbi":{"label":"Built-up index","unit":"NDBI","range":[0,1],"colors":["#e6def3","#a995cc","#7152a3","#402866"]},
 "risk":{"label":"Environmental vulnerability","unit":"/100","range":[0,100],"colors":["#57b59a","#e6ce70","#e5944a","#ce5159"]},
 "population":{"label":"Population","unit":"synthetic indicator","range":[0,10000],"colors":["#dae9ef","#88c1d3","#337da9","#19395c"]},
 "clusters":{"label":"Urban clusters","unit":"class","range":[0,1],"colors":["#8ca8b6","#a6bba2","#b4a4bd"]},
 "predictions":{"label":"Predictions","unit":"Dataset units","range":[0,1],"colors":["#c2cde0","#7a87b2","#554c7e"]},
 "anomaly":{"label":"Detected anomalies","unit":"Isolation Forest decision score","range":[-0.2,0.2],"colors":["#de7770","#f3cb91"]}}
def external_layers():
    preferred=DATA_DIR/"catalogs"/"environmental.json"
    legacy=DATA_DIR/"environmental-catalog.json"
    path=os.getenv("MAP_DATA_CATALOG") or (str(preferred) if preferred.exists() else str(legacy) if legacy.exists() else None)
    if not path:return {}
    try:
        content=json.loads(pathlib.Path(path).read_text())
        if not isinstance(content,dict) or not isinstance(content.get("layers",{}),dict):raise ValueError("layers must be an object")
        for area,entries in content.get("layers",{}).items():
            if not isinstance(entries,dict):raise ValueError(f"{area}: layer entries must be an object")
            for theme,entry in entries.items():
                if not isinstance(entry,dict) or not isinstance(entry.get("periods",{}),dict):raise ValueError(f"{area}/{theme}: periods must be an object")
        return content.get("layers",{})
    except (OSError,ValueError) as exc:
        logger.exception("Environmental catalog load failed")
        raise HTTPException(503,"Environmental catalog could not be read: "+str(exc))
@router.get("/catalog")
def catalog(city:str="meknes"):
    area=study_areas().get(city)
    geographic_error=None
    try:data,_=load(city) if area else (None,None)
    except HTTPException as exc:
        if exc.status_code not in (422,503):raise
        data=None
        geographic_error={"status":"unavailable","city":city,"reason":"snapshot_invalid" if exc.status_code==422 else "snapshot_unreadable","detail":exc.detail}
    layers=external_layers() if area else {}
    result=[]
    for key,theme in THEMES.items():
        raw=layers.get(city,{}).get(key)
        periods={str(y):public_dataset(d,y) for y,d in raw.get("periods",{}).items()} if isinstance(raw,dict) else {}
        ready=any(d["status"] in ("observed","derived","predicted") for d in periods.values())
        result.append({"id":key,**theme,"dataset":{"periods":periods} if periods else None,"status":"connected" if ready else "unavailable"})
    return {"study_area":public_area(area,True) if area else None,"geography":{**data["metadata"],"status":"available"} if data else geographic_error or {"status":"unavailable","reason":"snapshot_missing" if area else "study_area_unregistered","city":city},"layers":result,
        "demo_years":YEARS if city in CITIES else [],"demo_notice":"Deterministic spatial simulation, not satellite observations. Experimental support is not an administrative boundary.",
        "terrain":{"url":os.getenv("TERRAIN_TILEJSON_URL"),"encoding":os.getenv("TERRAIN_ENCODING","mapbox"),"attribution":os.getenv("TERRAIN_ATTRIBUTION","Configured DEM provider")},
        "satellite":{"tiles":os.getenv("SATELLITE_TILES_URL"),"attribution":os.getenv("SATELLITE_ATTRIBUTION","")}}

def demo_frame(city,year,weights):
    if city not in CITIES or year not in YEARS:raise HTTPException(422,"Unsupported demonstration city or year")
    df=demo(city);df=df[df.year==year].copy()
    df["risk"]=risk(df,weights)
    return df
@router.get("/demo/anomalies")
def anomalies(city:str="meknes",year:int=2025):
    from sklearn.ensemble import IsolationForest
    df=demo_frame(city,year,[.35,.3,.2,.15])
    model=IsolationForest(random_state=42,contamination=.08).fit(df[["lst","ndvi","ndbi"]])
    df["anomaly_score"]=model.decision_function(df[["lst","ndvi","ndbi"]])
    return {"type":"FeatureCollection","features":[{"type":"Feature","geometry":{"type":"Point","coordinates":[r["lon"],r["lat"]]},"properties":{**r,"source":"Synthetic demonstration","kind":"demo-anomaly","observed_at":None}} for r in df[df.anomaly_score<0].to_dict("records")]}
def png(pixels):
    h,w,_=pixels.shape
    def chunk(kind,data):return struct.pack("!I",len(data))+kind+data+struct.pack("!I",zlib.crc32(kind+data)&0xffffffff)
    raw=b"".join(b"\x00"+row.tobytes() for row in pixels)
    return b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack("!2I5B",w,h,8,6,0,0,0))+chunk(b"IDAT",zlib.compress(raw))+chunk(b"IEND",b"")
def demo_weights(weights):
    try:
        values=tuple(float(x) for x in weights.split(','))
        if len(values)!=4 or not all(math.isfinite(x) and x>=0 for x in values) or sum(values)<=0:raise ValueError()
        return values
    except ValueError:raise HTTPException(422,'Provide four finite, nonnegative weights with a positive sum')

@lru_cache(maxsize=16)
def demo_surface(city,year,theme,weights):
    """A controlled synthetic field, linear only inside its sample convex hull."""
    from scipy.interpolate import LinearNDInterpolator
    if theme not in ('lst','ndvi','ndbi','risk','population'):raise HTTPException(404,'No demonstration raster for this theme')
    df=demo_frame(city,year,weights)
    lon,lat=CITIES[city]; west,east=lon-.052,lon+.052;south,north=lat-.04,lat+.04
    merc=lambda y:np.log(np.tan(np.pi/4+np.radians(y)/2))
    # Image corners are outer pixel edges; evaluate at Web Mercator pixel centers.
    ys=np.degrees(2*np.arctan(np.exp(merc(north)-(np.arange(192)+.5)/192*(merc(north)-merc(south))))-np.pi/2)
    xs=west+(np.arange(256)+.5)/256*(east-west)
    X,Y=np.meshgrid(xs,ys)
    points=np.column_stack((np.radians(df.lon.to_numpy()),merc(df.lat.to_numpy())))
    interpolate=LinearNDInterpolator(points,df[theme].to_numpy(),fill_value=np.nan)
    values=interpolate(np.radians(X),merc(Y))
    lo,hi=float(df[theme].min()),float(df[theme].max())
    limits=[lo,hi] if lo<hi else [lo-.5,hi+.5]
    metadata={"status":"synthetic","origin":"Deterministic synthetic laboratory","acquired_at":None,"year":year,
              "unit":THEMES[theme]['unit'],"range":limits,"data_range":[lo,hi],"colors":THEMES[theme]['colors'],
              "sample_count":len(df),"display_grid":[256,192],"bounds":[west,south,east,north],
              "method":"Piecewise-linear interpolation in Web Mercator, bounded by the synthetic sample convex hull; no extrapolation",
              "display_range_method":"Synthetic sample minimum/maximum; not an observed temperature range",
              "notice":"SYNTHETIC DEMONSTRATION — NOT SATELLITE OBSERVATIONS"}
    return values,metadata

@lru_cache(maxsize=64)
def rendered_demo(city,year,theme,weights,display_range=None):
    from .raster_tiles import colorize,encode_png
    values,metadata=demo_surface(city,year,theme,weights)
    return encode_png(colorize(values,display_range or metadata['range'],metadata['colors']))

@router.get('/demo/metadata')
def demo_metadata(theme:str='lst',city:str='meknes',year:int=2025,weights:str='.35,.3,.2,.15'):
    return demo_surface(city,year,theme,demo_weights(weights))[1]

@router.get('/demo/sample')
def demo_sample(theme:str='lst',city:str='meknes',year:int=2025,weights:str='.35,.3,.2,.15',lon:float=Query(...,ge=-180,le=180),lat:float=Query(...,ge=-90,le=90)):
    values,metadata=demo_surface(city,year,theme,demo_weights(weights))
    west,south,east,north=metadata['bounds'];value=None
    if west<=lon<east and south<lat<=north:
        merc=lambda y:math.log(math.tan(math.pi/4+math.radians(y)/2))
        row=min(values.shape[0]-1,int((merc(north)-merc(lat))/(merc(north)-merc(south))*values.shape[0]))
        col=min(values.shape[1]-1,int((lon-west)/(east-west)*values.shape[1]))
        if np.isfinite(values[row,col]):value=float(values[row,col])
    return {**metadata,'value':value,'reason':None if value is not None else 'Outside the synthetic sample footprint',
            'sampling_method':'Nearest displayed synthetic grid cell; not a satellite pixel'}
@router.get("/demo/raster/{theme}.png")
def raster(theme:str,city:str="meknes",year:int=2025,weights:str=".35,.3,.2,.15",display_min:float|None=None,display_max:float|None=None):
    if theme not in ("lst","ndvi","ndbi","risk","population"):raise HTTPException(404,"No demonstration raster for this theme")
    w=demo_weights(weights)
    limits=None
    if display_min is not None or display_max is not None:
        if display_min is None or display_max is None or not math.isfinite(display_min) or not math.isfinite(display_max) or display_min>=display_max:raise HTTPException(422,'Display scale requires two finite increasing bounds')
        limits=(display_min,display_max)
    return Response(rendered_demo(city,year,theme,w,limits),media_type="image/png",headers={"Cache-Control":"public, max-age=3600","X-Data-Provenance":"synthetic-interpolated-demo"})


def period_dataset(city, theme, year):
    if city not in study_areas() or theme not in THEMES:raise HTTPException(404,"Unknown study area or theme")
    dataset=external_layers().get(city,{}).get(theme,{}).get("periods",{}).get(str(year))
    if not dataset:raise HTTPException(404,"No dataset for this acquisition")
    if declared_status(dataset)=="synthetic":
        raise HTTPException(422,"Synthetic test fixtures cannot be served as observations")
    if dataset.get("processing_state") in ("failed","error"):raise HTTPException(409,"The registered dataset has a processing error")
    errors=metadata_errors(dataset,year)+prediction_errors(dataset)
    if not errors:errors.extend(raster_access_errors(dataset)[0])
    if errors:raise HTTPException(422,"; ".join(errors))
    return dataset

@lru_cache(maxsize=16)
def analytical_snapshot(path, mtime):
    data=validate_features(json.loads(pathlib.Path(path).read_text()))
    return data,STRtree([shape(f["geometry"]) for f in data["features"]])

@router.get("/features")
def analytical_features(city:str="meknes",theme:str="risk",year:int=2025,bbox:str=Query(...),limit:int=Query(2500,ge=1,le=5000)):
    dataset=period_dataset(city,theme,year)
    if dataset.get("type")!="geojson" or not dataset.get("path"):raise HTTPException(422,"A local GeoJSON dataset is required")
    try:
        b=[float(v) for v in bbox.split(",")]
        if len(b)!=4 or not all(math.isfinite(v) for v in b) or not(-180<=b[0]<b[2]<=180 and -90<=b[1]<b[3]<=90):raise ValueError("Invalid WGS84 bbox")
        path=pathlib.Path(dataset["path"])
        data,index=analytical_snapshot(str(path),path.stat().st_mtime_ns)
        matches=sorted(int(i) for i in index.query(box(*b),predicate="intersects"))
        return {"type":"FeatureCollection","features":[data["features"][i] for i in matches[:limit]],"metadata":{"origin":dataset["origin"],"acquired_at":dataset.get("acquired_at"),"reference_year":dataset.get("reference_year"),"temporal_type":dataset.get("temporal_type"),"matched":len(matches),"truncated":len(matches)>limit}}
    except (OSError,ValueError,KeyError,TypeError) as exc:raise HTTPException(422,"Invalid analytical dataset: "+str(exc))

@router.get("/sample")
def sample(city:str="meknes",theme:str="lst",year:int=2025,lon:float=Query(...,ge=-180,le=180),lat:float=Query(...,ge=-90,le=90)):
    dataset=period_dataset(city,theme,year)
    if not dataset.get("sample_path"):return {"value":None,"reason":"No raster sampling source configured"}
    try:
        import rasterio
        from rasterio.warp import transform
    except ImportError:raise HTTPException(503,"Raster sampling requires rasterio; install backend/requirements.txt")
    try:
        with rasterio.open(dataset["sample_path"]) as src:
            if not src.crs:raise ValueError("Raster CRS required")
            xs,ys=transform("EPSG:4326",src.crs,[lon],[lat]);x,y=xs[0],ys[0]
            value=None
            if src.bounds.left<=x<src.bounds.right and src.bounds.bottom<y<=src.bounds.top:
                raw=next(src.sample([(x,y)],indexes=dataset.get("band",1),masked=True))[0]
                if not np.ma.is_masked(raw) and np.isfinite(raw):
                    scaled=float(raw)*dataset.get("scale",1)+dataset.get("offset",0)
                    if math.isfinite(scaled):value=scaled
            return {"value":value,"unit":dataset.get("unit"),"origin":dataset["origin"],"acquired_at":dataset.get("acquired_at"),"reference_year":dataset.get("reference_year"),"temporal_type":dataset.get("temporal_type"),"crs":str(src.crs),"product_id":dataset.get("product_id"),"satellite":dataset.get("satellite"),"processing_version":dataset.get("processing_version"),"resolution":list(src.res),"data_kind":dataset.get("data_kind"),"reason":None if value is not None else "Outside coverage or masked/nodata pixel"}
    except (OSError,ValueError,rasterio.errors.RasterioError) as exc:raise HTTPException(422,"Raster sampling failed: "+str(exc))


@router.get("/tiles/{theme}/{year}/{z}/{x}/{y}.png")
def local_raster_tile(theme:str,year:int,z:int,x:int,y:int,city:str="meknes",display_min:float|None=None,display_max:float|None=None):
    """Only serve files explicitly registered by local catalog configuration."""
    from .raster_tiles import render_tile, tile_bounds
    dataset=period_dataset(city,theme,year)
    if dataset.get("type")!="raster" or not dataset.get("sample_path"):
        raise HTTPException(422,"A catalogued local raster is required")
    try:
        tile_bounds(z,x,y)
        path=pathlib.Path(dataset["sample_path"])
        stat=path.stat()
        limits=dataset["range"]
        if display_min is not None or display_max is not None:
            if display_min is None or display_max is None or not math.isfinite(display_min) or not math.isfinite(display_max) or display_min>=display_max:
                raise ValueError("Display scale requires two finite increasing bounds")
            limits=[display_min,display_max]
        pixels=render_tile(str(path),stat.st_mtime_ns,stat.st_size,z,x,y,
                           tuple(limits),tuple(dataset["colors"]),dataset.get("band",1),dataset.get("scale",1),dataset.get("offset",0))
        # Revalidate on every request; the process cache is keyed by source mtime/size.
        return Response(pixels,media_type="image/png",headers={"Cache-Control":"no-cache","X-Data-Provenance":dataset.get("data_kind","configured-dataset")})
    except RuntimeError as exc:raise HTTPException(503,str(exc))
    except (OSError,ValueError,KeyError,TypeError) as exc:raise HTTPException(422,"Raster tile unavailable: "+str(exc))

