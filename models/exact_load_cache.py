"""Exact, bounded memoization for one LoadReplay.initialize instance.

This helper is deliberately opt-in. Install it on a freshly constructed
LoadReplay object; it never changes the frozen runtime source. Cache values
are private snapshots: NumPy arrays are copied with ``ndarray.copy`` (which
preserves their dtype and stored bits), standard containers are recursively
copied, and immutable scalar objects are reused. Unsupported mutable objects
raise instead of being shared accidentally.
"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass
import pickle
from threading import RLock
from types import MethodType
from typing import Any

import numpy as np


def _snapshot(value: Any) -> Any:
    """Return a private structural copy without converting numeric values."""
    if value is None or isinstance(value, (bool, int, float, complex, str, bytes)):
        return value
    if isinstance(value, np.generic):
        return value
    if isinstance(value, np.ndarray):
        if value.dtype.hasobject:
            copied = value.copy(order="K")
            for index in np.ndindex(value.shape):
                copied[index] = _snapshot(value[index])
            return copied
        return value.copy(order="K")
    if isinstance(value, dict):
        pairs = [(_snapshot(key), _snapshot(item)) for key, item in value.items()]
        if type(value) is dict:
            return dict(pairs)
        try:
            return type(value)(pairs)
        except Exception:
            return dict(pairs)
    if isinstance(value, list):
        copied = [_snapshot(item) for item in value]
        if type(value) is list:
            return copied
        try:
            return type(value)(copied)
        except Exception:
            return copied
    if isinstance(value, tuple):
        copied = tuple(_snapshot(item) for item in value)
        if hasattr(value, "_fields"):
            return type(value)(*copied)
        return copied
    if isinstance(value, set):
        return type(value)(_snapshot(item) for item in value)
    if isinstance(value, frozenset):
        return type(value)(_snapshot(item) for item in value)
    if isinstance(value, bytearray):
        return bytearray(value)
    raise TypeError(f"unsupported mutable cache value: {type(value).__qualname__}")


def _serialize(value: Any) -> bytes:
    """Serialize the complete supported value, including nested array bits."""
    return pickle.dumps(value, protocol=5)


def _parameter_signature(load_replay: Any) -> bytes:
    swing = load_replay.swing
    # These are all SwingNull model inputs read by estimates/shortlist/fit/
    # trajectory/run, including nested operators such as ``normal``.
    relevant = (
        swing.p,
        swing.f,
        swing.fields,
        swing.normal,
        swing.start,
        swing.zeros,
    )
    return _serialize(relevant)


@dataclass(frozen=True)
class _Entry:
    result: Any
    shared_after: Any
    size_bytes: int


class ExactInitializeCache:
    """LRU cache installed around one object's ``initialize`` method.

    ``snapshot()['bytes']`` is the accounted serialized payload (including the
    current model signature once), not Python allocator overhead or RSS.
    """

    def __init__(self, load_replay: Any, *, max_entries: int, max_bytes: int):
        if max_entries < 1:
            raise ValueError("max_entries must be positive")
        if max_bytes < 1:
            raise ValueError("max_bytes must be positive")
        if not callable(getattr(load_replay, "initialize", None)):
            raise TypeError("load_replay must expose a callable initialize method")
        self._owner = load_replay
        self._original = load_replay.initialize
        self.max_entries = int(max_entries)
        self.max_bytes = int(max_bytes)
        self._entries: OrderedDict[tuple[Any, ...], _Entry] = OrderedDict()
        self._bytes = 0
        self._model_signature: bytes | None = None
        self._generation = 0
        self._hits = 0
        self._misses = 0
        self._evictions = 0
        self._invalidations = 0
        self._invalidated_entries = 0
        self._bypasses = 0
        self._lock = RLock()

        def wrapped(y, first, start, anchor_at_clearance=False, shared=None):
            return self.initialize(y, first, start, anchor_at_clearance, shared)

        wrapped.__name__ = getattr(self._original, "__name__", "initialize")
        wrapped.__doc__ = getattr(self._original, "__doc__", None)
        load_replay.initialize = wrapped
        load_replay._exact_initialize_cache = self

    def _select_model_generation(self, model_bytes: bytes) -> bool:
        """Intern one exact parameter signature, invalidating stale entries."""
        if len(model_bytes) > self.max_bytes:
            if self._model_signature is not None or self._entries:
                self._invalidations += 1
                self._invalidated_entries += len(self._entries)
                self._entries.clear()
                self._bytes = 0
                self._model_signature = None
                self._generation += 1
            return False
        if self._model_signature != model_bytes:
            if self._model_signature is not None:
                self._invalidations += 1
                self._invalidated_entries += len(self._entries)
            self._entries.clear()
            self._bytes = len(model_bytes)
            self._model_signature = model_bytes
            self._generation += 1
        return True

    def _key(self, y: Any, first: Any, start: int, anchor: bool,
             shared: Mapping[str, Any]) -> tuple[tuple[Any, ...], int]:
        start_i = int(start)
        prefix = np.ascontiguousarray(np.asarray(y)[:start_i])
        prefix_bytes = prefix.tobytes(order="C")
        prefix_header = _serialize((prefix.dtype.str, prefix.shape))
        first_bytes = _serialize(first)
        shared_bytes = _serialize(shared)
        key = (prefix_header, prefix_bytes, first_bytes, start_i, bool(anchor),
               shared_bytes, self._generation)
        key_bytes = sum(len(part) for part in
                        (prefix_header, prefix_bytes, first_bytes,
                         shared_bytes)) + 24
        return key, key_bytes

    def initialize(self, y: Any, first: Any, start: int,
                   anchor_at_clearance: bool = False,
                   shared: MutableMapping[str, Any] | None = None) -> Any:
        """Call original behavior or return an exact-key cached snapshot."""
        if shared is None:
            with self._lock:
                self._bypasses += 1
                return self._original(y, first, start, anchor_at_clearance, None)
        if not isinstance(shared, MutableMapping):
            raise TypeError("shared must be a mutable mapping or None")

        with self._lock:
            model_bytes = _parameter_signature(self._owner)
            if not self._select_model_generation(model_bytes):
                self._misses += 1
                self._bypasses += 1
                return self._original(y, first, start, anchor_at_clearance, shared)
            key, key_bytes = self._key(y, first, start, anchor_at_clearance, shared)
            entry = self._entries.get(key)
            if entry is not None:
                self._hits += 1
                self._entries.move_to_end(key)
                shared.clear()
                shared.update(_snapshot(entry.shared_after))
                return _snapshot(entry.result)

            self._misses += 1
            result = self._original(y, first, start, anchor_at_clearance, shared)
            result_copy = _snapshot(result)
            shared_copy = _snapshot(shared)
            payload_bytes = len(_serialize(result_copy)) + len(_serialize(shared_copy))
            entry_size = key_bytes + payload_bytes

            signature_size = len(self._model_signature or b"")
            # If this value cannot fit even after evicting every entry, leave
            # the existing LRU intact instead of needlessly flushing it.
            if entry_size + signature_size <= self.max_bytes:
                while self._entries and (
                    len(self._entries) >= self.max_entries
                    or self._bytes + entry_size > self.max_bytes
                ):
                    _, evicted = self._entries.popitem(last=False)
                    self._bytes -= evicted.size_bytes
                    self._evictions += 1
                if self._bytes + entry_size <= self.max_bytes:
                    self._entries[key] = _Entry(result_copy, shared_copy, entry_size)
                    self._bytes += entry_size

            return _snapshot(result)

    def snapshot(self) -> dict[str, int]:
        """Return a point-in-time copy of counters and configured limits."""
        with self._lock:
            return {
                "hits": self._hits,
                "misses": self._misses,
                "entries": len(self._entries),
                "bytes": self._bytes,
                "signature_bytes": (len(self._model_signature)
                                    if self._model_signature is not None else 0),
                "max_entries": self.max_entries,
                "max_bytes": self.max_bytes,
                "evictions": self._evictions,
                "invalidations": self._invalidations,
                "invalidated_entries": self._invalidated_entries,
                "bypasses": self._bypasses,
            }


def install_initialize_cache(load_replay: Any, *, max_entries: int = 1024,
                              max_bytes: int = 128 * 1024 * 1024) -> ExactInitializeCache:
    """Install an opt-in exact cache and return its per-instance stats handle.

    Repeated installation with the same limits is idempotent. A different
    configuration on an already wrapped instance is rejected to avoid nested
    wrappers or ambiguous counters.
    """
    existing = getattr(load_replay, "_exact_initialize_cache", None)
    if isinstance(existing, ExactInitializeCache):
        if (existing.max_entries, existing.max_bytes) != (int(max_entries), int(max_bytes)):
            raise ValueError("initialize cache is already installed with different limits")
        return existing
    return ExactInitializeCache(load_replay, max_entries=max_entries, max_bytes=max_bytes)
