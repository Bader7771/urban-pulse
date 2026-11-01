"""Temporary artificial OSM-shaped fixtures exercise ingestion; no real data is shipped."""
import importlib.util
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app import geography as geo

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('osm_pipeline',ROOT/'scripts/ingest_osm.py')
ingest=importlib.util.module_from_spec(spec);spec.loader.exec_module(ingest)
client=TestClient(app)


def elements(lon,lat):
    ring=[{'lon':lon+x,'lat':lat+y} for x,y in [(0,0),(.001,0),(.001,.001),(0,.001),(0,0)]]
    return [
        {'type':'way','id':1,'tags':{'building':'yes'},'geometry':ring},
        {'type':'way','id':2,'tags':{'highway':'residential'},'geometry':ring[:2]},
        {'type':'way','id':3,'tags':{'leisure':'park'},'geometry':ring},
        {'type':'way','id':4,'tags':{'waterway':'stream'},'geometry':ring[:2]},
        {'type':'node','id':5,'tags':{'amenity':'library','name':'TEST ONLY'},'lon':lon,'lat':lat},
    ]


@pytest.mark.parametrize('city',['meknes','fes'])
def test_import_to_catalog_context_and_viewport(tmp_path,monkeypatch,city):
    monkeypatch.setattr(ingest,'ROOT',tmp_path)
    monkeypatch.setattr(geo,'DATA_DIR',tmp_path/'backend/data')
    monkeypatch.delenv('STUDY_AREA_REGISTRY',raising=False)
    monkeypatch.delenv('MAP_DATA_CATALOG',raising=False)
    lon,lat=ingest.CENTERS[city]
    raw={'elements':elements(lon,lat),'osm3s':{'timestamp_osm_base':'2026-01-01T00:00:00Z'}}
    source=tmp_path/'TEST-ONLY-overpass.json';source.write_text(json.dumps(raw))
    output=ingest.main(city,source)
    assert output==tmp_path/'backend/data/processed'/city/'context.geojson'
    data=json.loads(output.read_text());meta=data['metadata']
    assert meta['accepted_features']==5
    assert meta['feature_counts']==dict(building=1,road=1,landcover=1,waterway=1,poi=1)
    assert meta['crs']=='EPSG:4326' and meta['city']==city and meta['license']=='ODbL-1.0'
    assert meta['osm_base_timestamp']=='2026-01-01T00:00:00Z'
    assert (tmp_path/'backend/data'/meta['raw_path']).read_bytes()==source.read_bytes()
    for params in ({'city':city},{'city':city,'bbox':f'{lon-.01},{lat-.01},{lon+.01},{lat+.01}','zoom':14,'limit':2500}):
        response=client.get('/api/geo/context',params=params)
        assert response.status_code==200 and len(response.json()['features'])==5
        assert response.json()['metadata']['city']==city
    low=client.get('/api/geo/context',params={'city':city,'zoom':12})
    assert low.status_code==200 and all(f['properties']['kind']!='building' for f in low.json()['features'])
    limited=client.get('/api/geo/context',params={'city':city,'limit':2})
    assert len(limited.json()['features'])==2 and limited.json()['metadata']['truncated']
    assert client.get('/api/geo/context',params={'city':city,'bbox':'0,0,1,1'}).json()['features']==[]
    catalog=client.get('/api/geo/catalog',params={'city':city})
    assert catalog.status_code==200 and catalog.json()['geography']['status']=='available'
    assert all(layer['dataset'] is None for layer in catalog.json()['layers'])
    assert ingest.main(city)==output  # Existing data is validated and reused without a download.


def test_wrong_city_export_is_not_published(tmp_path,monkeypatch):
    monkeypatch.setattr(ingest,'ROOT',tmp_path)
    source=tmp_path/'TEST-ONLY-fes.json';source.write_text(json.dumps({'elements':elements(*ingest.CENTERS['fes'])}))
    with pytest.raises(ValueError,match='no valid geometries'):
        ingest.main('meknes',source)
    assert not (tmp_path/'backend/data/processed/meknes/context.geojson').exists()
    audit=json.loads((tmp_path/'backend/data/catalogs/osm-meknes-acquisition.json').read_text())
    assert audit['downloaded'] and not audit['processed']


def test_incomplete_relations_are_excluded_instead_of_partially_filled():
    ring=elements(*ingest.CENTERS['meknes'])[0]['geometry']
    relation={'type':'relation','id':9,'tags':{'landuse':'forest'},'members':[{'type':'way','role':'outer','geometry':ring}]}
    assert ingest.convert(relation)['geometry']['type']=='Polygon'
    relation['members'].append({'type':'way','role':'outer'})
    assert ingest.convert(relation) is None
    relation['members'][-1]['geometry']=[{'lon':-5.55,'lat':33.9},{'lon':-5.56,'lat':33.91}]
    assert ingest.convert(relation) is None


@pytest.mark.parametrize('content',[[],{'type':'FeatureCollection','features':[],'metadata':{'city':'meknes','crs':'EPSG:4326','source':'TEST'}}])
def test_corrupt_or_incomplete_snapshot_does_not_crash_catalog(tmp_path,monkeypatch,content):
    monkeypatch.setattr(geo,'DATA_DIR',tmp_path)
    path=tmp_path/'processed/meknes/context.geojson';path.parent.mkdir(parents=True);path.write_text(json.dumps(content))
    assert client.get('/api/geo/context?city=meknes').status_code==422
    result=client.get('/api/geo/catalog?city=meknes')
    assert result.status_code==200 and result.json()['geography']['reason']=='snapshot_invalid'


def test_import_validates_declared_counts_and_source_extent(tmp_path,monkeypatch):
    monkeypatch.setattr(ingest,'ROOT',tmp_path);monkeypatch.setattr(geo,'DATA_DIR',tmp_path/'backend/data')
    source=tmp_path/'TEST-ONLY.json';source.write_text(json.dumps({'elements':elements(*ingest.CENTERS['meknes'])}))
    path=ingest.main('meknes',source)
    assert client.get('/api/geo/context?city=meknes').status_code==200
    data=json.loads(path.read_text());data['metadata']['accepted_features']=999
    path.write_text(json.dumps(data))
    assert client.get('/api/geo/context?city=meknes').status_code==422
