"""API and acquisition regression tests; all geometries below are temporary test fixtures."""
import importlib.util
import json
from pathlib import Path
import urllib.error
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app import geography as geo
from app.catalog_metadata import metadata_errors
from app.landsat import register_catalog, load_boundary

client=TestClient(app)
ROOT=Path(__file__).resolve().parents[2]

def script(name):
    spec=importlib.util.spec_from_file_location(name,ROOT/'scripts'/f'{name}.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

@pytest.fixture
def empty_data(tmp_path,monkeypatch):
    monkeypatch.setattr(geo,'DATA_DIR',tmp_path);monkeypatch.delenv('MAP_DATA_CATALOG',raising=False)
    geo.snapshot.cache_clear()
    yield tmp_path
    geo.snapshot.cache_clear()

def test_registered_routes_and_runtime_identity():
    assert '/api/geo/catalog' in app.openapi()['paths']
    assert '/api/geo/context' in app.openapi()['paths']
    data=client.get('/api/system/health').json()
    assert data['application']=='urbanpulse-ai'
    assert len(data['source_fingerprint'])==64
    assert all(data['geographic_routes'].values())

@pytest.mark.parametrize('city',['meknes','fes'])
def test_exact_missing_data_contract(empty_data,city):
    catalog=client.get('/api/geo/catalog',params={'city':city})
    assert catalog.status_code==200 and len(catalog.json()['layers'])==len(geo.THEMES)
    response=client.get('/api/geo/context',params={'city':city,'bbox':'-5.6,33.8,-4.9,34.2','zoom':13.2,'limit':2500})
    assert response.status_code==503
    assert response.json()['type']=='FeatureCollection'
    assert response.json()['metadata']['reason']=='snapshot_missing'
    assert response.json()['detail']!='Not Found'
    unknown=client.get('/api/geo/catalog?city=unknown')
    assert unknown.status_code==200 and unknown.json()['study_area'] is None
    assert unknown.json()['demo_years']==[]
    assert all(layer['dataset'] is None for layer in unknown.json()['layers'])
    assert client.get('/api/geo/context?city=unknown').status_code==404

def test_processed_city_separation_and_viewport(empty_data):
    for city,lon,lat in [('meknes',-5.55,33.9),('fes',-5.0,34.03)]:
        path=empty_data/'processed'/city/'context.geojson';path.parent.mkdir(parents=True)
        path.write_text(json.dumps({'type':'FeatureCollection','features':[{'type':'Feature','id':city,'geometry':{'type':'LineString','coordinates':[[lon,lat],[lon+.001,lat+.001]]},'properties':{'id':city,'kind':'road'}}],'metadata':{'city':city,'crs':'EPSG:4326','source':'TEST ONLY'}}))
    for city in ('meknes','fes'):
        r=client.get('/api/geo/context',params={'city':city,'zoom':13.2,'limit':2500})
        assert r.status_code==200 and r.json()['features'][0]['id']==city
    assert client.get('/api/geo/context?city=fes&bbox=-5.6,33.8,-5.5,33.95&zoom=13.2').json()['features']==[]

def test_offline_osm_retains_raw_and_missing_height(tmp_path,monkeypatch):
    module=script('ingest_osm');monkeypatch.setattr(module,'ROOT',tmp_path)
    raw=json.dumps({'elements':[{'type':'way','id':1,'tags':{'building':'yes'},'geometry':[{'lon':-5.55,'lat':33.9},{'lon':-5.551,'lat':33.9},{'lon':-5.551,'lat':33.901},{'lon':-5.55,'lat':33.9}]}]}).encode()
    source=tmp_path/'TEST-ONLY.json';source.write_bytes(raw)
    output=module.main('meknes',source)
    data=json.loads(output.read_text());feature=data['features'][0]
    assert feature['properties']['height_m'] is None
    assert feature['properties']['environmental_metrics'] is None
    assert data['metadata']['query'] is None
    assert (tmp_path/'backend/data'/data['metadata']['raw_path']).read_bytes()==raw
    monkeypatch.setattr(module.urllib.request,'urlopen',lambda *a,**kw:pytest.fail('Duplicate request'))
    assert module.main('meknes')==output

def test_downloader_preserves_prior_partial_and_rejects_html(tmp_path,monkeypatch):
    module=script('download_asset');target=tmp_path/'population.tif';partial=target.with_suffix('.tif.part');partial.write_bytes(b'previous user download')
    assert module.download('https://test.invalid',target)['status']=='failed'
    assert partial.read_bytes()==b'previous user download'
    partial.unlink()
    class Response:
        headers={}
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def read(self,*args):
            if getattr(self,'done',False):return b''
            self.done=True;return b'<html>Sign in</html>'
    monkeypatch.setattr(module.urllib.request,'urlopen',lambda *a,**kw:Response())
    result=module.download('https://test.invalid',target)
    assert not target.exists() and not partial.exists()
    assert not result['downloaded']

def test_population_reference_year_is_not_acquisition(tmp_path):
    entry={'type':'raster','origin':'TEST model metadata','attribution':'TEST','temporal_type':'annual-estimate','reference_year':2020,'data_status':'predicted','data_kind':'processed-population-estimate','unit':'people/pixel'}
    assert metadata_errors(entry,2020)==[]
    assert metadata_errors(entry,2021)
    assert metadata_errors({**entry,'data_status':'observed'},2020)
    path=tmp_path/'catalog.json';register_catalog(path,{'population':entry},2020,city='fes')
    assert json.loads(path.read_text())['layers']['fes']['population']['periods']['2020']['unit']=='people/pixel'
    with pytest.raises(ValueError,match='Test fixtures'):
        register_catalog(path,{'population':{**entry,'data_kind':'synthetic-test-fixture'}},2020)

@pytest.mark.parametrize('city,lon,lat',[('meknes',-5.554,33.895),('fes',-5.003,34.035)])
def test_population_native_counts_nodata_and_city(tmp_path,city,lon,lat):
    rio=pytest.importorskip('rasterio',reason='Rasterio required for actual raster I/O')
    import numpy as np
    from rasterio.transform import from_origin
    module=script('prepare_population')
    boundary=tmp_path/'TEST-boundary.geojson'
    boundary.write_text(json.dumps({'type':'FeatureCollection','metadata':{'name':'TEST ONLY','source':'unit test fixture','license':'test','boundary_type':'analytical-study-area','method':'temporary rectangle for unit testing only'},'features':[{'type':'Feature','geometry':{'type':'Polygon','coordinates':[[[lon-.01,lat-.01],[lon+.01,lat-.01],[lon+.01,lat+.01],[lon-.01,lat+.01],[lon-.01,lat-.01]]]}}]}))
    source=tmp_path/'TEST-pop.tif'
    with rio.open(source,'w',driver='GTiff',width=2,height=2,count=1,dtype='float32',crs='EPSG:4326',transform=from_origin(lon-.01,lat+.01,.01,.01),nodata=-9999) as dst:
        dst.write(np.array([[0,2],[-9999,3]],dtype='float32'),1);dst.update_tags(data_kind='synthetic-test-fixture')
    metadata=tmp_path/'TEST-metadata.json';metadata.write_text(json.dumps({'origin':'TEST','attribution':'TEST','license':'TEST','reference_year':2020,'unit':'people/pixel','method':'unit test fixture','model_id':'TEST','release_status':'TEST'}))
    output=tmp_path/'clipped.tif'
    result=module.prepare(source,boundary,metadata,city,output,test_fixture=True)
    assert result['quality']['valid_percent']==75
    with rio.open(output) as src:
        data=src.read(1,masked=True)
        assert data[0,0]==0 and data.mask[1,0]
        assert float(data.sum())==5 and src.units[0]=='people/pixel'
    with pytest.raises(ValueError,match='cannot be published'):
        module.prepare(source,boundary,metadata,city,tmp_path/'forbidden.tif',catalog=tmp_path/'catalog.json',test_fixture=True)

def test_failed_osm_acquisition_records_failure_without_geometry(tmp_path,monkeypatch):
    module=script('ingest_osm');monkeypatch.setattr(module,'ROOT',tmp_path)
    calls=[]
    def failure(request,**kwargs):
        calls.append(request.full_url);raise urllib.error.URLError('TEST network failure')
    monkeypatch.setattr(module.urllib.request,'urlopen',failure)
    with pytest.raises(RuntimeError,match='no geometry was generated'):module.main('fes')
    assert len(calls)==2
    report=json.loads((tmp_path/'backend/data/catalogs/osm-fes-acquisition.json').read_text())
    assert not report['downloaded'] and not report['processed']
    assert not list(tmp_path.rglob('*.geojson'))

def test_bad_annual_catalog_period_reports_validation_error():
    assert metadata_errors({'temporal_type':'annual-estimate'},'invalid')==['Catalog period must be an integer year']

@pytest.mark.parametrize('city,lon,lat',[('meknes',-5.554,33.895),('fes',-5.003,34.035)])
def test_catalog_and_plain_context_http_contract_with_snapshot(empty_data,city,lon,lat):
    """Only temporary source-labelled test lines; no geographic fixture is published."""
    path=empty_data/'processed'/city/'context.geojson';path.parent.mkdir(parents=True)
    feature={'type':'Feature','id':'TEST-'+city,'geometry':{'type':'LineString','coordinates':[[lon,lat],[lon+.001,lat+.001]]},'properties':{'id':'TEST-'+city,'kind':'road'}}
    path.write_text(json.dumps({'type':'FeatureCollection','features':[feature],'metadata':{'city':city,'crs':'EPSG:4326','source':'TEST fixture'}}))
    catalog=client.get('/api/geo/catalog',params={'city':city})
    assert catalog.status_code==200 and catalog.headers['content-type'].startswith('application/json')
    assert catalog.json()['study_area']['study_area_id']==city
    assert len(catalog.json()['layers'])==len(geo.THEMES)
    context=client.get('/api/geo/context',params={'city':city})
    assert context.status_code==200 and context.headers['content-type'].startswith('application/json')
    assert context.json()['type']=='FeatureCollection'
    assert context.json()['metadata']['city']==city
    assert context.json()['metadata']['status']=='available'
    assert context.json()['features']==[feature]
    # Geography alone does not activate environmental observations.
    assert all(layer['dataset'] is None for layer in catalog.json()['layers'])
