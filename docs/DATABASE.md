# Database
db/001_init.sql initializes PostGIS and relational research entities. Geographic areas use MultiPolygon EPSG:4326; city centers use Point EPSG:4326; area geometry has a GiST index. Raster metadata references external artifacts instead of storing binary images.

Datasets contain uploaded quality reports and preview rows. Other tables establish the intended model but are not yet connected to persistence services. SQLite fallback contains datasets only. SQLAlchemy creates this table on startup. Initial SQL is idempotent but does not upgrade existing schemas; add Alembic versioned migrations before production.

No database contains real environmental measurements by default.
