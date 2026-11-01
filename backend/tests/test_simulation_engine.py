"""Simulation, XYZ georeferencing and scientific availability regression tests."""
import math
import numpy as np
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.simulation import experiment,clusters,tile,SIZE
from app.catalog_metadata import public_dataset,prediction_errors
from test_scientific_map import rgba

client=TestClient(app)
DEFAULT=(0,.35,.55,.5,4,42)

@pytest.mark.parametrize('city',['meknes','fes'])
def test_reproducibility_stats_sampling_and_connected_geometry(city):
    from shapely.geometry import shape
    grids,bounds,geographic=experiment(city,2025,DEFAULT)
    assert grids['lst'].shape==(SIZE,SIZE)
    assert np.array_equal(grids['lst'],experiment(city,2025,DEFAULT)[0]['lst'],equal_nan=True)
    assert np.isfinite(grids['lst']).any() and np.isnan(grids['lst']).any()
    meta=client.get('/api/geo/lab/metadata',params={'city':city}).json()
    assert meta['acquired_at'] is None and meta['status']=='synthetic'
    assert meta['statistics']['mean']==pytest.approx(np.nanmean(grids['lst']))
    assert meta['data_range']==[np.nanmin(grids['lst']),np.nanmax(grids['lst'])]
    from rasterio.warp import transform
    w,s,e,n=bounds; row,col=SIZE//2,SIZE//2
    lon,lat=(v[0] for v in transform('EPSG:3857','EPSG:4326',[w+(col+.5)/SIZE*(e-w)],[n-(row+.5)/SIZE*(n-s)]))
    sample=client.get('/api/geo/lab/sample',params={'city':city,'lon':lon,'lat':lat}).json()
    assert sample['value']==grids['lst'][row,col]
    assert client.get('/api/geo/lab/sample?lon=0&lat=0').json()['value'] is None
    detected=clusters(city,2025,DEFAULT)
    assert detected['features']
    hot=0
    for f in detected['features']:
        p=f['properties'];assert shape(f['geometry']).is_valid and p['area_m2']>0 and p['cell_count']>=9
        assert p['minimum']<=p['lst']<=p['maximum']
        if p['kind']=='hotspot':
            hot+=1;assert p['deviation']>1.5*detected['metadata']['std']
        else: assert p['deviation']< -1.5*detected['metadata']['std']
    assert hot==meta['statistics']['hotspot_count']

@pytest.mark.parametrize('index,new',[(0,5),(1,.9),(2,.9),(3,.9),(4,8),(5,84)])
def test_each_control_changes_simulation(index,new):
    p=list(DEFAULT);p[index]=new
    a=experiment('meknes',2025,DEFAULT)[0]['lst'];b=experiment('meknes',2025,tuple(p))[0]['lst']
    assert not np.allclose(a,b,equal_nan=True)
    if index==0: assert np.nanmean(b-a)==pytest.approx(5)


def test_xyz_grid_sampling_matches_exact_native_cells_and_alpha():
    from app.raster_tiles import tile_bounds
    grids,bounds,_=experiment('meknes',2025,DEFAULT);grid=grids['lst']
    lon,lat=-5.554,33.895;z=13
    x=int((lon+180)/360*2**z);y=int((1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*2**z)
    pixels=rgba(tile('meknes',2025,'lst',DEFAULT,z,x,y,None));tw,ts,te,tn=tile_bounds(z,x,y)
    xs=tw+(np.arange(256)+.5)/256*(te-tw);ys=tn-(np.arange(256)+.5)/256*(tn-ts)
    w,s,e,n=bounds;cols=np.floor((xs-w)/(e-w)*SIZE).astype(int);rows=np.floor((n-ys)/(n-s)*SIZE).astype(int)
    valid=(rows[:,None]>=0)&(rows[:,None]<SIZE)&(cols[None,:]>=0)&(cols[None,:]<SIZE)
    expected=np.where(valid,grid[np.clip(rows,0,SIZE-1)[:,None],np.clip(cols,0,SIZE-1)[None,:]],np.nan)
    assert np.array_equal(pixels[:,:,3]>0,np.isfinite(expected))
    from app.raster_tiles import colorize
    assert np.array_equal(pixels,colorize(expected,(np.nanmin(grid),np.nanmax(grid)),client.get('/api/geo/lab/metadata').json()['colors']))
    outside=rgba(tile('meknes',2025,'lst',DEFAULT,2,0,0,None));assert not outside[:,:,3].any()

@pytest.mark.parametrize('query',['temperature=100','seed=-1','hotspots=0','vegetation_deficit=2','variability=nan','year=2024'])
def test_bad_scenarios_rejected(query):
    assert client.get('/api/geo/lab/metadata?'+query).status_code==422


def test_unvalidated_model_is_unavailable_even_with_a_name():
    d={'type':'raster','tiles':['https://TEST.invalid/{z}/{x}/{y}.png'],'origin':'TEST ONLY','attribution':'TEST','acquired_at':'2025-07-01','data_status':'predicted','unit':'°C','range':[20,40],'colors':['#000000','#ffffff'],'method':'TEST','model_id':'TEST'}
    assert public_dataset(d,2025)['status']=='unavailable'
    complete={**d,'model_version':'1','prediction_period':'2025 summer','input_features':['ndvi'],'validation':{'status':'validated','method':'spatial held-out TEST ONLY'},'evaluation_metrics':{'mae':2.1,'rmse':2.5}}
    public=public_dataset(complete,2025)
    assert public['status']=='predicted' and public['input_features']==['ndvi'] and public['validation']['status']=='validated'
    assert prediction_errors({**complete,'evaluation_metrics':{'rmse':float('nan')}})
