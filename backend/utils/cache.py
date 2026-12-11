"""Bounded, thread-safe TTL cache with coalescing of identical in-flight calls."""
from collections import OrderedDict
from copy import deepcopy
from threading import RLock
from time import monotonic


class ResultCache:
    def __init__(self, maxsize=128, ttl=120):
        self.maxsize, self.ttl = maxsize, ttl
        self._values = OrderedDict()
        # Fixed lock stripes avoid leaking a lock per distinct question.
        self._stripes = [RLock() for _ in range(32)]
        self._lock = RLock()

    def get_or_compute(self, key, compute):
        with self._stripes[hash(key) % len(self._stripes)]:
            with self._lock:
                cached = self._values.get(key)
                if cached and cached[0] > monotonic():
                    self._values.move_to_end(key)
                    return deepcopy(cached[1]), True
            value = compute()  # Exceptions are never cached.
            with self._lock:
                self._values[key] = (monotonic() + self.ttl, deepcopy(value))
                self._values.move_to_end(key)
                while len(self._values) > self.maxsize:
                    self._values.popitem(last=False)
            return value, False
