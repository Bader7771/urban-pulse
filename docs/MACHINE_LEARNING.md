# Machine learning
Models: LinearRegression baseline and RandomForestRegressor with 100 trees, max depth 9, seed 42. Predictors: NDVI, NDBI, population, year. Target: synthetic LST. Training observations end in 2022; 2025 is held out. Four-fold GroupKFold groups by grid cell within training. Report MAE, RMSE, R² and grouped CV MAE.

No hardcoded accuracy. Temporal extrapolation is particularly unsuitable for tree models; outputs are holdout estimates, never reliable future forecasts. Synthetic labels obey the same generator in both splits, so good scores cannot demonstrate real-world skill. No supervised vulnerability or expansion model is trained without reference labels.

TreeExplainer returns base value and signed contributions for a selected holdout cell. Test checks their additive consistency. No causal interpretation. Model training and explanation run on a bounded 720-row fixture, cached in memory. Persist artifacts, versions, feature schema and data hashes before real deployment.

Official estimator documentation: https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.RandomForestRegressor.html

## UI selection integrity

Predictive Analytics and AI Explainability now share an explicit synthetic 2025 sample selector. SHAP fetches a prediction ID for that city/sample before requesting its explanation. A clicked synthetic anomaly is linked only when it is the same supported city and 2025 holdout with a valid fixture ID. OSM IDs, real raster pixels and other periods are never converted to ML fixture indices. Other cities show unavailable analytical states, not fallback accuracy scores. Generic predicted map layers require sourced catalog products and documented model identity; they are not manufactured by searching for a city.
