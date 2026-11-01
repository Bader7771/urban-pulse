"""Scientific display contracts; temporary test rasters are never observations."""
import math
import struct
import zlib

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.geography import demo_surface, rendered_demo
from app.catalog_metadata import public_dataset

client=TestClient(app)
WEIGHTS=(.35,.3,.2,.15)


def rgba(png):
    width,height=struct.unpack('!II',png[16:24]);compressed=b'';pos=8
    while pos<len(png):
        size=struct.unpack('!I',png[pos:pos+4])[0]
        if png[pos+4:pos+8]==b'IDAT':compressed+=png[pos+8:pos+8+size]
        pos+=size+12
    rows=np.frombuffer(zlib.decompress(compressed),dtype=np.uint8).reshape(height,width*4+1)
    assert not rows[:,0].any()
    return rows[:,1:].reshape(height,width,4)


@pytest.mark.parametrize('city',['meknes','fes'])
def test_synthetic_grid_has_bounded_transparent_support_and_honest_metadata(city):
    grid,meta=demo_surface(city,2025,'lst',WEIGHTS)
    pixels=rgba(rendered_demo(city,2025,'lst',WEIGHTS))
    assert grid.shape==(192,256) and pixels.shape==(192,256,4)
    assert np.isnan(grid).any() and np.isfinite(grid).any()
    assert np.array_equal(pixels[:,:,3]>0,np.isfinite(grid))
    assert np.nanmin(grid)>=meta['data_range'][0] and np.nanmax(grid)<=meta['data_range'][1]
    assert meta['status']=='synthetic' and meta['acquired_at'] is None and meta['sample_count']==144
    assert 'no extrapolation' in meta['method'] and 'NOT SATELLITE OBSERVATIONS' in meta['notice']
    # The display uses a range of palette colors, rather than a uniform yellow wash.
    assert len(np.unique(pixels[pixels[:,:,3]>0,:3],axis=0))>100


def test_synthetic_inspector_reads_the_displayed_grid_cell_and_nodata():
    grid,meta=demo_surface('meknes',2025,'lst',WEIGHTS)
    row,col=96,128
    w,s,e,n=meta['bounds'];merc=lambda lat:math.log(math.tan(math.pi/4+math.radians(lat)/2))
    lon=w+(col+.5)/grid.shape[1]*(e-w)
    lat=math.degrees(2*math.atan(math.exp(merc(n)-(row+.5)/grid.shape[0]*(merc(n)-merc(s))))-math.pi/2)
    result=client.get('/api/geo/demo/sample',params={'lon':lon,'lat':lat})
    assert result.status_code==200 and result.json()['value']==grid[row,col]
    assert client.get('/api/geo/demo/sample?lon=0&lat=0').json()['value'] is None
    assert client.get('/api/geo/demo/metadata?theme=unknown').status_code==404
    assert client.get('/api/geo/demo/metadata?year=2024').status_code==422


def test_shared_demo_scale_changes_colors_only_never_values_or_coverage():
    grid,meta=demo_surface('meknes',2025,'lst',WEIGHTS)
    original=rgba(rendered_demo('meknes',2025,'lst',WEIGHTS))
    shared=rgba(rendered_demo('meknes',2025,'lst',WEIGHTS,(10,50)))
    assert np.array_equal(original[:,:,3],shared[:,:,3])
    assert not np.array_equal(original[:,:,:3],shared[:,:,:3])
    assert np.array_equal(grid,demo_surface('meknes',2025,'lst',WEIGHTS)[0],equal_nan=True)
    assert client.get('/api/geo/demo/raster/lst.png?display_min=40&display_max=10').status_code==422


def test_public_local_raster_has_actual_wgs84_footprint(tmp_path):
    rio=pytest.importorskip('rasterio')
    from rasterio.transform import from_origin
    path=tmp_path/'TEST-ONLY.tif'
    with rio.open(path,'w',driver='GTiff',height=2,width=2,count=1,dtype='float32',crs='EPSG:4326',transform=from_origin(-5.56,33.9,.001,.001),nodata=-9999) as target:
        target.write(np.array([[300,301],[-9999,302]],dtype='float32'),1)
    data=public_dataset({'type':'raster','tiles':['/TEST/{z}/{x}/{y}.png'],'sample_path':str(path),'origin':'TEST ONLY','attribution':'TEST','acquired_at':'2023-07-01','data_status':'derived','method':'TEST ONLY','unit':'K','range':[295,310],'data_range':[300,302],'colors':['#000000','#ffffff']},2023)
    assert data['status']=='derived' and data['bounds']==pytest.approx([-5.56,33.898,-5.558,33.9])
    assert data['data_range']==[300,302] and data['unit']=='K'
