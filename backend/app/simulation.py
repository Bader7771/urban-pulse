"""Reproducible laboratory grid. These cells are simulated, never measurements."""
from functools import lru_cache
import math
import numpy as np
from fastapi import APIRouter, HTTPException, Query, Response
from .analytics import CITIES, YEARS
from .palettes import THERMAL_COLORS
from .raster_tiles import tile_bounds, colorize, encode_png

router = APIRouter(prefix='/api/geo/lab', tags=['Synthetic laboratory'])
NOTICE = 'SYNTHETIC DEMONSTRATION — NOT SATELLITE OBSERVATIONS'
SIZE = 384
COLORS = {'lst': THERMAL_COLORS, 'ndvi': ['#e8e5ca','#a8cba1','#4b9b79','#1d6253'], 'ndbi': ['#e4e4ef','#b5a7ce','#80689f','#4e376d'], 'population': ['#e0edf0','#9bc3ce','#4a8da7','#27526e'], 'risk': ['#5cae9e','#c6d29a','#e6b672','#bd5555']}
UNITS = {'lst':'°C','ndvi':'NDVI','ndbi':'NDBI','population':'synthetic indicator','risk':'/100'}

def parameters(temperature:float=Query(0,ge=-5,le=10), vegetation_deficit:float=Query(.35,ge=0,le=1), built_up:float=Query(.55,ge=0,le=1), variability:float=Query(.5,ge=0,le=1), hotspots:int=Query(4,ge=1,le=8), seed:int=Query(42,ge=0,le=9999)):
    return (temperature,vegetation_deficit,built_up,variability,hotspots,seed)

# FastAPI dependencies keep the same validated parameters on every lab endpoint.
from fastapi import Depends

@lru_cache(maxsize=4)
def morphology(city, bounds):
    """Real drivers on the lab grid: OSM building cover, OSM green/water cover, municipal support.

    These are observed *mapped* geometries used only as spatial structure for the synthetic
    scenario. Returns (built, green, water, support, source_note)."""
    import json as _json
    from pathlib import Path as _Path
    from rasterio.features import rasterize
    from rasterio.transform import from_bounds
    from rasterio.warp import transform_geom
    from scipy import ndimage
    data_dir = _Path(__file__).resolve().parents[1] / 'data' / 'processed' / city / 'geographic_features'
    fine = SIZE * 4
    transform = from_bounds(*bounds, fine, fine)
    def cover(geometries):
        if not geometries: return np.zeros((SIZE, SIZE))
        raster = rasterize(((g, 1) for g in geometries), out_shape=(fine, fine), transform=transform, fill=0, dtype='uint8')
        return raster.reshape(SIZE, 4, SIZE, 4).mean(axis=(1, 3))
    boundary_file = data_dir / 'boundary.geojson'; store_file = data_dir / 'osm_features.sqlite'
    if not boundary_file.exists() or not store_file.exists():
        axis = (np.arange(SIZE)+.5)/SIZE*2-1; X, Y = np.meshgrid(axis, -axis)
        support = (X/.94)**2+(Y/.86)**2 < 1+.10*np.sin(5*np.arctan2(Y, X))
        return np.zeros((SIZE, SIZE)), np.zeros((SIZE, SIZE)), np.zeros((SIZE, SIZE)), support, 'No OSM snapshot: abstract elliptical support'
    boundary = transform_geom('EPSG:4326', 'EPSG:3857', _json.loads(boundary_file.read_text())['features'][0]['geometry'])
    support = cover([boundary]) >= .5
    from .feature_store import open_store
    store = open_store(str(store_file), store_file.stat().st_mtime_ns)
    from rasterio.warp import transform_bounds
    lon_bounds = transform_bounds('EPSG:3857', 'EPSG:4326', *bounds)
    buildings, green, water = [], [], []
    for _, _, kind, category, _, geometry, _ in store._rows(lon_bounds, ('building', 'landcover', 'waterway'), None, order=False):
        geom = transform_geom('EPSG:4326', 'EPSG:3857', _json.loads(geometry))
        if geom['type'] not in ('Polygon', 'MultiPolygon'): continue
        (buildings if kind == 'building' else green if category in ('park', 'green') else water if category == 'water' else []).append(geom)
    # Building cover is smoothed to a ~200 m neighbourhood intensity (mapped completeness varies by district).
    built = ndimage.gaussian_filter(cover(buildings), 2.5)
    built = built / max(float(np.percentile(built[support], 99)) if support.any() else 1.0, 1e-6)
    return np.clip(built, 0, 1), ndimage.gaussian_filter(cover(green), 1.0), cover(water), support, 'Municipal OSM boundary; OSM building and green-space cover as spatial structure'


@lru_cache(maxsize=6)
def experiment(city, year, params):
    if city not in CITIES or year not in YEARS: raise HTTPException(422, 'Unsupported laboratory city or demonstration year')
    temperature, deficit, built_up, variability, count, seed = params
    lon,lat = CITIES[city]
    from rasterio.warp import transform
    cx,cy = (v[0] for v in transform('EPSG:4326','EPSG:3857',[lon],[lat]))
    domain = DOMAINS.get(city)
    bounds = domain or (cx-4000,cy-4000,cx+4000,cy+4000)
    built, green, water, support, _ = morphology(city, bounds)
    axis = (np.arange(SIZE)+.5)/SIZE*2-1
    X,Y = np.meshgrid(axis,-axis)
    rng = np.random.default_rng(seed + (0 if city=='meknes' else 10000))
    noise = np.zeros_like(X)
    for frequency, amplitude in [(2,.5),(5,.26),(11,.14),(23,.07)]:
        a,b,phase = rng.uniform(.6,1.4,3)
        noise += amplitude*np.sin(frequency*a*X+phase*5)*np.cos(frequency*b*Y-phase)
    # Synthetic heat sources are seeded, preferentially placed in densely built cells.
    weights = (built*support).ravel()+1e-9; weights /= weights.sum()
    centres = rng.choice(SIZE*SIZE, size=count, replace=False, p=weights)
    concentration = np.zeros_like(X)
    for centre in centres:
        hy, hx = divmod(int(centre), SIZE); width = rng.uniform(.04,.10)
        concentration += np.exp(-((X-axis[hx])**2+(Y+axis[hy])**2)/(2*width**2))
    concentration /= max(float(concentration.max()),1)
    vegetation = np.clip(.18+.55*green+.1*noise-.45*deficit*(1-green)+.25*(1-built)*(1-deficit)-.15*concentration,0,1)
    ndbi = np.clip(.05+.75*built*(.4+built_up)+.2*concentration-.35*vegetation+.12*noise-.3*water,0,1)
    lst = 24+temperature+.07*(year-2015)+8*ndbi-6*vegetation-4*water+7*concentration+(1+4*variability)*noise
    population = np.clip(400+9000*built*(.5+built_up)+1600*concentration,0,None)
    risk = np.clip(35*(lst-15)/30+30*(1-vegetation)+20*ndbi+15*population/10000,0,100)
    grids = {k:np.where(support,v,np.nan) for k,v in dict(lst=lst,ndvi=vegetation,ndbi=ndbi,population=population,risk=risk).items()}
    for grid in grids.values(): grid.setflags(write=False)
    west,south,east,north = bounds
    lons,lats = transform('EPSG:3857','EPSG:4326',[west,east],[south,north])
    return grids, bounds, [lons[0],lats[0],lons[1],lats[1]]


def _domains():
    """Square Mercator lab domains around each municipal boundary (500 m margin)."""
    import json as _json
    from pathlib import Path as _Path
    from rasterio.warp import transform_bounds
    result = {}
    for city in CITIES:
        path = _Path(__file__).resolve().parents[1]/'data'/'processed'/city/'geographic_features'/'boundary.geojson'
        if not path.exists(): continue
        from shapely.geometry import shape as _shape
        w,s,e,n = transform_bounds('EPSG:4326','EPSG:3857',*_shape(_json.loads(path.read_text())['features'][0]['geometry']).bounds)
        half = max(e-w, n-s)/2+500; cx, cy = (w+e)/2, (s+n)/2
        result[city] = (cx-half, cy-half, cx+half, cy+half)
    return result

DOMAINS = _domains()


@lru_cache(maxsize=6)
def clusters(city,year,params):
    from rasterio.transform import from_bounds
    from .spatial_analysis import temperature_clusters
    grids,bounds,_=experiment(city,year,params)
    result=temperature_clusters(grids['lst'],from_bounds(*bounds,SIZE,SIZE),'EPSG:3857','Synthetic laboratory','synthetic')
    result['metadata']['notice']=NOTICE
    return result

@router.get('/metadata')
def metadata(city:str='meknes',year:int=2025,theme:str='lst',params:tuple=Depends(parameters)):
    if theme not in COLORS: raise HTTPException(404,'Unsupported simulation indicator')
    grids, bounds, geographic = experiment(city,year,params);grid=grids[theme];valid=grid[np.isfinite(grid)]
    lo,hi=float(valid.min()),float(valid.max()); components=clusters(city,year,params)
    from rasterio.transform import from_bounds
    from .spatial_analysis import polygons,area_m2
    coverage=area_m2(polygons(np.isfinite(grid),from_bounds(*bounds,SIZE,SIZE),'EPSG:3857'))
    return {'status':'synthetic','origin':'UrbanPulse deterministic spatial simulation v1','year':year,'acquired_at':None,'notice':NOTICE,'unit':UNITS[theme],'colors':COLORS[theme],'range':[lo,hi] if lo<hi else [lo-.5,hi+.5],'data_range':[lo,hi],'bounds':geographic,'display_grid':[SIZE,SIZE],'crs':'EPSG:3857','parameters':dict(zip(['temperature','vegetation_deficit','built_up','variability','hotspots','seed'],params)),'method':'Seeded multiscale synthetic field. Spatial structure borrows mapped OSM building and green-space cover; values (temperature, indices, population) are simulated by fixed formulas with scenario parameters and Gaussian heat sources. No observed measurements.','coverage_label':'Simulation support = OSM municipal boundary (structure only; values are synthetic)','structure_source':morphology(city,bounds)[4],'display_range_method':'Actual valid simulation-cell minimum / maximum','statistics':{'minimum':lo,'maximum':hi,'mean':float(valid.mean()),'median':float(np.median(valid)),'standard_deviation':float(valid.std()),'valid_cells':len(valid),'coverage_percent':100*len(valid)/grid.size,'area_m2':coverage,'hotspot_count':sum(f['properties']['kind']=='hotspot' for f in components['features']),'coolspot_count':sum(f['properties']['kind']=='coolspot' for f in components['features'])}}

@router.get('/clusters')
def cluster_features(city:str='meknes',year:int=2025,params:tuple=Depends(parameters)):
    return clusters(city,year,params)

@router.get('/sample')
def sample(lon:float=Query(...,ge=-180,le=180),lat:float=Query(...,ge=-85,le=85),city:str='meknes',year:int=2025,theme:str='lst',params:tuple=Depends(parameters)):
    from rasterio.warp import transform
    if theme not in COLORS: raise HTTPException(404,'Unsupported simulation indicator')
    grids,bounds,_=experiment(city,year,params);w,s,e,n=bounds
    x,y=(v[0] for v in transform('EPSG:4326','EPSG:3857',[lon],[lat]));value=None
    if w<=x<e and s<y<=n:
        raw=grids[theme][min(SIZE-1,int((n-y)/(n-s)*SIZE)),min(SIZE-1,int((x-w)/(e-w)*SIZE))]
        if np.isfinite(raw): value=float(raw)
    return {'value':value,'unit':UNITS[theme],'status':'synthetic','reason':None if value is not None else 'Outside experimental support','notice':NOTICE}

@lru_cache(maxsize=128)
def tile(city,year,theme,params,z,x,y,limits):
    if theme not in COLORS: raise HTTPException(404,'Unsupported simulation indicator')
    grids,bounds,_=experiment(city,year,params);w,s,e,n=bounds
    tw,ts,te,tn=tile_bounds(z,x,y)
    xs=tw+(np.arange(256)+.5)/256*(te-tw);ys=tn-(np.arange(256)+.5)/256*(tn-ts)
    cols=np.floor((xs-w)/(e-w)*SIZE).astype(int);rows=np.floor((n-ys)/(n-s)*SIZE).astype(int)
    valid=(rows[:,None]>=0)&(rows[:,None]<SIZE)&(cols[None,:]>=0)&(cols[None,:]<SIZE)
    values=np.where(valid,grids[theme][np.clip(rows,0,SIZE-1)[:,None],np.clip(cols,0,SIZE-1)[None,:]],np.nan)
    grid=grids[theme];lo,hi=float(np.nanmin(grid)),float(np.nanmax(grid))
    return encode_png(colorize(values,limits or ((lo,hi) if lo<hi else (lo-.5,hi+.5)),COLORS[theme]))

@router.get('/tiles/{theme}/{year}/{z}/{x}/{y}.png')
def render(theme:str,year:int,z:int,x:int,y:int,city:str='meknes',display_min:float|None=None,display_max:float|None=None,params:tuple=Depends(parameters)):
    limits=None
    if display_min is not None or display_max is not None:
        if display_min is None or display_max is None or not all(map(math.isfinite,[display_min,display_max])) or display_min>=display_max:raise HTTPException(422,'Finite increasing display limits required')
        limits=(display_min,display_max)
    try: result=tile(city,year,theme,params,z,x,y,limits)
    except ValueError as exc: raise HTTPException(422,str(exc))
    return Response(result,media_type='image/png',headers={'Cache-Control':'public, max-age=3600','X-Data-Provenance':'synthetic-simulation-v1'})
