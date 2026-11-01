"""Photon suggestions, proxied with a bounded cache and conservative local rate limit."""
from collections import OrderedDict
import json
import math
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from fastapi import HTTPException
from shapely.geometry import shape, mapping
from .study_areas import match_study_area

ATTRIBUTION="Geocoding by Photon / komoot · © OpenStreetMap contributors (ODbL)"
_cache=OrderedDict()
_lock=threading.Lock()
_last_request=0.0


def provider_fetch(query):
    url=os.getenv("PHOTON_URL","https://photon.komoot.io").rstrip("/")+"/api/?"+urllib.parse.urlencode({"q":query,"limit":6,"lang":"en"})
    request=urllib.request.Request(url,headers={"User-Agent":os.getenv("GEOCODER_USER_AGENT","UrbanPulseAI/0.2 local environmental research"),"Accept":"application/json"})
    try:
        with urllib.request.urlopen(request,timeout=8) as response:
            raw=response.read(2_000_001)
        if len(raw)>2_000_000:raise ValueError("Provider response too large")
        data=json.loads(raw)
        if not isinstance(data,dict) or data.get("type")!="FeatureCollection" or not isinstance(data.get("features"),list):raise ValueError("Invalid provider response")
        return data
    except (OSError,ValueError,urllib.error.URLError) as exc:
        raise HTTPException(502,"City search could not reach its provider. Try again later; registered study areas remain available.") from exc


def normalize(data):
    places=[]
    for feature in data.get("features",[])[:12]:
        try:
            p=feature["properties"];geometry=shape(feature["geometry"])
            if geometry.is_empty or not geometry.is_valid:continue
            if geometry.geom_type not in ("Point","Polygon","MultiPolygon"):continue
            w,s,e,n=geometry.bounds
            if not all(math.isfinite(v) for v in (w,s,e,n)) or not(-180<=w<=e<=180 and -90<=s<=n<=90):continue
            center=list(geometry.representative_point().coords)[0][:2]
            name=p.get("name") or p.get("city")
            if not name:continue
            osm_type=str(p.get("osm_type","")).upper()[:1];osm_id=p.get("osm_id")
            if osm_type not in ("N","W","R") or not str(osm_id).isdigit():continue
            place={"id":f"osm:{osm_type}:{osm_id}","name":name,"country":p.get("country") or p.get("countrycode", ""),"region":p.get("state") or p.get("county"),
                   "center":center,"osm_type":osm_type,"osm_id":osm_id,"kind":p.get("osm_value") or "place","zoom":12 if p.get("osm_value") in ("city","town","village") else 13,
                   "source":ATTRIBUTION,"boundary":None}
            extent=p.get("extent")
            if extent and len(extent)==4 and all(isinstance(v,(float,int)) and math.isfinite(v) for v in extent):
                west,north,east,south=extent
                if -180<=west<east<=180 and -90<=south<north<=90:
                    place["bbox"]=[west,south,east,north]
                    span=max(east-west,north-south)
                    place["zoom"]=max(3,min(14,math.log2(360/max(span,.001)))-1.5)
            if geometry.geom_type in ("Polygon","MultiPolygon"):
                # Draw actual provider geometry only. An extent never becomes a polygon.
                place["boundary"]={"type":"FeatureCollection","features":[{"type":"Feature","geometry":mapping(geometry),"properties":{"source":ATTRIBUTION,"name":name}}]}
                place["boundary_source"]=ATTRIBUTION
            place["study_area_id"]=match_study_area(place)
            places.append(place)
        except (KeyError,ValueError,TypeError,AttributeError):continue
    return places[:6]


def search_places(query):
    query=query.strip()
    if len(query)<2:return {"results":[],"attribution":ATTRIBUTION,"provider":"Photon"}
    key=(os.getenv("PHOTON_URL","https://photon.komoot.io"),query.casefold())
    now=time.monotonic()
    cached=_cache.get(key)
    if cached and now-cached[0]<86400:
        return {"results":normalize(cached[1]),"attribution":ATTRIBUTION,"provider":"Photon","cached":True}
    if not _lock.acquire(blocking=False):raise HTTPException(429,"City search is busy. Please wait a moment before trying again.",headers={"Retry-After":"1"})
    global _last_request
    try:
        now=time.monotonic()
        if now-_last_request<1:raise HTTPException(429,"Please pause briefly between city searches.",headers={"Retry-After":"1"})
        _last_request=now
        data=provider_fetch(query)
        _cache[key]=(now,data);_cache.move_to_end(key)
        while len(_cache)>256:_cache.popitem(last=False)
        return {"results":normalize(data),"attribution":ATTRIBUTION,"provider":"Photon","cached":False}
    finally:_lock.release()
