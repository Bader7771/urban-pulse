"""Scientific status and availability are independent of geographic searchability."""
import datetime
import importlib.util
from functools import lru_cache
import math
from pathlib import Path
import re

def file_exists(value):
    try:return isinstance(value,str) and bool(value) and Path(value).is_file()
    except OSError:return False

def json_safe(value):
    if isinstance(value,float) and not math.isfinite(value):return None
    if isinstance(value,dict):return {k:json_safe(v) for k,v in value.items()}
    if isinstance(value,list):return [json_safe(v) for v in value]
    return value

@lru_cache(maxsize=64)
def raster_metadata(path,mtime,size):
    import rasterio
    from rasterio.warp import transform_bounds
    with rasterio.open(path) as src:
        return {"crs":str(src.crs) if src.crs else None,"resolution":list(src.res),"resolution_unit":"degrees" if src.crs and src.crs.is_geographic else src.crs.linear_units if src.crs else None,
                "width":src.width,"height":src.height,"count":src.count,"units":src.units,
                "bounds":list(transform_bounds(src.crs,'EPSG:4326',*src.bounds,densify_pts=21)) if src.crs else None,
                "tags":{k:v for k,v in src.tags().items() if k in ("acquired_at","product_id","data_kind","processing_version","reference_year","release_status")}}


def raster_access_errors(dataset):
    errors=[];grid=None
    path=dataset.get("sample_path")
    if not file_exists(path) or importlib.util.find_spec("rasterio") is None:return errors,grid
    try:
        import rasterio
        stat=Path(path).stat();grid=raster_metadata(str(path),stat.st_mtime_ns,stat.st_size)
        band=dataset.get("band",1)
        if not grid["crs"]:errors.append("Scientific raster CRS is missing")
        if not isinstance(band,int) or band<1 or band>grid["count"]:errors.append("Configured scientific raster band is unavailable")
        elif grid["units"][band-1] and dataset.get("unit") and grid["units"][band-1]!=dataset["unit"]:errors.append("Catalog units disagree with scientific raster units")
        if dataset.get("crs") and rasterio.crs.CRS.from_user_input(dataset["crs"])!=rasterio.crs.CRS.from_user_input(grid["crs"]):errors.append("Catalog CRS disagrees with scientific raster CRS")
        if grid["tags"].get("data_kind") in ("synthetic-test-fixture","synthetic-demonstration"):errors.append("Source raster is synthetic and cannot be published as observations")
        for field in ("product_id","acquired_at","processing_version"):
            if dataset.get(field) and grid["tags"].get(field) and dataset[field]!=grid["tags"][field]:errors.append(f"Catalog {field} disagrees with raster provenance")
        if dataset.get("temporal_type")=="annual-estimate":
            for field in ("reference_year","release_status"):
                if dataset.get(field) is not None and grid["tags"].get(field) is not None and str(dataset[field])!=str(grid["tags"][field]):errors.append(f"Catalog {field} disagrees with raster provenance")
    except Exception as exc:
        errors.append("Scientific raster metadata could not be validated ("+type(exc).__name__+")")
    return errors,grid

STATUSES={"observed","derived","predicted","synthetic"}


def declared_status(dataset):
    status=dataset.get("data_status") or dataset.get("status")
    if isinstance(status,str) and status in STATUSES:return status
    if dataset.get("data_kind")=="processed-satellite-observation":return "derived"
    if dataset.get("data_kind") in ("synthetic-test-fixture","synthetic-demonstration"):return "synthetic"
    return "unavailable"


def metadata_errors(dataset,year):
    errors=[]
    if not isinstance(dataset,dict):return ["Dataset configuration must be an object"]
    try:period_year=int(year)
    except (ValueError,TypeError):return ["Catalog period must be an integer year"]
    annual=dataset.get("temporal_type")=="annual-estimate"
    for key in (("origin","attribution") if annual else ("origin","attribution","acquired_at")):
        if not isinstance(dataset.get(key),str) or not dataset[key].strip():errors.append(f"Missing {key}")
    if annual:
        if not isinstance(dataset.get("reference_year"),int) or isinstance(dataset.get("reference_year"),bool) or dataset.get("reference_year")!=period_year:errors.append("Annual estimate reference year does not match period")
        if declared_status(dataset) not in ("predicted","derived"):errors.append("Annual model estimates must be predicted or derived, not observed acquisitions")
    else:
        try:
            acquired=datetime.datetime.fromisoformat(dataset.get("acquired_at","").replace("Z","+00:00"))
            if acquired.year!=period_year:errors.append("Acquisition year does not match catalog period")
        except (ValueError,TypeError,AttributeError):errors.append("Invalid ISO acquisition date")
    for key,default in (("scale",1),("offset",0)):
        if not isinstance(dataset.get(key,default),(int,float)) or not math.isfinite(dataset.get(key,default)):errors.append(f"Invalid {key}")
    band=dataset.get("band",1)
    if not isinstance(band,int) or isinstance(band,bool) or band<1:errors.append("Band must be a positive integer")
    return errors


def prediction_errors(dataset):
    if declared_status(dataset)!='predicted':return []
    errors=[]
    for field in ('model_id','model_version','prediction_period'):
        if not isinstance(dataset.get(field),str) or not dataset[field].strip():errors.append('Prediction '+field+' required')
    inputs=dataset.get('input_features')
    if not isinstance(inputs,list) or not inputs or not all(isinstance(v,str) and v.strip() for v in inputs):errors.append('Prediction input features required')
    validation=dataset.get('validation')
    if not isinstance(validation,dict) or validation.get('status')!='validated' or not validation.get('method'):errors.append('Documented model validation required')
    metrics=dataset.get('evaluation_metrics')
    if not isinstance(metrics,dict) or not metrics or not all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) for v in metrics.values()):errors.append('Finite model evaluation metrics required')
    return errors


def display_errors(dataset):
    errors=[]
    legend=dataset.get("legend")
    if legend:
        valid=isinstance(legend,list) and 1<=len(legend)<=32
        keys=[]
        if valid:
            for item in legend:
                if not isinstance(item,dict) or not all(k in item for k in ("value","label","color")):
                    valid=False;break
                value=item["value"]
                if not ((isinstance(value,str) and value) or (isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value))):
                    valid=False;break
                if not isinstance(item["label"],str) or not item["label"].strip() or not re.fullmatch(r"#[0-9a-fA-F]{6}",str(item["color"])):
                    valid=False;break
                keys.append((type(value).__name__,value))
        if not valid or len(keys)!=len(set(keys)):errors.append("Invalid/duplicate categorical legend (maximum 32 classes)")
    else:
        limits=dataset.get("range")
        if not isinstance(limits,list) or len(limits)!=2 or not all(isinstance(v,(int,float)) and math.isfinite(v) for v in limits) or limits[0]>=limits[1] or not math.isfinite(limits[1]-limits[0]):errors.append("Finite increasing dataset display range required")
        colors=dataset.get("colors")
        if not isinstance(colors,list) or len(colors)<2 or not all(re.fullmatch(r"#[0-9a-fA-F]{6}",str(c)) for c in colors):errors.append("Dataset palette required")
    return errors


def public_dataset(dataset,year):
    if not isinstance(dataset,dict):return {"status":"unavailable","errors":["Invalid dataset configuration"]}
    status=declared_status(dataset)
    errors=metadata_errors(dataset,year)+display_errors(dataset)+prediction_errors(dataset)
    if status=="unavailable":errors.append("Declare data_status as observed, derived, predicted or synthetic")
    if status=="synthetic":errors.append("Synthetic products are separate from the observation workspace")
    if not isinstance(dataset.get("unit"),str) or not dataset["unit"].strip():errors.append("Dataset units must be declared (use dimensionless where appropriate)")
    if status in ("derived","predicted") and (not isinstance(dataset.get("method"),str) or not dataset["method"].strip()):errors.append("Processing/model method must be documented")
    if status=="predicted" and not (dataset.get("model_id") or dataset.get("model_version")):errors.append("Prediction model identity required")
    kind=dataset.get("type")
    local=False
    if kind=="geojson":
        local=True
        if not file_exists(dataset.get("path")):errors.append("Configured analytical geometry file is missing")
        if not dataset.get("value_field"):errors.append("Analytical value_field required")
    elif kind=="raster":
        if not isinstance(dataset.get("tiles"),list) or not dataset["tiles"] or not all(isinstance(t,str) and t for t in dataset["tiles"]):errors.append("Raster tile URLs required")
        local=bool(dataset.get("sample_path"))
    elif kind=="image":
        coordinates=dataset.get("coordinates")
        if not dataset.get("url") or not isinstance(coordinates,list) or len(coordinates)!=4 or not all(isinstance(p,list) and len(p)==2 and all(isinstance(v,(int,float)) and math.isfinite(v) for v in p) and -180<=p[0]<=180 and -90<=p[1]<=90 for p in coordinates):errors.append("Georeferenced image URL and four WGS84 corners required")
    else:errors.append("Unsupported dataset representation")
    sampling=bool(dataset.get("sample_path"))
    if sampling:
        if not file_exists(dataset.get("sample_path")):errors.append("Configured scientific raster file is missing")
        if importlib.util.find_spec("rasterio") is None:errors.append("Rasterio is unavailable; local scientific rasters cannot be served")
    if dataset.get("processing_state") in ("failed","error"):errors.append(dataset.get("processing_error") or "Dataset processing failed")
    resolution=dataset.get("resolution")
    if resolution is not None and (not isinstance(resolution,list) or len(resolution)!=2 or not all(isinstance(v,(float,int)) and math.isfinite(v) and v>0 for v in resolution)):
        errors.append("Resolution must contain two positive grid spacings")
    access_errors,grid=raster_access_errors(dataset)
    errors.extend(access_errors)
    # Backend paths are not part of the public catalog contract.
    public_fields={"type","tiles","url","coordinates","tile_size","origin","attribution","acquired_at","data_kind","data_status","product_id","satellite","sensor","crs","resolution","resolution_unit","unit","range","colors","legend","value_field","method","quality","processing_version","processing_state","processing_error","study_boundary","coverage_label","model_id","model_version","input_features","validation","display_range_method","scale","offset","band","source_license","reference_year","temporal_type","published_at","produced_at","release_status","dataset_name","categorical","bounds"}
    result={k:v for k,v in dataset.items() if k in public_fields}
    for field in ("origin","attribution","acquired_at","unit","method","crs","product_id","satellite","processing_version","display_range_method"):
        if field in result and not isinstance(result[field],str):result[field]=None
    if resolution is not None and (not isinstance(resolution,list) or len(resolution)!=2):result["resolution"]=None
    quality=result.get("quality")
    if quality is not None and (not isinstance(quality,dict) or not all(isinstance(quality.get(k),(int,float)) and math.isfinite(quality[k]) for k in ("valid_percent","missing_pixels"))):
        errors.append("Invalid attached quality report");result["quality"]=None
    if isinstance(result.get("study_boundary"),dict):
        result["study_boundary"]={k:v for k,v in result["study_boundary"].items() if k not in ("name","source","license","boundary_type","method","sha256") or isinstance(v,str)}
    if grid:
        result["crs"]=grid["crs"];result["resolution"]=grid["resolution"];result["resolution_unit"]=grid["resolution_unit"]
        result['bounds']=grid['bounds']
    limits=dataset.get('data_range')
    if isinstance(limits,list) and len(limits)==2 and all(isinstance(v,(int,float)) and math.isfinite(v) for v in limits) and limits[0]<=limits[1]:result['data_range']=limits
    for key in ('prediction_period','evaluation_metrics'):
        if isinstance(dataset.get(key),(str,dict)):result[key]=dataset[key]
    if kind=="geojson" and not result.get("crs"):result["crs"]="EPSG:4326"
    result.update(declared_status=status,status=status if not errors else "error" if dataset.get("processing_state") in ("failed","error") else "unavailable",
                  availability="unavailable" if errors else "available" if local else "configured",errors=errors,
                  sampleable=sampling and not errors,processing_state=dataset.get("processing_state") or ("processed" if dataset.get("manifest_path") and file_exists(dataset.get("manifest_path")) and grid and not errors else "configured; external availability not verified" if not local and not errors else "registered; validation incomplete" if errors else "registered"))
    return json_safe(result)
