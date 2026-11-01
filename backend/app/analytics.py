"""Reproducible demonstration only. No satellite observations are simulated as real."""
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans, DBSCAN, AgglomerativeClustering
from sklearn.preprocessing import StandardScaler
from sklearn.decomposition import PCA
from sklearn.ensemble import IsolationForest, RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GroupKFold, cross_val_score

CITIES = {"meknes": (-5.554, 33.895), "fes": (-5.003, 34.035)}
YEARS = [2015, 2018, 2020, 2022, 2025]
FEATURES = ["ndvi", "ndbi", "population", "year"]
def demo(city):
    rng = np.random.default_rng(42 if city == "meknes" else 84)
    lon, lat = CITIES[city]
    rows = []
    for i in range(144):
        x, y = i % 12, i // 12
        green = rng.uniform(.15, .8)
        built = rng.uniform(.1, .7)
        for year in YEARS:
            t = (year - 2015) / 10
            ndvi = np.clip(green - .12*t + rng.normal(0,.03),0,1)
            ndbi = np.clip(built + .16*t,0,1)
            pop = 800 + built*10000
            lst = 27 + 9*ndbi - 7*ndvi + 1.8*t + rng.normal(0,.7)
            rows.append(dict(id=i,year=year,lon=lon+(x-6)*.008,lat=lat+(y-6)*.006,
                             ndvi=float(ndvi),ndbi=float(ndbi),population=pop,lst=float(lst)))
    return pd.DataFrame(rows)
def risk(df, weights):
    w = np.asarray(weights,float)
    w = w / w.sum()
    components = np.column_stack([np.clip((df.lst-20)/25,0,1),1-df.ndvi,df.ndbi,np.clip(df.population/15000,0,1)])
    return components @ w * 100
def geo(df):
    features=[]
    for r in df.to_dict("records"):
        x,y=r["lon"],r["lat"]
        ring=[[x,y],[x+.0076,y],[x+.0076,y+.0056],[x,y+.0056],[x,y]]
        features.append(dict(type="Feature",geometry=dict(type="Polygon",coordinates=[ring]),properties=r))
    return dict(type="FeatureCollection",features=features)
def experiment(df, features, algorithm, k, eps):
    X=StandardScaler().fit_transform(df[features])
    model={"kmeans":lambda:KMeans(n_clusters=k,random_state=42,n_init=10),
           "dbscan":lambda:DBSCAN(eps=eps,min_samples=5),
           "hierarchical":lambda:AgglomerativeClustering(n_clusters=k),
           "isolation":lambda:IsolationForest(random_state=42,contamination=.08)}[algorithm]()
    labels=model.fit_predict(X)
    points=PCA(n_components=2).fit_transform(X)
    return dict(labels=labels.tolist(),points=points.tolist(),profiles=df.assign(cluster=labels).groupby("cluster")[features].mean().round(3).reset_index().to_dict("records"),correlation=df[features].corr().fillna(0).round(3).to_dict())
def train(df):
    train=df[df.year<2025]; test=df[df.year==2025]
    results=[]; forest=None
    for name, model in [("Linear baseline",LinearRegression()),("Random forest",RandomForestRegressor(n_estimators=100,max_depth=9,random_state=42,n_jobs=1))]:
        cv=-cross_val_score(model,train[FEATURES],train.lst,groups=train.id,cv=GroupKFold(4),scoring="neg_mean_absolute_error").mean()
        model.fit(train[FEATURES],train.lst)
        pred=model.predict(test[FEATURES])
        results.append(dict(name=name,mae=mean_absolute_error(test.lst,pred),rmse=float(np.sqrt(mean_squared_error(test.lst,pred))),r2=r2_score(test.lst,pred),cv_mae=cv))
        if name=="Random forest": forest=model
    return forest,results
