"""Small artificial geometries are test fixtures, never shipped geographic data."""
import json
import numpy as np
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app import geography as geo
from shapely.geometry import box, mapping

client=TestClient(app)

def feature(identifier, bounds, **properties):
    return {"type":"Feature","id":identifier,"geometry":mapping(box(*bounds)),"properties":{"id":identifier,"kind":"building",**properties}}

@pytest.fixture
def snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(geo,"DATA_DIR",tmp_path)
    data={"type":"FeatureCollection","features":[feature("a",(-5.56,33.89,-5.55,33.90),height_m=None),feature("b",(-5.53,33.89,-5.52,33.90),height_m=12)],"metadata":{"city":"meknes","crs":"EPSG:4326","source":"test fixture"}}
    (tmp_path/'meknes.geojson').write_text(json.dumps(data))
    geo.snapshot.cache_clear()
    return tmp_path

def test_context_is_viewport_bounded(snapshot):
    data=client.get('/api/geo/context',params={"bbox":"-5.57,33.88,-5.54,33.91"}).json()
    assert [f['id'] for f in data['features']]==['a']
    assert data['features'][0]['properties']['height_m'] is None
    assert client.get('/api/geo/context',params={"zoom":12}).json()['features']==[]
    assert client.get('/api/geo/context',params={"limit":1}).json()['metadata']['truncated']

def test_missing_geography_is_explicit(tmp_path,monkeypatch):
    monkeypatch.setattr(geo,'DATA_DIR',tmp_path)
    assert client.get('/api/geo/context').json()['metadata']['status']=='unavailable'
    assert client.get('/api/geo/context?city=unknown').status_code==404

@pytest.mark.parametrize('bbox',['nan,0,1,2','-181,0,1,2','1,2,0,3','0,0,1'])
def test_bad_bbox(bbox):
    assert client.get('/api/geo/context',params={'bbox':bbox}).status_code==422

def test_reject_non_wgs84_and_invalid_geometry():
    with pytest.raises(ValueError):geo.validate_features({'type':'FeatureCollection','features':[feature('x',(500000,4000000,500010,4000010))]})
    with pytest.raises(ValueError):geo.validate_features({'type':'FeatureCollection','crs':{'properties':{'name':'EPSG:3857'}},'features':[]})

def configure(tmp_path,monkeypatch,dataset):
    path=tmp_path/'catalog.json'
    path.write_text(json.dumps({'layers':{'meknes':{'lst':{'periods':{'2023':dataset}}}}}))
    monkeypatch.setenv('MAP_DATA_CATALOG',str(path))

def test_analytical_features_and_provenance(tmp_path,monkeypatch):
    path=tmp_path/'areas.geojson'
    path.write_text(json.dumps({'type':'FeatureCollection','features':[feature('sample',(-5.56,33.89,-5.55,33.90),lst=28.0)]}))
    dataset={'type':'geojson','path':str(path),'origin':'test fixture','attribution':'test only','acquired_at':'2023-07-01','value_field':'lst'}
    configure(tmp_path,monkeypatch,dataset)
    result=client.get('/api/geo/features',params={'theme':'lst','year':2023,'bbox':'-5.57,33.88,-5.54,33.91'})
    assert result.status_code==200
    assert result.json()['features'][0]['properties']['lst']==28
    assert result.json()['metadata']['acquired_at']=='2023-07-01'
    assert client.get('/api/geo/sample?theme=lst&year=2025&lon=-5.55&lat=33.9').status_code==404
    dataset.pop('acquired_at');configure(tmp_path,monkeypatch,dataset)
    assert client.get('/api/geo/features?theme=lst&year=2023&bbox=-5.57,33.88,-5.54,33.91').status_code==422

def test_projected_raster_sampling(tmp_path,monkeypatch):
    rasterio=pytest.importorskip("rasterio",reason="Local environment lacks rasterio; required in backend/requirements.txt")
    from rasterio.transform import from_origin
    from rasterio.warp import transform
    xs,ys=transform('EPSG:4326','EPSG:3857',[-5.55],[33.90]);x,y=xs[0],ys[0]
    path=tmp_path/'test.tif'
    with rasterio.open(path,'w',driver='GTiff',width=2,height=2,count=1,dtype='float32',crs='EPSG:3857',transform=from_origin(x-10,y+10,10,10),nodata=-9999) as dst:dst.write(np.full((2,2),28,dtype='float32'),1)
    configure(tmp_path,monkeypatch,{'type':'raster','sample_path':str(path),'origin':'test fixture','attribution':'test','acquired_at':'2023-07-01','unit':'°C'})
    r=client.get('/api/geo/sample?theme=lst&year=2023&lon=-5.55&lat=33.90')
    assert r.status_code==200 and r.json()['value']==28
    assert r.json()['crs']=='EPSG:3857'
    assert client.get('/api/geo/sample?theme=lst&year=2023&lon=0&lat=0').json()['value'] is None

def test_demo_is_explicit_and_validated():
    r=client.get('/api/geo/demo/raster/lst.png')
    assert r.content.startswith(b'\x89PNG')
    assert r.headers['x-data-provenance']=='synthetic-interpolated-demo'
    assert client.get('/api/geo/demo/raster/lst.png?weights=nan,1,1,1').status_code==422
    assert client.get('/api/geo/demo/raster/lst.png?year=2024').status_code==422


def test_test_fixture_catalog_is_never_observed(tmp_path,monkeypatch):
    configure(tmp_path,monkeypatch,{'type':'raster','origin':'TEST ONLY','attribution':'test','acquired_at':'2023-07-01','data_kind':'synthetic-test-fixture'})
    assert client.get('/api/geo/sample?theme=lst&year=2023&lon=-5.55&lat=33.9').status_code==422
    assert client.get('/api/geo/tiles/lst/2023/0/0/0.png').status_code==422


def test_local_tile_routing_uses_only_catalog_and_validates_xyz(tmp_path,monkeypatch):
    assert client.get('/api/geo/tiles/lst/1999/0/0/0.png').status_code==404
    configure(tmp_path,monkeypatch,{'type':'raster','sample_path':str(tmp_path/'absent.tif'),'origin':'routing test','attribution':'test','acquired_at':'2023-07-01','range':[-1,1],'colors':['#000000','#ffffff']})
    assert client.get('/api/geo/tiles/lst/2023/1/2/0.png').status_code==422
    assert client.get('/api/geo/tiles/lst/2023/1/0/0.png').status_code==422
