import asyncio
import os
import tempfile

import pytest

from api import ask_routes as ar


def test_clean_favorites():
    raw = ["  今天  情绪怎么样 ", "", "今天 情绪怎么样", "x" * 300, None] + [f"问题{i}" for i in range(40)]
    out = ar.clean_favorites(raw)
    assert out[0] == "今天 情绪怎么样" and len(out[1]) == ar.FAV_LEN and len(out) == ar.FAV_MAX
    assert ar.clean_favorites("bad") == []


@pytest.fixture
def temp_db(monkeypatch):
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    monkeypatch.setattr("config.config.db_path", path)
    from database import init_db
    asyncio.run(init_db())
    yield path
    os.unlink(path)


def test_favorites_roundtrip(temp_db):
    assert asyncio.run(ar.get_favorites()) == {"favorites": []}
    asyncio.run(ar.put_favorites(ar.FavoritesBody(favorites=["a", "a", " b "])))
    assert asyncio.run(ar.get_favorites()) == {"favorites": ["a", "b"]}
