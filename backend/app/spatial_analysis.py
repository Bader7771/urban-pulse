"""Descriptive grid statistics and connected temperature threshold components.

No interpolation, gap filling or statistical-significance claim. Outputs retain
source-cell boundaries and document the analysis domain and threshold.
"""
from functools import lru_cache
from pathlib import Path
import numpy as np
from fastapi import APIRouter, HTTPException, Query
from scipy import ndimage

router=APIRouter(prefix='/api/geo/analysis',tags=['Source-grid analysis'])
MAX_CELLS=2_000_000
METHOD='Study-domain mean ± 1.5 standard deviations; 8-connected components, minimum 9 cells. Descriptive threshold, not statistical significance.'


def polygons(mask,transform,crs):
    from rasterio.features import shapes
    from rasterio.warp import transform_geom
    from shapely.geometry import shape,mapping
    from shapely.ops import unary_union
    pieces=[shape(g) for g,v in shapes(mask.astype('uint8'),mask=mask,transform=transform) if v==1]
    if not pieces:return None
    return transform_geom(crs,'EPSG:4326',mapping(unary_union(pieces)))


def area_m2(geometry):
    from pyproj import Geod
    from shapely.geometry import shape
    from shapely.geometry.polygon import orient
    geometry=shape(geometry)
    # Normalize ring orientations before subtracting holes geodesically.
    pieces=list(geometry.geoms) if geometry.geom_type=='MultiPolygon' else [geometry]
    geod=Geod(ellps='WGS84')
    return sum(abs(geod.geometry_area_perimeter(orient(part,sign=1))[0]) for part in pieces)


def temperature_clusters(values,transform,crs,source,status):
    mean,std=float(np.nanmean(values)),float(np.nanstd(values));features=[]
    for kind,mask in [('hotspot',values>mean+1.5*std),('coolspot',values<mean-1.5*std)]:
        labels,total=ndimage.label(mask,structure=np.ones((3,3)))
        objects=ndimage.find_objects(labels)
        counts=np.bincount(labels.ravel())
        for label in range(1,total+1):
            if counts[label]<9:continue
            window=objects[label-1]; cells=labels[window]==label
            from affine import Affine
            geometry=polygons(cells,transform*Affine.translation(window[1].start,window[0].start),crs)
            sample=values[window][cells];identifier=f'{kind}-{label}'
            features.append({'type':'Feature','id':identifier,'geometry':geometry,'properties':{'id':identifier,'kind':kind,'source':source,'status':status,'lst':float(sample.mean()),'minimum':float(sample.min()),'maximum':float(sample.max()),'deviation':float(sample.mean()-mean),'area_m2':area_m2(geometry),'cell_count':int(counts[label]),'method':METHOD,'unit':'°C'}})
    return {'type':'FeatureCollection','features':features,'metadata':{'status':status,'mean':mean,'std':std,'method':METHOD,'source':source}}


@lru_cache(maxsize=4)
def source_analysis(path,mtime,size,band,scale,offset,unit,source,status,thermal):
    import rasterio
    with rasterio.open(path) as src:
        if src.width*src.height>MAX_CELLS:raise HTTPException(413,'Source exceeds the 2 million cell interactive analysis limit. Prepare a documented study-area crop; no downsampling is performed.')
        values=src.read(band,masked=True).astype('float64').filled(np.nan)*scale+offset
        values[~np.isfinite(values)]=np.nan
        if thermal and unit=='K':values-=273.15
        valid=values[np.isfinite(values)]
        if not valid.size:raise HTTPException(422,'No valid source pixels in the registered analysis domain')
        coverage=polygons(np.isfinite(values),src.transform,src.crs)
        stats={'minimum':float(valid.min()),'maximum':float(valid.max()),'mean':float(valid.mean()),'median':float(np.median(valid)),'standard_deviation':float(valid.std()),'valid_cells':int(valid.size),'total_cells':int(values.size),'coverage_percent':100*valid.size/values.size,'area_m2':area_m2(coverage)}
        detected=temperature_clusters(values,src.transform,src.crs,source,status) if thermal else None
        if detected:
            stats['hotspot_count']=sum(f['properties']['kind']=='hotspot' for f in detected['features'])
            stats['coolspot_count']=sum(f['properties']['kind']=='coolspot' for f in detected['features'])
        return {'statistics':stats,'clusters':detected,'unit':'°C' if thermal else unit,'analysis_domain':'All valid original pixels of the registered raster footprint; not necessarily the whole city','source':source,'status':status}


@router.get('/{theme}/{year}')
def analyze(theme:str,year:int,city:str='meknes',mode:str=Query('observed',pattern='^(observed|predicted)$'),clusters:bool=False):
    from .geography import period_dataset
    from .catalog_metadata import declared_status
    dataset=period_dataset(city,theme,year);status=declared_status(dataset)
    if (mode=='predicted')!=(status=='predicted'):raise HTTPException(409,'Product does not belong to the requested analysis mode')
    if not dataset.get('sample_path'):raise HTTPException(422,'Source-grid analysis requires a local scientific raster')
    thermal=theme in ('lst','predictions') and dataset.get('unit') in ('K','°C')
    if clusters and not thermal:raise HTTPException(422,'Temperature clusters require a temperature raster in K or °C')
    if not isinstance(dataset.get('unit'),str) or not dataset['unit'].strip():raise HTTPException(422,'Source-grid units must be declared')
    try:
        import rasterio
    except ImportError:raise HTTPException(503,'Source-grid analysis requires Rasterio')
    try:
        path=Path(dataset['sample_path']);stat=path.stat()
        result=source_analysis(str(path),stat.st_mtime_ns,stat.st_size,dataset.get('band',1),dataset.get('scale',1),dataset.get('offset',0),dataset['unit'],dataset['origin'],status,thermal)
    except (OSError,ValueError,KeyError,rasterio.errors.RasterioError) as exc:raise HTTPException(422,'Source-grid analysis failed: '+str(exc))
    provenance={'acquired_at':dataset.get('acquired_at'),'prediction_period':dataset.get('prediction_period'),'product_id':dataset.get('product_id')}
    if clusters:return {**result['clusters'],'metadata':{**result['clusters']['metadata'],**provenance,'analysis_domain':result['analysis_domain']}}
    return {k:v for k,v in result.items() if k!='clusters'}|provenance
