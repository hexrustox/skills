import time


class SystemClock:
    def now(self) -> float:
        return time.monotonic()


class Cache:
    def __init__(self, clock=None, ttl_seconds: int = 60) -> None:
        self._clock = clock or SystemClock()
        self._ttl_seconds = ttl_seconds
        self._entries = {}

    def set(self, key: str, value: str) -> None:
        self._entries[key] = (value, self._clock.now())

    def get(self, key: str):
        value, stored_at = self._entries[key]
        if self._clock.now() - stored_at >= self._ttl_seconds:
            return None
        return value
