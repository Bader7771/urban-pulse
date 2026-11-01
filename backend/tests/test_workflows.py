import numpy as np
from fastapi.testclient import TestClient
from app.main import app
from app.analytics import demo, risk, train, FEATURES
from app.raster import normalized_difference, landsat_temperature
client=TestClient(app)
def test_api_and_geometry():
    assert client.get("/api/system/health").status_code==200
    data=client.get("/api/geo/areas").json()
    assert len(data["features"])==144
    for f in data["features"]:
        ring=f["geometry"]["coordinates"][0]
        assert ring[0]==ring[-1]
        assert all(-180<=x<=180 and -90<=y<=90 for x,y in ring)
    assert client.get("/api/geo/areas?city=unknown").status_code==404
    assert client.get("/api/overview?year=2024").status_code==422
def test_reproducible_and_risk():
    df=demo("meknes")
    assert df.equals(demo("meknes"))
    r=risk(df,[.35,.3,.2,.15])
    assert np.all((r>=0)&(r<=100))
    assert client.post("/api/environmental-risk/analysis",json={"weights":[0,0,0,0]}).status_code==422
def test_raster():
    assert np.isclose(normalized_difference([.8],[.2])[0],.6)
    assert np.isnan(normalized_difference([0],[0])[0])
    assert np.isnan(landsat_temperature([40000],[8])[0])
    assert np.isclose(landsat_temperature([40000],[0])[0],12.5708)
def test_clustering():
    r=client.post("/api/mining/clustering",json={"algorithm":"kmeans","k":3})
    assert r.status_code==200
    assert len(set(r.json()["labels"]))==3
def test_evaluation_and_shap():
    r=client.get("/api/models").json()
    assert len(r["metrics"])==2
    assert all(np.isfinite(m["mae"]) and m["mae"]>=0 for m in r["metrics"])
    e=client.get("/api/explainability/meknes-0").json()
    assert np.isclose(e["base"]+sum(e["contributions"]),e["prediction"],atol=1e-5)
def test_upload():
    r=client.post("/api/datasets/upload",files={"file":("test.csv",b"a,b\n1,2\n1,2\n","text/csv")})
    assert r.status_code==201
    assert r.json()["duplicates"]==1
    assert client.post("/api/datasets/upload",files={"file":("bad.json",b'{}')}).status_code==422
