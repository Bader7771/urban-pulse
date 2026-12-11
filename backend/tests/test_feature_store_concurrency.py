"""Vector tiles are rendered from FastAPI's thread pool; the store must be safe under concurrent requests."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.feature_store import FeatureStore, render_vector_tile
from app.geography import store_path

# Low-zoom tiles over Meknes with many polygons (these failed intermittently with a shared connection).
TILES = [(12, 1983, 1637), (12, 1983, 1638), (12, 1985, 1637), (13, 3968, 3275), (13, 3969, 3274), (13, 3970, 3274)]


def test_concurrent_tile_rendering_matches_sequential():
    path = store_path("meknes")
    if not path.exists():
        pytest.skip("Meknes OSM feature store not built")
    store = FeatureStore(str(path))
    sequential = [render_vector_tile(store, *t) for t in TILES]
    with ThreadPoolExecutor(8) as pool:
        for _ in range(3):
            assert list(pool.map(lambda t: render_vector_tile(store, *t), TILES)) == sequential
    assert any(sequential)
