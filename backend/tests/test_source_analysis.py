"""Temporary source grids test scientific analysis; no datasets are published."""
import json
import numpy as np
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.spatial_analysis import source_analysis

client=TestClient(app)

@pytest.mark.parametrize('city,lon,lat',[('meknes',-5.554,33.895),('fes',-5.003,34.035)])
def test_original_pixels_nodata_kelvin_and_cluster_area(tmp_path,monkeypatch,city,lon,lat):
    import rasterio
    from rasterio.transform import from_origin
    path=tmp_path/'TEST-ONLY.tif';values=np.full((20,20),300,dtype='float32');values[2:6,2:6]=315;values[12:16,12:16]=285;values[:2,:]=-9999
    with rasterio.open(path,'w',driver='GTiff',width=20,height=20,count=1,dtype='float32',crs='EPSG:4326',transform=from_origin(lon,lat,.001,.001),nodata=-9999) as dst:dst.write(values,1);dst.set_band_unit(1,'K')
    entry={'type':'raster','tiles':['/TEST/{z}/{x}/{y}.png'],'sample_path':str(path),'origin':'TEST ONLY temporary grid','attribution':'TEST ONLY','acquired_at':'2025-07-01','data_status':'derived','unit':'K','method':'TEST grid','range':[280,320],'colors':['#000000','#ffffff']}
    catalog=tmp_path/'TEST-catalog.json';catalog.write_text(json.dumps({'layers':{city:{'lst':{'periods':{'2025':entry}}}}}));monkeypatch.setenv('MAP_DATA_CATALOG',str(catalog))
    response=client.get('/api/geo/analysis/lst/2025',params={'city':city});assert response.status_code==200
    data=response.json();stats=data['statistics']
    assert data['unit']=='°C' and data['analysis_domain'].startswith('All valid original pixels')
    assert stats['valid_cells']==360 and stats['coverage_percent']==90
    assert stats['median']==pytest.approx(26.85) and stats['minimum']==pytest.approx(11.85)
    assert stats['maximum']==pytest.approx(41.85) and stats['mean']==pytest.approx(26.85)
    assert stats['hotspot_count']==stats['coolspot_count']==1
    clusters=client.get('/api/geo/analysis/lst/2025',params={'city':city,'clusters':True}).json()
    assert clusters['metadata']['status']=='derived'
    assert len(clusters['features'])==2
    for f in clusters['features']:
        assert f['properties']['cell_count']==16 and f['properties']['area_m2']>0
        assert f['properties']['area_m2']<stats['area_m2']
    assert client.get('/api/geo/analysis/lst/2025',params={'city':city,'mode':'predicted'}).status_code==409


def test_large_rasters_are_rejected_without_invented_sampling(tmp_path):
    import rasterio
    from rasterio.transform import from_origin
    path=tmp_path/'TEST-large.tif'
    with rasterio.open(path,'w',driver='GTiff',width=1500,height=1500,count=1,dtype='float32',crs='EPSG:4326',transform=from_origin(-5.55,33.89,.001,.001),nodata=-9999):pass
    from fastapi import HTTPException
    stat=path.stat()
    with pytest.raises(HTTPException) as error:source_analysis(str(path),stat.st_mtime_ns,stat.st_size,1,1,0,'K','TEST','derived',True)
    assert error.value.status_code==413 and 'no downsampling' in error.value.detail


def test_missing_scientific_file_returns_availability_error(tmp_path,monkeypatch):
    entry={'type':'raster','tiles':['/TEST/{z}/{x}/{y}.png'],'sample_path':str(tmp_path/'missing.tif'),'origin':'TEST ONLY','attribution':'TEST','acquired_at':'2025-07-01','data_status':'derived','unit':'K','method':'TEST','range':[280,320],'colors':['#000000','#ffffff']}
    path=tmp_path/'catalog.json';path.write_text(json.dumps({'layers':{'meknes':{'lst':{'periods':{'2025':entry}}}}}));monkeypatch.setenv('MAP_DATA_CATALOG',str(path))
    response=client.get('/api/geo/analysis/lst/2025')
    assert response.status_code==422 and 'Source-grid analysis failed' in response.json()['detail']
