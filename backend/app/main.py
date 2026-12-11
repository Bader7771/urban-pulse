import hashlib, io, json, logging, os
from datetime import datetime, timezone
from pathlib import Path
from functools import lru_cache
from fastapi import FastAPI, HTTPException, UploadFile, File, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.openapi.utils import get_openapi
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, Column, Integer, String, Text
from sqlalchemy.orm import declarative_base, Session
import pandas as pd
from shapely.geometry import shape
from .analytics import *
from .study_areas import study_areas, public_area

logging.basicConfig(level=logging.INFO)
app=FastAPI(title="UrbanPulse AI",version="0.2.0",docs_url="/api/docs",openapi_url="/api/openapi.json")
@app.get("/docs",include_in_schema=False)
def legacy_docs():return RedirectResponse("/api/docs")
app.add_middleware(CORSMiddleware,allow_origins=["http://localhost:5173"],allow_methods=["*"],allow_headers=["*"])
engine=create_engine(os.getenv("DATABASE_URL","sqlite:///./urbanpulse.db"))
Base=declarative_base()
class Dataset(Base):
    __tablename__="datasets"
    id=Column(Integer,primary_key=True)
    name=Column(String(255))
    metadata_json=Column(Text)
Base.metadata.create_all(engine)
class Mining(BaseModel):
    city:str="meknes"
    year:int=2025
    features:list[str]=Field(default=["lst","ndvi","ndbi","population"],min_length=2,max_length=4)
    algorithm:str="kmeans"
    k:int=Field(default=4,ge=2,le=10)
    eps:float=Field(default=.7,gt=0,le=10)
class Weights(BaseModel):
    weights:list[float]=Field(default=[.35,.3,.2,.15],min_length=4,max_length=4)
def frame(city,year=None):
    if city not in CITIES: raise HTTPException(404,"Unknown city")
    if year is not None and year not in YEARS: raise HTTPException(422,"Unsupported demonstration year")
    df=demo(city)
    return df if year is None else df[df.year==year].copy()
@app.get("/api/system/health")
def health():
    # Build from current registrations, including lazy routers in newer FastAPI.
    paths=get_openapi(title=app.title,version=app.version,routes=app.routes)["paths"]
    routes={name:"get" in paths.get("/api/geo/"+name,{}) for name in ("catalog","context")}
    return {"status":"ok" if all(routes.values()) else "degraded","application":"urbanpulse-ai","api_version":app.version,
            "source_fingerprint":SOURCE_FINGERPRINT,"import_target":__name__+":app",
            "geographic_routes":routes,"process_id":os.getpid(),"started_at":STARTED_AT,
            "source_changed_since_start":SOURCE_FINGERPRINT!=source_fingerprint(),
            "configuration":{"database_backend":engine.url.get_backend_name(),
                             "environmental_catalog_configured":bool(os.getenv("MAP_DATA_CATALOG")),
                             "study_area_registry_configured":bool(os.getenv("STUDY_AREA_REGISTRY"))},
            "mode":"synthetic analytics; separate geographic/observation catalog",
            "external_sources":"Inspect /api/geo/catalog for per-study-area availability"}
@app.get("/api/cities")
def cities(): return [public_area(area) for area in study_areas().values()]
@app.get("/api/overview")
def overview(city:str="meknes",year:int=2025):
    df=frame(city,year); df["risk"]=risk(df,[.35,.3,.2,.15])
    history=frame(city).groupby("year")[["lst","ndvi","ndbi"]].mean().reset_index()
    return dict(mode="SYNTHETIC DEMONSTRATION",count=len(df),year=year,lst=df.lst.mean(),ndvi=df.ndvi.mean(),ndbi=df.ndbi.mean(),risk=df.risk.mean(),history=history.to_dict("records"))
@app.get("/api/geo/areas")
def areas(city:str="meknes",year:int=2025):
    df=frame(city,year);df["risk"]=risk(df,[.35,.3,.2,.15])
    df["anomaly"]=IsolationForest(random_state=42,contamination=.08).fit_predict(df[["lst","ndvi","ndbi"]])
    return geo(df)
@app.get("/api/geo/layers")
def layers(): return {"layers":["lst","ndvi","ndbi","risk","population","anomaly"],"years":YEARS,"building_source":os.getenv("BUILDING_TILES_URL"),"terrain_source":os.getenv("TERRAIN_TILES_URL")}
@app.get("/api/heat/analysis")
def heat(city:str="meknes",year:int=2025):
    df=frame(city,year); threshold=df.lst.mean()+1.5*df.lst.std()
    return {"threshold":threshold,"hotspots":df[df.lst>threshold].to_dict("records"),"correlation":df.lst.corr(df.ndvi),"records":df.to_dict("records")}
@app.get("/api/heat/history")
def history(city:str="meknes"): return overview(city)["history"]
@app.get("/api/urban-expansion/analysis")
def expansion(city:str="meknes"):
    df=frame(city); return {"mode":"Synthetic index change; not classified satellite area","history":df.groupby("year")[["ndbi","ndvi"]].mean().reset_index().to_dict("records")}
@app.post("/api/environmental-risk/analysis")
def vulnerability(body:Weights,city:str="meknes",year:int=2025):
    if any(x<0 or not np.isfinite(x) for x in body.weights) or sum(body.weights)<=0: raise HTTPException(422,"Weights must be finite, nonnegative and have positive sum")
    df=frame(city,year);df["risk"]=risk(df,body.weights)
    return {"method":"Custom demonstration index, not official risk","weights":(np.array(body.weights)/sum(body.weights)).tolist(),"areas":geo(df)}
@app.post("/api/mining/clustering")
def mining(body:Mining):
    if body.algorithm not in ["kmeans","dbscan","hierarchical","isolation"] or any(f not in ["lst","ndvi","ndbi","population"] for f in body.features) or len(set(body.features))<2: raise HTTPException(422,"Unsupported algorithm or features")
    return experiment(frame(body.city,body.year),body.features,body.algorithm,body.k,body.eps)
@lru_cache
def fitted(city): return train(frame(city))
@app.get("/api/models")
def models(city:str="meknes"):
    _,metrics=fitted(city)
    return {"mode":"Synthetic validation only; no real-world accuracy claim","split":"Train 2015–2022; holdout 2025; grouped spatial-cell CV","metrics":metrics}
@app.get("/api/models/{model_id}/metrics")
def metrics(model_id:int,city:str="meknes"):
    if model_id not in [0,1]: raise HTTPException(404,"Model not found")
    return models(city)["metrics"][model_id]
class Prediction(BaseModel):
    city:str="meknes"
    cell:int=Field(default=0,ge=0,le=143)
@app.post("/api/prediction/heat")
def predict(body:Prediction):
    model,_=fitted(body.city)
    row=frame(body.city,2025).iloc[[body.cell]]
    return {"id":f"{body.city}-{body.cell}","prediction":float(model.predict(row[FEATURES])[0]),"mode":"2025 synthetic holdout estimate, not a future forecast"}
@app.get("/api/explainability/{prediction_id}")
def explain(prediction_id:str):
    try: city,cell=prediction_id.split("-"); cell=int(cell)
    except ValueError: raise HTTPException(422,"Expected city-cell")
    if cell not in range(144): raise HTTPException(422,"Cell outside range")
    import shap
    model,_=fitted(city); row=frame(city,2025).iloc[[cell]][FEATURES]
    e=shap.TreeExplainer(model)(row)
    return {"features":FEATURES,"values":row.iloc[0].tolist(),"contributions":e.values[0].tolist(),"base":float(e.base_values[0]),"prediction":float(model.predict(row)[0])}
@app.get("/api/datasets")
def datasets(offset:int=Query(0,ge=0),limit:int=Query(50,ge=1,le=100)):
    with Session(engine) as session:
        return [{"id":d.id,"name":d.name,**json.loads(d.metadata_json)} for d in session.query(Dataset).offset(offset).limit(limit)]
@app.post("/api/datasets/upload",status_code=201)
async def upload(file:UploadFile=File(...)):
    raw=await file.read(5_000_001)
    if len(raw)>5_000_000: raise HTTPException(413,"Maximum upload is 5 MB")
    try:
        if (file.filename or "").lower().endswith(".csv"): df=pd.read_csv(io.BytesIO(raw)); invalid=0
        else:
            data=json.loads(raw)
            if data.get("type")!="FeatureCollection": raise ValueError("Expected GeoJSON FeatureCollection in WGS84")
            invalid=0
            for f in data["features"]:
                g=shape(f["geometry"]); bounds=g.bounds
                if not g.is_valid or g.is_empty or bounds[0]<-180 or bounds[2]>180 or bounds[1]<-90 or bounds[3]>90: invalid+=1
            df=pd.DataFrame([f["properties"] for f in data["features"]])
        if df.empty: raise ValueError("Dataset has no rows")
        report={"rows":len(df),"missing":df.isna().sum().to_dict(),"duplicates":int(df.duplicated().sum()),"invalid_geometries":invalid,"preview":json.loads(df.head(5).to_json(orient="records")),"status":"inspected only; not used in synthetic analyses","origin":"user upload"}
        with Session(engine) as s:
            d=Dataset(name=file.filename,metadata_json=json.dumps(report));s.add(d);s.commit()
        return report
    except (ValueError,KeyError,TypeError) as e: raise HTTPException(422,str(e))

# Separate real geography from legacy synthetic analytics without changing existing APIs.
from .geography import router as geography_router
app.include_router(geography_router)

# Captured at import, so a stale process reports its loaded revision rather than current disk bytes.
def source_fingerprint():
    return hashlib.sha256(Path(__file__).read_bytes()+Path(__file__).with_name("geography.py").read_bytes()).hexdigest()
SOURCE_FINGERPRINT=source_fingerprint()
STARTED_AT=datetime.now(timezone.utc).isoformat()
logging.getLogger(__name__).info("UrbanPulse backend pid=%s target=%s fingerprint=%s geographic_routes=%s",os.getpid(),__name__+":app",SOURCE_FINGERPRINT,health()["geographic_routes"])

from .simulation import router as simulation_router
app.include_router(simulation_router)
from .spatial_analysis import router as spatial_analysis_router
app.include_router(spatial_analysis_router)
from .terrain import router as terrain_router
app.include_router(terrain_router)
from .prediction import router as prediction_router
app.include_router(prediction_router)
