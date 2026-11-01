"""Bounded public-catalog discovery only. Never publishes candidates as operational data."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import socket
import urllib.error
import urllib.parse
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
CENTERS={'meknes':(-5.554,33.895),'fes':(-5.003,34.035)}


def fetch_json(url):
    request=urllib.request.Request(url,headers={'User-Agent':'UrbanPulseAI/0.3 bounded academic catalog discovery','Accept':'application/geo+json, application/json'})
    with urllib.request.urlopen(request,timeout=20) as response:raw=response.read(10_000_001)
    if len(raw)>10_000_000:raise ValueError('Catalog response exceeds 10 MB limit')
    data=json.loads(raw)
    if not isinstance(data,dict) or data.get('type')!='FeatureCollection' or not isinstance(data.get('features'),list):raise ValueError('A STAC FeatureCollection is required')
    return raw,data


def candidates(data,bbox,landsat=False):
    from shapely.geometry import box,shape
    extent=box(*bbox)
    result=[]
    for item in data['features']:
        p=item.get('properties',{});cloud=p.get('eo:cloud_cover')
        if not isinstance(cloud,(int,float)) or cloud<0 or cloud>20:continue
        platform=str(p.get('platform','')).lower()
        if landsat and platform not in ('landsat-8','landsat-9','landsat_8','landsat_9'):continue
        try:
            geometry=shape(item['geometry'])
            if not geometry.is_valid or not geometry.intersects(extent):continue
        except (KeyError,ValueError,TypeError):continue
        identity=p.get('landsat:landsat_product_id') or p.get('landsat:product_id') or item.get('id')
        if landsat and not re.search(r'LC0[89]_L2SP_',str(identity)):continue
        result.append({'id':item.get('id'),'product_identifier':identity,'datetime':p.get('datetime'),'platform':platform,'cloud_cover_percent':cloud,
                       'covers_search_extent':bool(geometry.covers(extent)),'coverage_note':'Search extent only; no attributed study boundary was supplied',
                       'assets':{key:{'href':value.get('href'),'type':value.get('type'),'roles':value.get('roles')} for key,value in item.get('assets',{}).items()},
                       'downloaded':False,'processed':False,'status':'candidate_not_operational'})
    return result


def discover(output_dir=None):
    root=Path(output_dir) if output_dir else ROOT/'backend'/'data'
    today=datetime.now(timezone.utc).date().isoformat()
    blocked_hosts={};queries=[]
    periods={'recent':f'2025-01-01T00:00:00Z/{today}T23:59:59Z','historical':'2015-01-01T00:00:00Z/2020-12-31T23:59:59Z'}
    for city,(lon,lat) in CENTERS.items():
        bbox=[lon-.035,lat-.035,lon+.035,lat+.035]
        for source,collection,base in [('landsat','landsat-c2l2-st','https://landsatlook.usgs.gov/stac-server'),('landsat','landsat-c2l2-sr','https://landsatlook.usgs.gov/stac-server'),('sentinel2','sentinel-2-l2a','https://stac.dataspace.copernicus.eu/v1')]:
            for period,interval in periods.items():
                if source=='sentinel2' and period=='historical':interval='2017-01-01T00:00:00Z/2020-12-31T23:59:59Z'
                params={'collections':collection,'bbox':','.join(str(v) for v in bbox),'datetime':interval,'limit':10,'sortby':'-properties.datetime'}
                url=base+'/search?'+urllib.parse.urlencode(params)
                host=urllib.parse.urlsplit(url).hostname
                record={'source':source,'city':city,'collection':collection,'period':period,'query_url':url,'search_extent':bbox,'datetime_filter':interval,
                        'checked_at':datetime.now(timezone.utc).isoformat(),'status':'not_attempted','candidates':[],'downloaded':False}
                if host in blocked_hosts:
                    record.update(status='skipped_host_unreachable',error=blocked_hosts[host])
                else:
                    try:
                        raw,data=fetch_json(url)
                        folder=root/'raw'/source/city/'discovery';folder.mkdir(parents=True,exist_ok=True)
                        digest=hashlib.sha256(raw).hexdigest();path=folder/f'{collection}-{period}-{digest}.json'
                        if not path.exists():path.write_bytes(raw)
                        record.update(status='metadata_response_saved',raw_metadata_path=str(path),sha256=digest,candidates=candidates(data,bbox,source=='landsat'))
                    except (OSError,ValueError,urllib.error.URLError) as exc:
                        record.update(status='discovery_failed',error=str(exc))
                        if isinstance(exc,urllib.error.URLError) and isinstance(exc.reason,socket.gaierror):blocked_hosts[host]=str(exc)
                queries.append(record)
    report={'kind':'catalog-discovery-audit','generated_at':datetime.now(timezone.utc).isoformat(),'queries':queries,
            'verified_scene_acquisition_dates':sorted({c['datetime'] for q in queries for c in q['candidates'] if c.get('datetime')}),
            'downloaded_raster_files':[],'operational_layers':[],'notice':'Metadata discovery is not asset download, scientific processing or frontend verification.'}
    path=root/'catalogs'/'discovery-report.json';path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(report,indent=2))
    print(json.dumps({'report':str(path),'queries':len(queries),'candidate_count':sum(len(q['candidates']) for q in queries),'failed_queries':sum(q['status'] in ('discovery_failed','skipped_host_unreachable') for q in queries),'downloaded_rasters':0},indent=2))
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--data-root',help='Override local data root; never changes the query geography')
    args=parser.parse_args();report=discover(args.data_root)
    raise SystemExit(1 if all(q['status'] in ('discovery_failed','skipped_host_unreachable') for q in report['queries']) else 0)
