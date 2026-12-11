"""Synthetic arrays and rasters below are tests only, never published observations."""
import json
from pathlib import Path

import numpy as np
import pytest
from app.landsat import (BANDS, SR_MULT, SR_ADD, ST_MULT, ST_ADD, indicators, normalized_index,
                         read_mtl, validate_metadata, load_boundary, quality_statistics,
                         process_scene, register_catalog, SCALES)
from app.raster_tiles import colorize, encode_png, tile_bounds

PRODUCT = "LC08_L2SP_201036_20230701_20230709_02_T1"


def metadata():
    return {"URBANPULSE_TEST_FIXTURE": True,
            "PRODUCT_CONTENTS": {"LANDSAT_PRODUCT_ID": PRODUCT, "PROCESSING_LEVEL": "L2SP", "COLLECTION_NUMBER": "02"},
            "IMAGE_ATTRIBUTES": {"DATE_ACQUIRED": "2023-07-01", "SPACECRAFT_ID": "LANDSAT_8", "SENSOR_ID": "OLI_TIRS", "SCENE_CENTER_TIME": "10:30:20.1234567Z"},
            "LEVEL2_SURFACE_REFLECTANCE_PARAMETERS": {f"REFLECTANCE_{operation}_BAND_{band}": factor for band in (4, 5, 6) for operation, factor in (("MULT", SR_MULT), ("ADD", SR_ADD))},
            "LEVEL2_SURFACE_TEMPERATURE_PARAMETERS": {"TEMPERATURE_MULT_BAND_ST_B10": ST_MULT, "TEMPERATURE_ADD_BAND_ST_B10": ST_ADD}}


def arrays(shape=(4, 4)):
    return {key: np.full(shape, value, dtype="uint16") for key, value in {"temperature": 44947, "red": 10000, "nir": 20000, "swir": 16000, "qa": 64, "saturation": 0}.items()}


def test_scaling_and_band_definitions():
    result, _ = indicators(arrays())
    # Independent expected values: scaled red=.075, NIR=.35, SWIR1=.24.
    assert np.allclose(result["lst"], 302.62974494)
    assert np.allclose(result["ndvi"], 11/17)
    assert np.allclose(result["ndbi"], -11/59)
    # Offset is significant: using raw DN ratios must not pass.
    assert not np.isclose(result["ndvi"][0, 0], (20000-10000)/(20000+10000))


@pytest.mark.parametrize("bit", range(6))
def test_cloud_shadow_snow_fill_qa(bit):
    data = arrays()
    data["qa"][0, 0] |= 1 << bit
    result, reasons = indicators(data)
    assert all(np.isnan(v[0, 0]) for v in result.values())
    assert all(np.isfinite(v[1, 1]) for v in result.values())
    assert reasons["qa_rejected_pixels"] == 1


def test_saturation_is_band_specific_and_terrain_masks_all():
    data = arrays()
    data["saturation"][0, 0] = 1 << 3  # red: masks NDVI but not NDBI/LST
    data["saturation"][0, 1] = 1 << 5  # swir: masks NDBI but not NDVI
    data["saturation"][0, 2] = 1 << 11
    result, _ = indicators(data)
    assert np.isnan(result["ndvi"][0, 0]) and np.isfinite(result["ndbi"][0, 0])
    assert np.isnan(result["ndbi"][0, 1]) and np.isfinite(result["ndvi"][0, 1])
    assert all(np.isnan(v[0, 2]) for v in result.values())


def test_zero_is_not_missing_and_qa_zero_is_valid():
    data = arrays()
    data["red"][:] = data["nir"]
    data["qa"][:] = 0
    result, _ = indicators(data)
    assert np.all(result["ndvi"] == 0)
    data["red"][0, 0] = 0
    result, _ = indicators(data)
    assert np.isnan(result["ndvi"][0, 0])
    assert np.isfinite(result["lst"][0, 0])
    assert np.isnan(normalized_index(np.array([0.0]), np.array([0.0]))[0])


def test_nodata_masks_plausibility_and_ranges():
    data = arrays()
    data["temperature"][0, 0] = 65535
    data["nir"][0, 1] = 100  # negative reflectance excluded, not clamped
    masks = {k: np.ones((4, 4), dtype=bool) for k in data}
    masks["swir"][1, 1] = False
    result, reasons = indicators(data, masks)
    assert np.isnan(result["lst"][0, 0])
    assert reasons["temperature_outside_screening_range"] == 1
    assert np.isnan(result["ndvi"][0, 1]) and np.isnan(result["ndbi"][0, 1])
    assert np.isnan(result["ndbi"][1, 1])
    assert all(np.all((v[np.isfinite(v)] >= -1) & (v[np.isfinite(v)] <= 1)) for k, v in result.items() if k != "lst")


def test_input_shape_and_dtype():
    data = arrays();data["nir"] = np.zeros((2, 3), dtype="uint16")
    with pytest.raises(ValueError, match="shape"):indicators(data)
    data = arrays();data["red"] = data["red"].astype(float)
    with pytest.raises(ValueError, match="uint16"):indicators(data)


def test_metadata_json_and_text(tmp_path):
    root = metadata()
    path = tmp_path/'scene_MTL.json'
    path.write_text(json.dumps({"LANDSAT_METADATA_FILE": root}))
    assert validate_metadata(read_mtl(path))["product_id"] == PRODUCT
    def odl(group, data):
        lines = [f"GROUP = {group}"]
        for k, v in data.items():
            lines.extend(odl(k, v) if isinstance(v, dict) else [f'{k} = "{v}"'])
        return lines + [f"END_GROUP = {group}"]
    path = tmp_path/'scene_MTL.txt';path.write_text('\n'.join(odl('LANDSAT_METADATA_FILE',root)))
    assert validate_metadata(read_mtl(path))["acquisition_date"] == '2023-07-01'


@pytest.mark.parametrize('change', ['level', 'date', 'scale', 'satellite', 'time'])
def test_reject_incompatible_metadata(change):
    root = metadata()
    if change == 'level':root['PRODUCT_CONTENTS']['PROCESSING_LEVEL'] = 'L2SR'
    if change == 'date':root['IMAGE_ATTRIBUTES']['DATE_ACQUIRED'] = '2023-08-01'
    if change == 'scale':root['LEVEL2_SURFACE_REFLECTANCE_PARAMETERS']['REFLECTANCE_ADD_BAND_4'] = 0
    if change == 'satellite':root['IMAGE_ATTRIBUTES']['SPACECRAFT_ID'] = 'LANDSAT_7'
    if change == 'time':root['IMAGE_ATTRIBUTES']['SCENE_CENTER_TIME'] = '10:00:00'
    with pytest.raises(ValueError):validate_metadata(root)


def test_quality_counts_missing_and_zero():
    stats = quality_statistics(np.array([[0.0, np.nan], [1.0, 2.0]]), np.ones((2, 2), bool), np.ones((2, 2), bool))
    assert stats['valid_pixels'] == 3 and stats['missing_pixels'] == 1 and stats['valid_percent'] == 75
    assert stats['minimum'] == 0


def test_palette_nodata_and_xyz_validation():
    rgba = colorize(np.array([[0.0, np.nan, 1.0]]), (0, 1), ('#000000', '#ffffff'))
    assert rgba[0, 0].tolist() == [0, 0, 0, 255]
    assert rgba[0, 1, 3] == 0 and rgba[0, 2].tolist() == [255]*4
    assert encode_png(rgba).startswith(b'\x89PNG')
    assert tile_bounds(0, 0, 0)[0] < 0
    with pytest.raises(ValueError):tile_bounds(2, 4, 0)


def test_catalog_rejects_fixture_and_preserves_other_data(tmp_path):
    path = tmp_path/'catalog.json'
    path.write_text(json.dumps({'layers': {'fes': {'existing': 'preserved'}}}))
    with pytest.raises(ValueError, match='Test fixtures'):
        register_catalog(path, {'lst': {'data_kind':'synthetic-test-fixture'}}, '2023')
    # Catalog merge test contains no geographic measurements or shipped fixture products.
    entry = {'data_kind':'processed-satellite-observation','origin':'catalog-merge-unit-test'}
    register_catalog(path, {'lst':entry}, '2023')
    assert json.loads(path.read_text())['layers']['fes']['existing'] == 'preserved'
    with pytest.raises(ValueError, match='already catalogued'):
        register_catalog(path, {'lst':{**entry,'origin':'another-unit-test'}}, '2023')
    assert json.loads(path.read_text())['layers']['meknes']['lst']['periods']['2023'] == entry


@pytest.fixture
def raster_scene(tmp_path):
    rio = pytest.importorskip('rasterio', reason='Rasterio required for actual raster integration tests')
    from rasterio.transform import from_origin
    from rasterio.warp import transform
    from shapely.geometry import box, mapping
    root = tmp_path/'scene';root.mkdir()
    x, y = transform('EPSG:4326','EPSG:32630',[-5.554],[33.895]);x,y=x[0],y[0]
    transform_grid = from_origin(x-120,y+120,30,30)
    for key, data in arrays((8, 8)).items():
        if key == 'qa':data[1, 1] = 8
        if key == 'temperature':data[1, 2] = 0
        with rio.open(root/f'{PRODUCT}_{BANDS[key]}.TIF','w',driver='GTiff',width=8,height=8,count=1,dtype='uint16',crs='EPSG:32630',transform=transform_grid,nodata=0 if key not in ('qa','saturation') else None) as dst:dst.write(data,1)
    (root/f'{PRODUCT}_MTL.json').write_text(json.dumps({'LANDSAT_METADATA_FILE':metadata()}))
    from rasterio.warp import transform_geom
    geom = transform_geom('EPSG:32630','EPSG:4326',mapping(box(x-110,y-110,x+110,y+110)))
    boundary = tmp_path/'boundary.geojson'
    boundary.write_text(json.dumps({'type':'FeatureCollection','features':[{'type':'Feature','geometry':geom,'properties':{}}],
                                   'metadata':{'name':'SYNTHETIC TEST GEOMETRY','source':'pytest fixture','license':'test only','boundary_type':'analytical-study-area','method':'Small test polygon, never an official boundary'}}))
    return root,boundary,tmp_path/'outputs'


def test_full_fixture_pipeline(raster_scene):
    import rasterio
    scene,boundary,output = raster_scene
    result = process_scene(scene,boundary,output,test_fixture=True)
    manifest = json.loads(Path(result['manifest']).read_text())
    assert result['data_kind'] == 'synthetic-test-fixture'
    assert manifest['parameters']['output_nodata'] == -9999
    assert manifest['study_boundary']['source'] == 'pytest fixture'
    assert manifest['source_metadata']['URBANPULSE_TEST_FIXTURE']
    for theme in ('lst','ndvi','ndbi'):
        with rasterio.open(Path(result['output_dir'])/f'{theme}.tif') as src:
            assert src.crs.to_epsg() == 32630 and src.res == (30,30) and src.nodata == -9999
            assert src.tags()['data_kind'] == 'synthetic-test-fixture'
            assert src.tags()['units'] == SCALES[theme]['unit']
            assert src.read(1,masked=True).count() > 0
            assert src.read(1,masked=True).mask.any()
    assert manifest['quality']['lst']['missing_pixels'] > 0


def test_reprojected_output_and_repeatability(raster_scene):
    import rasterio
    scene,boundary,output = raster_scene
    a = process_scene(scene,boundary,output,test_fixture=True,target_crs='EPSG:3857')
    b = process_scene(scene,boundary,output.parent/'repeat',test_fixture=True,target_crs='EPSG:3857')
    with rasterio.open(Path(a['output_dir'])/'ndvi.tif') as src, rasterio.open(Path(b['output_dir'])/'ndvi.tif') as other:
        assert src.crs.to_epsg() == 3857
        np.testing.assert_array_equal(src.read(1),other.read(1))
        assert src.transform == other.transform


def test_cloudy_scene_not_published(raster_scene):
    import rasterio
    scene,boundary,output = raster_scene
    with rasterio.open(scene/f'{PRODUCT}_QA_PIXEL.TIF','r+') as dst:dst.write(np.full((8,8),8,dtype='uint16'),1)
    with pytest.raises(ValueError,match='valid study pixels'):process_scene(scene,boundary,output,test_fixture=True)
    assert not output.exists()


def test_misalignment_and_fixture_publication_rejected(raster_scene):
    import rasterio
    from affine import Affine
    scene,boundary,output = raster_scene
    with pytest.raises(ValueError,match='cannot be registered'):
        process_scene(scene,boundary,output,test_fixture=True,catalog_path=output/'catalog.json')
    with pytest.raises(ValueError,match='Synthetic test MTL'):
        process_scene(scene,boundary,output,catalog_path=output/'catalog.json')
    with rasterio.open(scene/f'{PRODUCT}_SR_B5.TIF','r+') as dst:dst.transform=dst.transform*Affine.translation(.5,0)
    with pytest.raises(ValueError,match='alignment differ'):process_scene(scene,boundary,output,test_fixture=True)


def test_boundary_provenance_failure(raster_scene):
    scene,boundary,output = raster_scene
    data = json.loads(boundary.read_text());data['metadata'].pop('source');boundary.write_text(json.dumps(data))
    with pytest.raises(ValueError,match='Boundary metadata'):process_scene(scene,boundary,output,test_fixture=True)


def test_boundary_rejects_unattributed_or_non_meknes_data(tmp_path):
    from shapely.geometry import mapping, box
    path = tmp_path/'boundary.geojson'
    data = {'type':'FeatureCollection','features':[{'type':'Feature','geometry':mapping(box(0,0,1,1)),'properties':{}}],
            'metadata':{'name':'synthetic test polygon','source':'pytest','license':'test','boundary_type':'analytical-study-area','method':'Test only'}}
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError,match='Meknes reference point'):load_boundary(path)
    data['crs'] = {'properties':{'name':'EPSG:3857'}};path.write_text(json.dumps(data))
    with pytest.raises(ValueError,match='WGS84'):load_boundary(path)


def test_partial_coverage_missing_band_and_missing_crs(raster_scene):
    import rasterio
    from shapely.geometry import mapping, box
    scene,boundary,output = raster_scene
    contents = json.loads(boundary.read_text())
    contents['features'][0]['geometry'] = mapping(box(-5.56,33.89,-5.55,33.90))  # test extent larger than fixture raster
    boundary.write_text(json.dumps(contents))
    with pytest.raises(ValueError,match='Scene covers'):process_scene(scene,boundary,output,test_fixture=True)
    missing = scene/f'{PRODUCT}_SR_B6.TIF';missing.unlink()
    with pytest.raises(ValueError,match='Missing original swir'):process_scene(scene,boundary,output,test_fixture=True)
    with rasterio.open(scene/f'{PRODUCT}_SR_B4.TIF') as src:
        profile=src.profile.copy();profile.pop('crs');values=src.read(1)
    with rasterio.open(missing,'w',**profile) as dst:dst.write(values,1)
    with pytest.raises(ValueError,match='with CRS'):process_scene(scene,boundary,output,test_fixture=True)


def test_tile_renderer_transparency_and_values(raster_scene):
    import rasterio
    from app.raster_tiles import render_tile
    scene,boundary,output = raster_scene
    result = process_scene(scene,boundary,output,test_fixture=True)
    path = Path(result['output_dir'])/'ndvi.tif'
    stat = path.stat()
    # A tile far away is entirely outside the test product. Decode alpha to assert transparency.
    png = render_tile(str(path),stat.st_mtime_ns,stat.st_size,8,128,128,(-1,1),tuple(SCALES['ndvi']['colors']))
    import struct,zlib
    pos=8;compressed=b''
    while pos<len(png):
        size=struct.unpack('!I',png[pos:pos+4])[0];kind=png[pos+4:pos+8]
        if kind==b'IDAT':compressed+=png[pos+8:pos+8+size]
        pos+=12+size
    rows=np.frombuffer(zlib.decompress(compressed),dtype='uint8').reshape(256,1025)
    assert not rows[:,4::4].any()
    assert render_tile.cache_info().maxsize == 256
