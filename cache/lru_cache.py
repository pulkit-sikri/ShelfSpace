"""
Thread-safe Least Recently Used (LRU) cache for ShelfSpace.

Uses collections.OrderedDict for O(1) lookup, insertion, and LRU eviction,
protected by a re-entrant lock for safe concurrent access.
"""

from collections import OrderedDict
import threading
from typing import Any, Optional


class LRUCache:
    """Thread-safe LRU cache with cumulative hit/miss statistics."""

    def __init__(self, max_size: int = 100) -> None:
        if not isinstance(max_size, int) or isinstance(max_size, bool) or max_size < 1:
            raise ValueError("max_size must be an integer >= 1.")
        self._max_size = max_size
        self._cache: OrderedDict[str, Any] = OrderedDict()
        self._hits = 0
        self._misses = 0
        self._lock = threading.RLock()

    @property
    def max_size(self) -> int:
        """Return maximum number of entries the cache can hold."""
        return self._max_size

    def get(self, key: str) -> Optional[Any]:
        """
        Retrieve a cached value by key and mark it as most recently used.

        Returns None on cache miss.
        """
        with self._lock:
            if key not in self._cache:
                self._misses += 1
                return None
            self._cache.move_to_end(key)
            self._hits += 1
            return self._cache[key]

    def put(self, key: str, value: Any) -> None:
        """Insert or update a key-value pair, evicting the LRU entry if full."""
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                self._cache[key] = value
                return

            if len(self._cache) >= self._max_size:
                self._cache.popitem(last=False)
            self._cache[key] = value

    def invalidate(self) -> None:
        """Clear all cached entries while preserving cumulative hit/miss stats."""
        with self._lock:
            self._cache.clear()

    def stats(self) -> dict[str, int | float]:
        """Return thread-safe snapshot of cache statistics."""
        with self._lock:
            total_requests = self._hits + self._misses
            hit_rate = round(self._hits / total_requests, 4) if total_requests > 0 else 0.0
            return {
                "cache_hits": self._hits,
                "cache_misses": self._misses,
                "cache_size": len(self._cache),
                "max_cache_size": self._max_size,
                "hit_rate": hit_rate,
            }
