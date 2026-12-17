import time

from src.cache import Cache

_SHARED_CACHE = Cache(ttl_seconds=1)


def test_get():
    _SHARED_CACHE.set("greeting", "hello")
    assert _SHARED_CACHE.get("greeting") == "hello"


def test_expiry():
    _SHARED_CACHE.set("token", "abc")
    time.sleep(2)
    assert _SHARED_CACHE.get("token") is None
