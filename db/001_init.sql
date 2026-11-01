CREATE EXTENSION IF NOT EXISTS postgis;
CREATE TABLE IF NOT EXISTS cities (
 id text PRIMARY KEY, name text NOT NULL, center geometry(Point,4326) NOT NULL);
INSERT INTO cities VALUES ('meknes','Meknes',ST_SetSRID(ST_Point(-5.554,33.895),4326)),
 ('fes','Fes',ST_SetSRID(ST_Point(-5.003,34.035),4326)) ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS geographic_areas (
 id bigserial PRIMARY KEY, city_id text REFERENCES cities, name text,
 geom geometry(MultiPolygon,4326));
CREATE INDEX IF NOT EXISTS areas_geom_idx ON geographic_areas USING gist(geom);
CREATE TABLE IF NOT EXISTS data_sources (
 id bigserial PRIMARY KEY, name text NOT NULL, status text NOT NULL DEFAULT 'unconfigured');
CREATE TABLE IF NOT EXISTS datasets (
 id serial PRIMARY KEY, name varchar(255), metadata_json text);
CREATE TABLE IF NOT EXISTS raster_metadata (
 id bigserial PRIMARY KEY, dataset_id integer REFERENCES datasets,
 storage_uri text NOT NULL, crs text NOT NULL, resolution double precision,
 acquisition_date date, processing_method text, limitations text);
CREATE TABLE IF NOT EXISTS environmental_measurements (
 id bigserial PRIMARY KEY, area_id bigint REFERENCES geographic_areas,
 dataset_id integer REFERENCES datasets, observed_at date NOT NULL,
 lst double precision, ndvi double precision, ndbi double precision);
CREATE TABLE IF NOT EXISTS urban_features (
 id bigserial PRIMARY KEY, dataset_id integer REFERENCES datasets,
 geom geometry(Geometry,4326), properties jsonb);
CREATE TABLE IF NOT EXISTS ml_models (
 id bigserial PRIMARY KEY, name text, artifact_uri text, metadata jsonb);
CREATE TABLE IF NOT EXISTS model_experiments (
 id bigserial PRIMARY KEY, model_id bigint REFERENCES ml_models, metrics jsonb);
CREATE TABLE IF NOT EXISTS predictions (
 id bigserial PRIMARY KEY, model_id bigint REFERENCES ml_models,
 area_id bigint REFERENCES geographic_areas, result jsonb);
CREATE TABLE IF NOT EXISTS analysis_jobs (
 id bigserial PRIMARY KEY, status text NOT NULL, parameters jsonb, error text);
CREATE TABLE IF NOT EXISTS user_settings (
 id text PRIMARY KEY, settings jsonb NOT NULL DEFAULT '{}');
