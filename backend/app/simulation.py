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

@lru_cache(maxsize=6)
def experiment(city, year, params):
    if city not in CITIES or year not in YEARS: raise HTTPException(422, 'Unsupported laboratory city or demonstration year')
    temperature, deficit, built, variability, count, seed = params
    lon,lat = CITIES[city]
    from rasterio.warp import transform
    cx,cy = (v[0] for v in transform('EPSG:4326','EPSG:3857',[lon],[lat]))
    # 8 km experimental domain, projected uniformly; not an administrative extent.
    bounds = (cx-4000,cy-4000,cx+4000,cy+4000)
    axis = (np.arange(SIZE)+.5)/SIZE*2-1
    X,Y = np.meshgrid(axis,-axis)
    rng = np.random.default_rng(seed + (0 if city=='meknes' else 10000))
    noise = np.zeros_like(X)
    for frequency, amplitude in [(2,.5),(5,.26),(11,.14),(23,.07)]:
        a,b,phase = rng.uniform(.6,1.4,3)
        noise += amplitude*np.sin(frequency*a*X+phase*5)*np.cos(frequency*b*Y-phase)
    concentration = np.zeros_like(X)
    for _ in range(count):
        hx,hy = rng.uniform(-.65,.65,2); width = rng.uniform(.09,.24)
        concentration += np.exp(-((X-hx)**2+(Y-hy)**2)/(2*width**2))
    concentration /= max(float(concentration.max()),1)
    vegetation = np.clip(.48+.24*np.sin(4*X+Y)*np.cos(3*Y)-.48*deficit-.22*concentration+.1*noise,0,1)
    ndbi = np.clip(.15+.65*built+.24*concentration-.35*vegetation+.14*noise,0,1)
    lst = 24+temperature+.07*(year-2015)+8*ndbi-6*vegetation+7*concentration+(1+4*variability)*noise
    population = np.clip(600+7000*ndbi+1600*concentration,0,None)
    risk = np.clip(35*(lst-15)/30+30*(1-vegetation)+20*ndbi+15*population/10000,0,100)
    # Deliberately irregular experiment support. Never described as a city boundary.
    support = (X/.94)**2+(Y/.86)**2 < 1+.10*np.sin(5*np.arctan2(Y,X))
    grids = {k:np.where(support,v,np.nan) for k,v in dict(lst=lst,ndvi=vegetation,ndbi=ndbi,population=population,risk=risk).items()}
    for grid in grids.values(): grid.setflags(write=False)
    west,south,east,north = bounds
    lons,lats = transform('EPSG:3857','EPSG:4326',[west,east],[south,north])
    return grids, bounds, [lons[0],lats[0],lons[1],lats[1]]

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
    return {'status':'synthetic','origin':'UrbanPulse deterministic spatial simulation v1','year':year,'acquired_at':None,'notice':NOTICE,'unit':UNITS[theme],'colors':COLORS[theme],'range':[lo,hi] if lo<hi else [lo-.5,hi+.5],'data_range':[lo,hi],'bounds':geographic,'display_grid':[SIZE,SIZE],'crs':'EPSG:3857','parameters':dict(zip(['temperature','vegetation_deficit','built_up','variability','hotspots','seed'],params)),'method':'Seeded multiscale spatial field with vegetation cooling, built-up concentration and Gaussian heat sources, sampled on a fixed simulation grid. No observed measurements.','coverage_label':'Irregular experimental support inside an 8 km Mercator domain; not a city boundary','display_range_method':'Actual valid simulation-cell minimum / maximum','statistics':{'minimum':lo,'maximum':hi,'mean':float(valid.mean()),'median':float(np.median(valid)),'standard_deviation':float(valid.std()),'valid_cells':len(valid),'coverage_percent':100*len(valid)/grid.size,'area_m2':coverage,'hotspot_count':sum(f['properties']['kind']=='hotspot' for f in components['features']),'coolspot_count':sum(f['properties']['kind']=='coolspot' for f in components['features'])}}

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
