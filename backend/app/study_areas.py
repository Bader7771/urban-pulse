"""Trusted local study-area registry. Searchability never implies analytical support."""
import json
import math
import os
from pathlib import Path
import re

from fastapi import HTTPException
from shapely.geometry import shape, Point

INITIAL = {
    "meknes": {"id":"meknes","name":"Meknes","country":"Morocco","center":[-5.554,33.895],"zoom":13.2,"aliases":["Meknès","مكناس"]},
    "fes": {"id":"fes","name":"Fes","country":"Morocco","center":[-5.003,34.035],"zoom":13,"aliases":["Fès","Fez","فاس"]},
}


def study_areas():
    areas={key:{**value} for key,value in INITIAL.items()}
    configured=os.getenv("STUDY_AREA_REGISTRY")
    if not configured:return areas
    path=Path(configured)
    try:
        entries=json.loads(path.read_text())["study_areas"]
        if not isinstance(entries,list):raise ValueError("study_areas must be a list")
        seen=set()
        for entry in entries:
            identifier=entry["id"]
            if not isinstance(identifier,str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}",identifier):raise ValueError("Invalid study-area ID")
            if identifier in seen:raise ValueError("Duplicate study-area ID")
            seen.add(identifier)
            if identifier in INITIAL:
                # Reserved demo identities cannot be moved to another geographic location.
                if any(k in entry and entry[k]!=INITIAL[identifier][k] for k in ("name","country","center")):
                    raise ValueError("Initial study-area name/country/center cannot be changed")
                value={**areas[identifier],**entry}
            else:
                value=dict(entry)
                if not all(isinstance(value.get(k),str) and value[k].strip() for k in ("name","country")):raise ValueError("Study-area name and country required")
            center=value["center"]
            if len(center)!=2 or not all(isinstance(n,(float,int)) and math.isfinite(n) for n in center) or not(-180<=center[0]<=180 and -90<=center[1]<=90):raise ValueError("Invalid WGS84 study-area center")
            value.setdefault("zoom",12)
            if not isinstance(value["zoom"],(float,int)) or not math.isfinite(value["zoom"]) or not 1<=value["zoom"]<=20:raise ValueError("Invalid study-area camera zoom")
            if not isinstance(value.get("aliases",[]),list) or not all(isinstance(a,str) for a in value.get("aliases",[])):raise ValueError("aliases must be a list of place names")
            for key in ("context_path","boundary_path"):
                if value.get(key):value[key]=str((path.parent/value[key]).resolve())
            areas[identifier]=value
        return areas
    except (OSError,ValueError,KeyError,TypeError) as exc:
        raise HTTPException(503,"Study-area registry is invalid: "+str(exc)) from exc


def boundary_for(area):
    path=area.get("boundary_path")
    if not path:return None,None
    try:
        if Path(path).stat().st_size>3_000_000:raise ValueError("Boundary exceeds local geometry size limit")
        data=json.loads(Path(path).read_text());metadata=data.get("metadata",{})
        if data.get("type")!="FeatureCollection" or not data.get("features"):raise ValueError("Polygon FeatureCollection required")
        if not all(metadata.get(k) for k in ("name","source","license","boundary_type")):raise ValueError("Boundary provenance missing")
        if metadata["boundary_type"] not in ("administrative","analytical-study-area"):raise ValueError("Invalid boundary type")
        if metadata["boundary_type"]=="analytical-study-area" and not metadata.get("method"):raise ValueError("Analytical delineation method required")
        if data.get("crs") and data["crs"].get("properties",{}).get("name") not in ("EPSG:4326","urn:ogc:def:crs:OGC:1.3:CRS84"):raise ValueError("Boundary CRS must be WGS84")
        for feature in data["features"]:
            geometry=shape(feature["geometry"])
            if geometry.geom_type not in ("Polygon","MultiPolygon") or geometry.is_empty or not geometry.is_valid:raise ValueError("Invalid boundary geometry")
            w,s,e,n=geometry.bounds
            if not all(math.isfinite(v) for v in geometry.bounds) or not(-180<=w<=e<=180 and -90<=s<=n<=90):raise ValueError("Invalid boundary coordinates")
        if not any(shape(f["geometry"]).covers(Point(*area["center"])) for f in data["features"]):raise ValueError("Boundary does not contain registered study-area center")
        return data,metadata["source"]
    except (OSError,ValueError,KeyError,TypeError) as exc:return None,"Boundary unavailable: "+str(exc)


def public_area(area,include_boundary=False):
    result={k:area[k] for k in ("id","name","country","center","zoom") if k in area}
    result.update(study_area_id=area["id"],source="Registered study area",demo_supported=area["id"] in INITIAL)
    if include_boundary:
        result["boundary"],result["boundary_source"]=boundary_for(area)
    return result


def match_study_area(place):
    for area in study_areas().values():
        if area.get("osm_id") and str(area["osm_id"])==str(place.get("osm_id")) and area.get("osm_type")==place.get("osm_type"):
            return area["id"]
        names=[area["name"],*area.get("aliases",[])]
        if place.get("name","").casefold() not in [n.casefold() for n in names] or place.get("country","").casefold()!=area["country"].casefold():continue
        # Narrow name+coordinate matching only associates the existing registry entry.
        # It does not create a boundary or prove raster coverage at this location.
        if abs(place["center"][0]-area["center"][0])<.025 and abs(place["center"][1]-area["center"][1])<.025:return area["id"]
    return None
