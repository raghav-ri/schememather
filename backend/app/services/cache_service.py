"""Redis cache service with automatic in-memory fallback for embeddings and retrievals."""

from __future__ import annotations

import hashlib
import json
from collections import OrderedDict
from typing import Any

import redis

from app.core.config import get_settings


class CacheService:
    """Key-value JSON cache backed by Redis with an in-memory LRU fallback."""

    def __init__(self, redis_url: str | None = None, max_local_items: int = 512) -> None:
        self._max_local_items = max_local_items
        self._local: OrderedDict[str, str] = OrderedDict()
        self._redis: redis.Redis | None = None
        url = redis_url or get_settings().redis_url
        if url:
            try:
                client = redis.Redis.from_url(url, socket_connect_timeout=0.3, socket_timeout=0.3)
                client.ping()
                self._redis = client
            except Exception:
                self._redis = None

    def get_json(self, key: str) -> Any | None:
        if self._redis is not None:
            try:
                raw = self._redis.get(key)
                if raw is not None:
                    return json.loads(raw)
            except Exception:
                pass
        val = self._local.get(key)
        if val is not None:
            self._local.move_to_end(key)
            return json.loads(val)
        return None

    def set_json(self, key: str, value: Any, ttl_seconds: int = 1800) -> None:
        encoded = json.dumps(value)
        if self._redis is not None:
            try:
                self._redis.setex(key, ttl_seconds, encoded)
                return
            except Exception:
                pass
        self._local[key] = encoded
        self._local.move_to_end(key)
        while len(self._local) > self._max_local_items:
            self._local.popitem(last=False)

    @staticmethod
    def make_key(prefix: str, payload: str) -> str:
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:24]
        return f"schemematch:{prefix}:{digest}"


_default_cache: CacheService | None = None


def get_cache_service() -> CacheService:
    """Return process-wide CacheService singleton."""
    global _default_cache
    if _default_cache is None:
        _default_cache = CacheService()
    return _default_cache
