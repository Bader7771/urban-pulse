"""Provider/registry fixtures are test metadata, not shipped place results or observations."""
import json
import time
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from app.main import app
from app import geography as geo
from app import geocoding, geography
from app.study_areas import study_areas
from app.catalog_metadata import public_dataset

client=TestClient(app)


def photon(name='Casablanca',center=(-7.59,33.57)):
    return {'type':'FeatureCollection','features':[{'type':'Feature','geometry':{'type':'Point','coordinates':list(center)},
             'properties':{'name':name,'country':'Morocco','osm_type':'N','osm_id':123,'osm_key':'place','osm_value':'city','extent':[-7.7,33.7,-7.4,33.4]}}]}


@pytest.fixture(autouse=True)
def isolated(monkeypatch,tmp_path):
    monkeypatch.delenv('STUDY_AREA_REGISTRY',raising=False)
    monkeypatch.delenv('MAP_DATA_CATALOG',raising=False)
    monkeypatch.setattr(geography,'DATA_DIR',tmp_path)
    geocoding._cache.clear()
    monkeypatch.setattr(geocoding,'_last_request',0)


def test_place_search_reuses_endpoint_and_caches_provider(monkeypatch):
    calls=[]
    def fetch(q):calls.append(q);return photon()
    monkeypatch.setattr(geocoding,'provider_fetch',fetch)
    first=client.get('/api/geo/search?scope=places&q=Casablanca')
    second=client.get('/api/geo/search?scope=places&q=casablanca')
    assert first.status_code==second.status_code==200
    place=first.json()['results'][0]
    assert place['name']=='Casablanca' and place['study_area_id'] is None
    assert place['boundary'] is None and place['bbox']==[-7.7,33.4,-7.4,33.7]
    assert second.json()['cached'] is True and calls==['Casablanca']
    assert 'OpenStreetMap' in first.json()['attribution']


def test_provider_failure_is_not_a_fake_or_synthetic_fallback(monkeypatch):
    def unavailable(q):raise HTTPException(502,'provider unavailable')
    monkeypatch.setattr(geocoding,'provider_fetch',unavailable)
    result=client.get('/api/geo/search?scope=places&q=Rabat')
    assert result.status_code==502 and result.json()['detail']=='provider unavailable'
    areas=client.get('/api/cities').json()
    assert {a['study_area_id'] for a in areas}=={'meknes','fes'}


def test_search_is_rate_limited_and_rejects_invalid_coordinates(monkeypatch):
    monkeypatch.setattr(geocoding,'_last_request',time.monotonic())
    assert client.get('/api/geo/search?scope=places&q=Rabat').status_code==429
    assert geocoding.normalize(photon(center=(181,33)))==[]
    assert client.get('/api/geo/search?scope=invalid&q=Rabat').status_code==422


def test_search_only_associates_registered_area_when_location_and_name_match():
    p=geocoding.normalize(photon(name='Meknes',center=(-5.554,33.895)))[0]
    assert p['study_area_id']=='meknes'
    assert geocoding.normalize(photon(name='Meknes',center=(-7.59,33.57)))[0]['study_area_id'] is None


def test_unknown_place_never_inherits_meknes_catalog_or_demo(tmp_path,monkeypatch):
    path=tmp_path/'catalog.json'
    path.write_text(json.dumps({'layers':{'meknes':{'lst':{'periods':{'2023':{'origin':'ONLY_MEKnes_TEST_SOURCE'}}}}}}))
    monkeypatch.setenv('MAP_DATA_CATALOG',str(path))
    result=client.get('/api/geo/catalog?city=unregistered')
    assert result.status_code==200
    data=result.json()
    assert data['study_area'] is None and data['demo_years']==[]
    assert all(layer['dataset'] is None and layer['status']=='unavailable' for layer in data['layers'])
    assert 'ONLY_MEKnes_TEST_SOURCE' not in result.text
    assert client.get('/api/geo/areas?city=casablanca').status_code==404
    assert client.get('/api/geo/demo/raster/lst.png?city=casablanca').status_code==422
    assert client.get('/api/geo/demo/raster/clusters.png').status_code==404


def test_custom_study_area_has_geography_but_no_implied_analytics(tmp_path,monkeypatch):
    path=tmp_path/'areas.json'
    path.write_text(json.dumps({'study_areas':[{'id':'rabat','name':'Rabat','country':'Morocco','center':[-6.84,34.02]}]}))
    monkeypatch.setenv('STUDY_AREA_REGISTRY',str(path))
    result=client.get('/api/geo/catalog?city=rabat').json()
    assert result['study_area']['name']=='Rabat' and result['demo_years']==[]
    assert len(result['layers'])==len(geo.THEMES)
    assert client.get('/api/geo/context?city=rabat').json()['metadata']['status']=='unavailable'
    assert client.get('/api/models?city=rabat').status_code==404


def test_registry_cannot_move_a_reserved_demo_to_another_city(tmp_path,monkeypatch):
    path=tmp_path/'areas.json'
    path.write_text(json.dumps({'study_areas':[{'id':'meknes','name':'Casablanca','country':'Morocco','center':[-7.59,33.57]}]}))
    monkeypatch.setenv('STUDY_AREA_REGISTRY',str(path))
    assert client.get('/api/cities').status_code==503


def dataset(**changes):
    return {'type':'raster','tiles':['https://test.invalid/{z}/{x}/{y}.png'],'origin':'TEST CATALOG METADATA','attribution':'test only',
            'acquired_at':'2023-07-01','data_status':'derived','method':'test processing description','unit':'°C','range':[7,48],
            'colors':['#000000','#ffffff'],**changes}


def test_catalog_validates_availability_separately_from_registration(tmp_path,monkeypatch):
    local=dataset(sample_path=str(tmp_path/'absent.tif'),manifest_path='/private/test-manifest.json')
    published=public_dataset(local,'2023')
    assert published['status']=='unavailable' and not published['sampleable']
    assert 'sample_path' not in published and 'manifest_path' not in published
    assert any('missing' in e for e in published['errors'])
    external=public_dataset(dataset(),'2023')
    assert external['status']=='derived' and external['availability']=='configured'
    assert 'not verified' in external['processing_state']
    missing_classification=dataset();missing_classification.pop('data_status')
    assert public_dataset(missing_classification,'2023')['status']=='unavailable'
    assert public_dataset(dataset(acquired_at='2024-01-01'),'2023')['status']=='unavailable'
    assert public_dataset(dataset(processing_state='failed',processing_error='test processing error'),'2023')['status']=='error'


def test_catalog_surface_preserves_declared_units_and_adds_missing_layer_types(tmp_path,monkeypatch):
    path=tmp_path/'catalog.json';path.write_text(json.dumps({'layers':{'meknes':{'lst':{'periods':{'2023':dataset()}}}}}))
    monkeypatch.setenv('MAP_DATA_CATALOG',str(path))
    result=client.get('/api/geo/catalog?city=meknes').json()
    layers={layer['id']:layer for layer in result['layers']}
    assert {'clusters','predictions'}<=set(layers)
    d=layers['lst']['dataset']['periods']['2023']
    assert d['range']==[7,48] and d['unit']=='°C' and d['status']=='derived'
    assert layers['lst']['status']=='connected'
    assert layers['clusters']['status']=='unavailable'


def test_bad_scales_and_processing_errors_are_not_sampled(tmp_path,monkeypatch):
    path=tmp_path/'catalog.json';monkeypatch.setenv('MAP_DATA_CATALOG',str(path))
    for d,expected in [(dataset(scale=float('inf')),422),(dataset(processing_state='failed'),409)]:
        path.write_text(json.dumps({'layers':{'meknes':{'lst':{'periods':{'2023':d}}}}}))
        assert client.get('/api/geo/sample?theme=lst&year=2023&lon=-5.55&lat=33.9').status_code==expected


def test_local_comparison_scale_does_not_mutate_scientific_catalog(tmp_path,monkeypatch):
    import numpy as np
    from app import raster_tiles
    from app.raster_tiles import encode_png
    raster=tmp_path/'test-only.tif';raster.write_bytes(b'TEST PLACEHOLDER; renderer mocked')
    path=tmp_path/'catalog.json'
    d=dataset(sample_path=str(raster));path.write_text(json.dumps({'layers':{'meknes':{'lst':{'periods':{'2023':d}}}}}))
    monkeypatch.setenv('MAP_DATA_CATALOG',str(path))
    limits=[]
    def render(*args):limits.append(args[6]);return encode_png(np.zeros((2,2,4),dtype='uint8'))
    monkeypatch.setattr(raster_tiles,'render_tile',render)
    monkeypatch.setattr(geography,'raster_access_errors',lambda d:([],None))  # Route-only fixture; no real source file.
    r=client.get('/api/geo/tiles/lst/2023/0/0/0.png?display_min=0&display_max=60')
    assert r.status_code==200 and r.content.startswith(b'\x89PNG')
    assert limits==[(0,60)]
    assert json.loads(path.read_text())['layers']['meknes']['lst']['periods']['2023']['range']==[7,48]
    assert client.get('/api/geo/tiles/lst/2023/0/0/0.png?display_min=60&display_max=0').status_code==422


def test_nonfinite_or_invalid_metadata_catalog_remains_json_safe(tmp_path,monkeypatch):
    path=tmp_path/'catalog.json'
    path.write_text(json.dumps({'layers':{'meknes':{'lst':{'periods':{'2023':dataset(range=[float('nan'),48],scale=float('inf'))}}}}}))
    monkeypatch.setenv('MAP_DATA_CATALOG',str(path))
    r=client.get('/api/geo/catalog?city=meknes')
    assert r.status_code==200
    d=r.json()['layers'][0]['dataset']['periods']['2023']
    assert d['status']=='unavailable' and d['errors'] and d['range'][0] is None


def test_api_documentation_is_available_through_the_frontend_proxy():
    assert client.get('/api/docs').status_code==200
    assert client.get('/api/openapi.json').status_code==200
    assert client.get('/docs',follow_redirects=False).status_code in (302,307)
