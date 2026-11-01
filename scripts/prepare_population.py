"""Clip a locally acquired WorldPop count raster on its native grid; never invent an acquisition date."""
import argparse
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from backend.app.landsat import load_boundary,require_rasterio,sha256,register_catalog


def prepare(source,boundary,metadata,city,output,catalog=None,test_fixture=False):
    rio=require_rasterio()
    import numpy as np
    from rasterio.mask import mask
    from rasterio.warp import transform_geom
    from shapely.geometry import mapping,shape,box
    meta=json.loads(Path(metadata).read_text())
    for field in ('origin','attribution','license','reference_year','unit','method','model_id','release_status'):
        if field not in meta or meta[field] in ('',None):raise ValueError('Required source metadata: '+field)
    if meta['unit']!='people/pixel':raise ValueError('This workflow preserves population counts in people/pixel; density conversion is not implemented')
    if not isinstance(meta['reference_year'],int) or isinstance(meta['reference_year'],bool) or not 1900<=meta['reference_year']<=2100:raise ValueError('reference_year must be an integer, not a fabricated acquisition date')
    if any('R2025A' in str(meta.get(field,'')) for field in ('origin','model_id','dataset_name')) and meta['release_status']!='alpha':raise ValueError('WorldPop R2025A alpha status must be preserved')
    if test_fixture and catalog:raise ValueError('Population test fixtures cannot be published')
    geom,boundary_meta=load_boundary(boundary,city)
    output=Path(output).resolve()
    if output.exists():raise ValueError('Population output already exists; refusing to overwrite it')
    with rio.open(source) as src:
        if not src.crs or src.count!=1:raise ValueError('A single-band source raster with CRS is required')
        if src.tags().get('data_kind')=='synthetic-test-fixture' and not test_fixture:raise ValueError('Test source cannot be published')
        projected=transform_geom('EPSG:4326',src.crs,mapping(geom))
        if not box(*src.bounds).covers(shape(projected)):raise ValueError('Population raster does not cover the complete supplied study boundary')
        from rasterio.features import geometry_window
        window=geometry_window(src,[projected])
        if window.width*window.height>4_000_000:raise ValueError('Study raster window exceeds four million pixels')
        data,transform=mask(src,[projected],crop=True,filled=False,all_touched=False,indexes=1)
        raw=np.asarray(data,dtype='float64');valid=~np.ma.getmaskarray(data)&np.isfinite(raw)&(raw>=0)
        if not valid.any():raise ValueError('No valid population pixels intersect this study area')
        from rasterio.features import geometry_mask
        study=geometry_mask([projected],raw.shape,transform,invert=True)
        quality={'study_pixels':int(study.sum()),'valid_pixels':int(valid.sum()),'missing_pixels':int(study.sum()-valid.sum()),'valid_percent':100*float(valid.sum())/study.sum(),
                 'minimum':float(raw[valid].min()),'maximum':float(raw[valid].max())}
        profile={'driver':'GTiff','dtype':'float64','count':1,'width':raw.shape[1],'height':raw.shape[0],'crs':src.crs,'transform':transform,'nodata':-9999.0,'compress':'deflate','tiled':True,'blockxsize':256,'blockysize':256}
        grid={'crs':str(src.crs),'resolution':list(src.res),'resolution_unit':'degrees' if src.crs.is_geographic else src.crs.linear_units}
    output.parent.mkdir(parents=True,exist_ok=True)
    temp=output.with_suffix('.tif.part')
    if temp.exists():raise ValueError('Partial population output exists; inspect it before retrying')
    kind='synthetic-test-fixture' if test_fixture else 'processed-population-estimate'
    with rio.open(temp,'w',**profile) as dst:
        dst.write(np.where(valid,raw,-9999.0),1);dst.set_band_unit(1,'people/pixel')
        dst.update_tags(origin=meta['origin'],unit='people/pixel',reference_year=meta['reference_year'],data_kind=kind,source_sha256=sha256(source),release_status=meta['release_status'])
    temp.replace(output)
    lo,hi=quality['minimum'],quality['maximum']
    manifest={**meta,**grid,'city':city,'data_kind':kind,'source_sha256':sha256(source),'source_metadata_sha256':sha256(metadata),'boundary':{**boundary_meta,'sha256':sha256(boundary)},'quality':quality,
              'method_note':'Native-grid, pixel-center clipping only. No reprojection, count redistribution, density conversion, gap filling or invented observation date.'}
    output.with_suffix('.manifest.json').write_text(json.dumps(manifest,indent=2))
    if catalog:
        year=meta['reference_year']
        entry={**meta,**grid,'source_license':meta['license'],'data_status':'predicted','data_kind':kind,'temporal_type':'annual-estimate','acquired_at':None,
               'type':'raster','sample_path':str(output),'tiles':[f'/api/geo/tiles/population/{year}/{{z}}/{{x}}/{{y}}.png?city={city}'],
               'range':[lo,hi] if lo<hi else [max(0,lo-.5),hi+.5],'colors':['#dae9ef','#88c1d3','#337da9','#19395c'],'quality':quality,'processing_version':'worldpop-native-grid-v1',
               'manifest_path':str(output.with_suffix('.manifest.json')),'study_boundary':manifest['boundary']}
        # Population is sourced model output; fixture products cannot enter the catalog.
        register_catalog(catalog,{'population':entry},year,city=city)
    return manifest


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('input','boundary','metadata','output'):parser.add_argument('--'+name,required=True)
    parser.add_argument('--city',choices=['meknes','fes'],required=True);parser.add_argument('--catalog');parser.add_argument('--test-fixture',action='store_true')
    args=parser.parse_args()
    try:
        result=prepare(args.input,args.boundary,args.metadata,args.city,args.output,args.catalog,args.test_fixture)
        print(json.dumps(result,indent=2))
    except (RuntimeError,ValueError,OSError) as exc:parser.exit(1,str(exc)+'\n')
