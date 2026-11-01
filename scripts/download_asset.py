"""Download one explicitly selected public raster/metadata asset; no credential bypass or publication."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import sys
import urllib.error
import urllib.request

MAGIC=(b'II*\x00',b'MM\x00*',b'II+\x00',b'MM\x00+')


def validate(path,kind):
    if kind=='json':
        data=json.loads(path.read_text())
        if not isinstance(data,(dict,list)):raise ValueError('Invalid metadata JSON')
        return {'validation':'json_parsed'}
    with path.open('rb') as stream:
        if stream.read(4) not in MAGIC:raise ValueError('Response is not a TIFF (possible sign-in page or access error)')
    try:import rasterio
    except ImportError:return {'validation':'tiff_header_only','processing_status':'pending_rasterio_validation','usable_layer':False}
    with rasterio.open(path) as src:
        if not src.crs or src.width<1 or src.height<1:raise ValueError('Raster dimensions/CRS missing')
        return {'validation':'raster_metadata_validated','crs':str(src.crs),'resolution':list(src.res),'shape':[src.height,src.width],'bands':src.count,'nodata':src.nodata,'usable_layer':False}


def download(url,path,kind='geotiff',max_mb=512):
    path=Path(path);audit={'kind':'asset-acquisition-audit','url':url,'checked_at':datetime.now(timezone.utc).isoformat(),'downloaded':False,'usable_layer':False}
    path.parent.mkdir(parents=True,exist_ok=True)
    sidecar=path.with_suffix(path.suffix+'.acquisition.json')
    temporary=path.with_suffix(path.suffix+'.part')
    owns_temporary=False
    try:
        if path.exists():
            audit.update(status='existing_file_reused',**validate(path,kind))
        else:
            if temporary.exists():raise ValueError('Partial download already exists; inspect it before retrying')
            request=urllib.request.Request(url,headers={'User-Agent':'UrbanPulseAI/0.3 selected public asset acquisition'})
            with urllib.request.urlopen(request,timeout=30) as response,temporary.open('xb') as out:
                owns_temporary=True
                total=0
                if int(response.headers.get('Content-Length','0'))>max_mb*1024*1024:raise ValueError('Asset exceeds configured size limit')
                while block:=response.read(1024*1024):
                    total+=len(block)
                    if total>max_mb*1024*1024:raise ValueError('Asset exceeds configured size limit')
                    out.write(block)
            audit.update(**validate(temporary,kind))
            temporary.replace(path);audit.update(status='file_saved',downloaded=True,retrieved_at=datetime.now(timezone.utc).isoformat())
        digest=hashlib.sha256()
        with path.open('rb') as stream:
            for block in iter(lambda:stream.read(1024*1024),b''):digest.update(block)
        audit.update(path=str(path.resolve()),bytes=path.stat().st_size,sha256=digest.hexdigest())
    except (OSError,ValueError,urllib.error.URLError) as exc:
        if owns_temporary:temporary.unlink(missing_ok=True)
        audit.update(status='authentication_required' if isinstance(exc,urllib.error.HTTPError) and exc.code in (401,403) else 'failed',error=str(exc))
    sidecar.write_text(json.dumps(audit,indent=2))
    print(json.dumps(audit,indent=2));return audit


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--url',required=True);parser.add_argument('--output',required=True)
    parser.add_argument('--kind',choices=['geotiff','json'],default='geotiff');parser.add_argument('--max-mb',type=int,default=512)
    args=parser.parse_args()
    if args.max_mb<1:parser.error('--max-mb must be positive')
    result=download(args.url,args.output,args.kind,args.max_mb)
    raise SystemExit(1 if result['status'] in ('failed','authentication_required') else 0)
