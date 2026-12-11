"""Validated spatial models of Landsat land-surface-temperature anomalies.

Target
  LST anomaly (°C) = pixel LST − mean LST of all valid municipal pixels of the same scene.
  Absolute LST changes with each day's weather; the anomaly (intra-urban heat pattern) is what
  surface descriptors can explain and what transfers between acquisition dates.

Features (all real, co-registered to the 30 m Landsat grid, EPSG:32630)
  ndvi, ndbi (same Landsat scene), elevation_m, slope_deg (Copernicus DEM GLO-30, bilinear),
  population_density (WorldPop R2025A, people/km², nearest-neighbour).

Validation
  1. Spatial block cross-validation on the training scene (1 km blocks, GroupKFold k=5) — guards
     against spatial autocorrelation inflating scores.
  2. Temporal holdout: the model trained on the training scene predicts a later, unseen scene from
     that scene's own features and is scored against the observed anomaly.

Outputs are registered as status "predicted" and are never shown as observations.
"""
from __future__ import annotations

import datetime
import json
import math
from pathlib import Path

import numpy as np

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
CATALOG = DATA_DIR / "catalogs" / "environmental.json"
FEATURES = ["ndvi", "ndbi", "elevation_m", "slope_deg", "population_density"]
MODEL_VERSION = "lst-anomaly-v1"
BLOCK_M = 1000.0


def catalog():
    return json.loads(CATALOG.read_text()) if CATALOG.exists() else {"layers": {}}


def landsat_periods(city):
    periods = catalog().get("layers", {}).get(city, {}).get("lst", {}).get("periods", {})
    return sorted(int(year) for year in periods)


def resample_to(path, crs, transform, shape, method="bilinear", band=1):
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.warp import reproject
    destination = np.full(shape, np.nan, dtype="float32")
    with rasterio.open(path) as src:
        reproject(rasterio.band(src, band), destination, src_transform=src.transform, src_crs=src.crs, src_nodata=src.nodata,
                  dst_transform=transform, dst_crs=crs, dst_nodata=np.nan, resampling=getattr(Resampling, method))
    return destination


def stack(city, year):
    """Feature/target arrays on the Landsat grid for one catalogued year."""
    import rasterio
    layers = catalog()["layers"][city]
    lst_entry = layers["lst"]["periods"][str(year)]
    with rasterio.open(lst_entry["sample_path"]) as src:
        lst = src.read(1, masked=True).filled(np.nan).astype("float64") - 273.15
        crs, transform, shape = src.crs, src.transform, (src.height, src.width)
    ndvi = resample_to(layers["ndvi"]["periods"][str(year)]["sample_path"], crs, transform, shape, "nearest")
    ndbi = resample_to(layers["ndbi"]["periods"][str(year)]["sample_path"], crs, transform, shape, "nearest")
    terrain = DATA_DIR / "processed" / city / "terrain"
    elevation = resample_to(terrain / "elevation.tif", crs, transform, shape, "bilinear")
    slope = resample_to(terrain / "slope.tif", crs, transform, shape, "bilinear")
    pop_year = 2020  # only validated WorldPop release (see catalogs/worldpop-r2025a-rejection.json)
    population = resample_to(DATA_DIR / "processed" / city / "population" / f"population_density_{pop_year}.tif", crs, transform, shape, "nearest")
    X = np.stack([ndvi, ndbi, elevation, slope, population], axis=-1)
    anomaly = lst - np.nanmean(lst)
    valid = np.isfinite(anomaly) & np.isfinite(X).all(axis=-1)
    return {"X": X, "lst": lst, "anomaly": anomaly, "valid": valid, "crs": crs, "transform": transform, "shape": shape,
            "scene_mean_c": float(np.nanmean(lst)), "product_id": lst_entry["product_id"], "acquired_at": lst_entry["acquired_at"],
            "population_year": pop_year}


def block_groups(transform, shape):
    rows, cols = np.indices(shape)
    x = transform.c + (cols + 0.5) * transform.a
    y = transform.f + (rows + 0.5) * transform.e
    return (np.floor(x / BLOCK_M).astype(int) * 100000 + np.floor(y / BLOCK_M).astype(int))


def models():
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.linear_model import LinearRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from xgboost import XGBRegressor
    return {
        "linear_regression": make_pipeline(StandardScaler(), LinearRegression()),
        "random_forest": RandomForestRegressor(n_estimators=160, max_depth=16, min_samples_leaf=5, max_features=0.6, n_jobs=4, random_state=42),
        "xgboost": XGBRegressor(n_estimators=400, max_depth=6, learning_rate=0.05, subsample=0.8, colsample_bytree=0.8,
                                min_child_weight=5, n_jobs=4, random_state=42, verbosity=0),
    }


def scores(y, p):
    from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
    return {"mae": float(mean_absolute_error(y, p)), "rmse": float(math.sqrt(mean_squared_error(y, p))), "r2": float(r2_score(y, p)),
            "bias": float(np.mean(p - y)), "n": int(len(y))}


def train_city(city, train_year=None, test_year=None, log=print):
    import joblib
    from sklearn.base import clone
    from sklearn.model_selection import GroupKFold

    years = landsat_periods(city)
    if len(years) < 2:
        raise ValueError(f"{city}: at least two catalogued Landsat acquisitions are required (have {years})")
    test_year = test_year or years[-1]
    train_year = train_year or max(y for y in years if y < test_year)
    train, test = stack(city, train_year), stack(city, test_year)
    Xtr, ytr = train["X"][train["valid"]], train["anomaly"][train["valid"]]
    groups = block_groups(train["transform"], train["shape"])[train["valid"]]
    Xte, yte = test["X"][test["valid"]], test["anomaly"][test["valid"]]
    log(f"[{city}] train {train_year} ({len(ytr)} px) → test {test_year} ({len(yte)} px)")
    results, fitted, cv_residuals = {}, {}, {}
    for name, estimator in models().items():
        cv_pred = np.empty_like(ytr)
        for fold, (a, b) in enumerate(GroupKFold(n_splits=5).split(Xtr, ytr, groups)):
            model = clone(estimator).fit(Xtr[a], ytr[a])
            cv_pred[b] = model.predict(Xtr[b])
        final = clone(estimator).fit(Xtr, ytr)
        holdout = final.predict(Xte)
        results[name] = {"spatial_cv": scores(ytr, cv_pred), "temporal_holdout": scores(yte, holdout)}
        fitted[name], cv_residuals[name] = final, ytr - cv_pred
        log(f"  {name}: CV RMSE {results[name]['spatial_cv']['rmse']:.2f} R² {results[name]['spatial_cv']['r2']:.2f} | "
            f"holdout RMSE {results[name]['temporal_holdout']['rmse']:.2f} R² {results[name]['temporal_holdout']['r2']:.2f}")
    best = min(results, key=lambda k: results[k]["spatial_cv"]["rmse"])  # selection never uses the holdout
    model = fitted[best]
    # Prediction surface for the holdout scene + uncertainty.
    full = np.full(test["shape"], np.nan)
    full[test["valid"]] = model.predict(Xte)
    per_model = np.stack([_predict(fitted[k], test) for k in fitted])
    disagreement = np.nanstd(per_model, axis=0)
    q90 = float(np.quantile(np.abs(cv_residuals[best]), 0.9))  # split-conformal-style 90% half-width from spatial CV
    residual = test["anomaly"] - full
    # SHAP on a fixed random sample of the training pixels (tree models only).
    import shap
    explain_name = best if best != "linear_regression" else "xgboost"
    rng = np.random.default_rng(42)
    sample = Xtr[rng.choice(len(Xtr), size=min(2000, len(Xtr)), replace=False)]
    explainer = shap.TreeExplainer(fitted[explain_name])
    shap_values = explainer.shap_values(sample)
    shap_summary = {f: float(np.abs(shap_values[:, i]).mean()) for i, f in enumerate(FEATURES)}
    shap_direction = {f: float(np.corrcoef(sample[:, i], shap_values[:, i])[0, 1]) if np.std(sample[:, i]) > 0 else 0.0 for i, f in enumerate(FEATURES)}
    # Persist.
    out = DATA_DIR / "processed" / city / "predictions" / f"{MODEL_VERSION}-{train_year}-{test_year}"
    out.mkdir(parents=True, exist_ok=True)
    for name, estimator in fitted.items():
        joblib.dump(estimator, out / f"{name}.joblib")
    _write(out / "prediction.tif", full, test, "°C", "Predicted LST anomaly (model estimate)")
    _write(out / "uncertainty.tif", disagreement, test, "°C", "Std. dev. across LR/RF/XGBoost predictions")
    _write(out / "residual.tif", residual, test, "°C", "Observed − predicted LST anomaly (holdout)")
    trained_at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    report = {"city": city, "model_version": MODEL_VERSION, "trained_at": trained_at, "target": "LST anomaly (°C) relative to the municipal scene mean",
              "features": FEATURES, "train": {"year": train_year, "product_id": train["product_id"], "acquired_at": train["acquired_at"], "pixels": int(len(ytr)),
              "scene_mean_c": train["scene_mean_c"], "population_year": train["population_year"]},
              "test": {"year": test_year, "product_id": test["product_id"], "acquired_at": test["acquired_at"], "pixels": int(len(yte)),
                       "scene_mean_c": test["scene_mean_c"], "population_year": test["population_year"]},
              "validation": {"spatial_cv": f"GroupKFold k=5 over {BLOCK_M:.0f} m blocks on the {train_year} scene",
                             "temporal_holdout": f"Model fitted on {train_year}, evaluated on the unseen {test_year} scene", "model_selection": "lowest spatial-CV RMSE (holdout not used for selection)"},
              "results": results, "selected_model": best, "prediction_interval_90_c": q90,
              "shap": {"model": explain_name, "mean_abs_shap_c": shap_summary, "direction_correlation": shap_direction, "sample_size": int(len(sample))},
              "limitations": ["Explains intra-urban LST anomalies on two summer dates; not a forecast of future temperatures.",
                              "Copernicus DEM is a surface model (includes buildings).", "WorldPop is itself a modelled estimate.",
                              "Associations, not causal effects; SHAP describes model behaviour."],
              "paths": {k: str(out / f"{k}.tif") for k in ("prediction", "uncertainty", "residual")}}
    (out / "report.json").write_text(json.dumps(report, indent=2))
    register(city, test_year, out, report, test)
    return report


def _predict(model, data):
    result = np.full(data["shape"], np.nan)
    result[data["valid"]] = model.predict(data["X"][data["valid"]])
    return result


def _write(path, values, grid, unit, description):
    import rasterio
    profile = {"driver": "GTiff", "width": grid["shape"][1], "height": grid["shape"][0], "count": 1, "dtype": "float32", "crs": grid["crs"],
               "transform": grid["transform"], "nodata": -9999.0, "compress": "deflate", "predictor": 3, "tiled": True, "blockxsize": 256, "blockysize": 256}
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(np.where(np.isfinite(values), values, -9999.0).astype("float32"), 1)
        dst.set_band_unit(1, unit)
        dst.set_band_description(1, description)
        dst.update_tags(data_kind="model-prediction", model_version=MODEL_VERSION, units=unit)


def register(city, year, out, report, test):
    import tempfile
    from rasterio.warp import transform_bounds
    from .palettes import CHANGE_COLORS
    best = report["selected_model"]
    holdout, cv = report["results"][best]["temporal_holdout"], report["results"][best]["spatial_cv"]
    h, w = test["shape"]
    t = test["transform"]
    bounds = list(transform_bounds(test["crs"], "EPSG:4326", t.c, t.f + h * t.e, t.c + w * t.a, t.f, densify_pts=21))
    limit = float(max(abs(np.nanpercentile(test["anomaly"], 2)), abs(np.nanpercentile(test["anomaly"], 98))))
    entry = {"type": "raster", "tiles": [f"/api/geo/tiles/predictions/{year}/{{z}}/{{x}}/{{y}}.png?city={city}"], "tile_size": 256,
             "sample_path": str((out / "prediction.tif").resolve()), "band": 1, "status": "predicted", "data_status": "predicted",
             "origin": f"UrbanPulse {best.replace('_', ' ')} ({MODEL_VERSION})", "attribution": "Model estimate from Landsat C2 L2, Copernicus DEM and WorldPop inputs",
             "acquired_at": test["acquired_at"], "data_kind": "model-prediction", "product_id": f"{MODEL_VERSION}-{report['train']['year']}-{year}",
             "model_id": best, "model_version": MODEL_VERSION, "prediction_period": f"{test['acquired_at'][:10]} acquisition conditions (temporal holdout)",
             "input_features": FEATURES, "crs": str(test["crs"]), "resolution": [30.0, 30.0], "resolution_unit": "m", "unit": "°C",
             "range": [-limit, limit], "colors": CHANGE_COLORS, "display_range_method": "Symmetric ±98th-percentile |observed anomaly|",
             "method": f"{best.replace('_', ' ')} trained on the {report['train']['year']} scene to predict LST anomaly (°C vs municipal mean) from {', '.join(FEATURES)}",
             "validation": {"status": "validated", "method": report["validation"]["spatial_cv"] + "; " + report["validation"]["temporal_holdout"]},
             "evaluation_metrics": {"holdout_mae_c": holdout["mae"], "holdout_rmse_c": holdout["rmse"], "holdout_r2": holdout["r2"],
                                    "spatial_cv_mae_c": cv["mae"], "spatial_cv_rmse_c": cv["rmse"], "spatial_cv_r2": cv["r2"],
                                    "prediction_interval_90_c": report["prediction_interval_90_c"]},
             "quality": {"valid_percent": 100.0 * float(test["valid"].sum()) / test["valid"].size, "missing_pixels": int((~test["valid"]).sum())},
             "processing_version": MODEL_VERSION, "report_path": str((out / "report.json").resolve()),
             "uncertainty_path": str((out / "uncertainty.tif").resolve()), "residual_path": str((out / "residual.tif").resolve()), "bounds": bounds}
    unc = np.nanpercentile(_read(out / "uncertainty.tif"), 98)
    res = np.nanpercentile(np.abs(_read(out / "residual.tif")), 98)
    from .palettes import CHANGE_COLORS as diverging
    variants = {"predictions": entry,
                "prediction_uncertainty": {**entry, "sample_path": str((out / "uncertainty.tif").resolve()), "range": [0.0, float(max(unc, 0.1))],
                                           "colors": ["#f7fcf5", "#c7e9c0", "#74c476", "#238b45", "#00441b"],
                                           "tiles": [f"/api/geo/tiles/prediction_uncertainty/{year}/{{z}}/{{x}}/{{y}}.png?city={city}"],
                                           "method": "Standard deviation of the linear-regression, random-forest and XGBoost predictions (model disagreement)",
                                           "display_range_method": "0 to 98th percentile"},
                "prediction_residual": {**entry, "sample_path": str((out / "residual.tif").resolve()), "range": [-float(res), float(res)], "colors": diverging,
                                        "tiles": [f"/api/geo/tiles/prediction_residual/{year}/{{z}}/{{x}}/{{y}}.png?city={city}"],
                                        "method": "Observed holdout LST anomaly minus predicted anomaly (validation residual)",
                                        "display_range_method": "Symmetric ±98th-percentile |residual|"}}
    data = catalog()
    for theme, value in variants.items():
        data.setdefault("layers", {}).setdefault(city, {}).setdefault(theme, {}).setdefault("periods", {})[str(year)] = value
    with tempfile.NamedTemporaryFile("w", dir=CATALOG.parent, suffix=".json", delete=False) as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
    Path(stream.name).replace(CATALOG)


def _read(path):
    import rasterio
    with rasterio.open(path) as src:
        return src.read(1, masked=True).filled(np.nan)


def latest_report(city):
    root = DATA_DIR / "processed" / city / "predictions"
    reports = sorted(root.glob("*/report.json"), key=lambda p: p.stat().st_mtime) if root.exists() else []
    return (json.loads(reports[-1].read_text()), reports[-1].parent) if reports else (None, None)


def explain_point(city, lon, lat):
    """SHAP contributions for one pixel of the holdout scene."""
    import joblib
    import rasterio
    import shap
    from rasterio.warp import transform as warp
    report, folder = latest_report(city)
    if not report:
        return None
    test = stack(city, report["test"]["year"])
    xs, ys = warp("EPSG:4326", test["crs"], [lon], [lat])
    col, row = ~test["transform"] * (xs[0], ys[0])
    row, col = int(math.floor(row)), int(math.floor(col))
    if not (0 <= row < test["shape"][0] and 0 <= col < test["shape"][1]) or not test["valid"][row, col]:
        return {"available": False, "reason": "Outside the modelled municipal pixels or masked input"}
    x = test["X"][row, col][None, :]
    name = report["shap"]["model"]
    model = joblib.load(folder / f"{name}.joblib")
    values = shap.TreeExplainer(model)(x)
    selected = joblib.load(folder / f"{report['selected_model']}.joblib")
    return {"available": True, "model": name, "selected_model": report["selected_model"], "features": FEATURES,
            "values": [float(v) for v in x[0]], "contributions_c": [float(v) for v in values.values[0]], "base_value_c": float(np.ravel(values.base_values)[0]),
            "explained_model_prediction_c": float(model.predict(x)[0]), "selected_model_prediction_c": float(selected.predict(x)[0]),
            "observed_anomaly_c": float(test["anomaly"][row, col]), "observed_lst_c": float(test["lst"][row, col]),
            "scene_mean_c": test["scene_mean_c"], "pixel": [row, col], "acquired_at": test["acquired_at"]}


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------
import threading
from fastapi import APIRouter, HTTPException, Query

router = APIRouter(prefix="/api/models/lst", tags=["Predictive analysis (real data)"])
_jobs: dict = {}
_lock = threading.Lock()


@router.get("")
def model_report(city: str = "meknes"):
    report, _ = latest_report(city)
    job = _jobs.get(city)
    return {"city": city, "trained": bool(report), "report": report, "job": job, "available_years": landsat_periods(city),
            "notice": None if report else "No model has been trained and validated for this city yet."}


@router.post("/train")
def train(city: str = "meknes"):
    if city not in ("meknes", "fes"):
        raise HTTPException(404, "Unknown study area")
    if len(landsat_periods(city)) < 2:
        raise HTTPException(409, "At least two processed Landsat acquisitions are required")
    with _lock:
        if (_jobs.get(city) or {}).get("status") == "running":
            return _jobs[city]
        _jobs[city] = {"status": "running", "started_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "log": []}

    def run():
        try:
            report = train_city(city, log=lambda line: _jobs[city]["log"].append(line))
            _jobs[city].update(status="completed", finished_at=datetime.datetime.now(datetime.timezone.utc).isoformat(), selected_model=report["selected_model"])
        except Exception as exc:  # surfaced to the UI, never hidden
            _jobs[city].update(status="failed", error=f"{type(exc).__name__}: {exc}")
    threading.Thread(target=run, daemon=True).start()
    return _jobs[city]


@router.get("/explain")
def explain(city: str = "meknes", lon: float = Query(..., ge=-180, le=180), lat: float = Query(..., ge=-90, le=90)):
    result = explain_point(city, lon, lat)
    if result is None:
        raise HTTPException(409, "No trained and validated model for this city")
    return result


@router.get("/sample")
def sample_layers(city: str = "meknes", lon: float = Query(..., ge=-180, le=180), lat: float = Query(..., ge=-90, le=90)):
    """Prediction, uncertainty and residual at one location (all model outputs, labelled)."""
    import rasterio
    from rasterio.warp import transform as warp
    report, folder = latest_report(city)
    if not report:
        raise HTTPException(409, "No trained and validated model for this city")
    result = {"status": "predicted", "unit": "°C", "model_version": report["model_version"], "selected_model": report["selected_model"]}
    for key in ("prediction", "uncertainty", "residual"):
        with rasterio.open(folder / f"{key}.tif") as src:
            xs, ys = warp("EPSG:4326", src.crs, [lon], [lat])
            value = None
            if src.bounds.left <= xs[0] < src.bounds.right and src.bounds.bottom < ys[0] <= src.bounds.top:
                raw = next(src.sample([(xs[0], ys[0])], masked=True))[0]
                value = None if np.ma.is_masked(raw) else float(raw)
            result[key] = value
    result["prediction_interval_90_c"] = report["prediction_interval_90_c"]
    return result
