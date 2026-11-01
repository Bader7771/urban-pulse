import numpy as np
def normalized_difference(a,b):
    a,b=np.asarray(a,float),np.asarray(b,float)
    return np.divide(a-b,a+b,out=np.full_like(a,np.nan),where=(a+b)!=0)
def landsat_temperature(dn,qa):
    """Collection 2 L2 ST only; mask fill, dilated cloud, cirrus, cloud, shadow."""
    dn=np.asarray(dn,float); qa=np.asarray(qa,int)
    return np.where((dn>0)&((qa&31)==0),dn*.00341802+149-273.15,np.nan)
def inspect_raster(path):
    import rasterio
    with rasterio.open(path) as src:
        if not src.crs: raise ValueError("Raster CRS required")
        return dict(crs=str(src.crs),width=src.width,height=src.height,bounds=list(src.bounds),resolution=list(src.res),bands=src.count,nodata=src.nodata,dtypes=list(src.dtypes),transform=list(src.transform),tags=src.tags(),units=list(src.units))
