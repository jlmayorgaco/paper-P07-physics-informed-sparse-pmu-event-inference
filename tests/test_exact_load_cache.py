"""Focused cache-contract tests; the fake reader is not an event model."""

import numpy as np
import pytest

from models.exact_load_cache import _parameter_signature, install_initialize_cache


class FakeSwing:
    def __init__(self):
        self.p = {"gain": np.array([1.25, 2.5], dtype=np.float64)}
        self.f = {"operator": np.arange(6, dtype=np.float64).reshape(2, 3)}
        self.fields = np.arange(4, dtype=np.float64)
        self.normal = (np.eye(2, dtype=np.float64), np.ones((2, 2), dtype=np.float64))
        self.start = np.array([0.1, 0.2], dtype=np.float64)
        self.zeros = np.zeros(2, dtype=np.float64)


class FakeLoadReplay:
    """Contract stub only: deliberately not a physical/event inference model."""

    def __init__(self):
        self.swing = FakeSwing()
        self.calls = 0

    def initialize(self, y, first, start, anchor_at_clearance=False, shared=None):
        self.calls += 1
        if shared is not None:
            shared["after"] = {
                "call": np.array([self.calls], dtype=np.int64),
                "incoming": shared.get("seed", b""),
            }
        if first.get("return_none", False):
            return None
        result = (
            np.array([first.get("scale", 1.0), self.swing.p["gain"][0],
                      float(bool(anchor_at_clearance))], dtype=np.float64),
            np.array(np.asarray(y)[:int(start)], copy=True),
        )
        return result


def _call(reader, y, *, first=None, start=3, anchor=False, shared=None):
    return reader.initialize(
        y,
        {"case": "a", **(first or {})},
        start,
        anchor,
        {} if shared is None else shared,
    )


def _assert_nested_equal(left, right):
    assert left.keys() == right.keys()
    for key in left:
        if isinstance(left[key], dict):
            _assert_nested_equal(left[key], right[key])
        elif isinstance(left[key], np.ndarray):
            np.testing.assert_array_equal(left[key], right[key])
        else:
            assert left[key] == right[key]


def test_none_result_is_cached_and_shared_side_effects_are_restored():
    reader = FakeLoadReplay()
    cache = install_initialize_cache(reader)
    y = np.arange(24, dtype=np.float64).reshape(6, 4)
    first_shared = {"seed": np.array([7], dtype=np.int16)}
    first = _call(reader, y, first={"return_none": True}, shared=first_shared)
    first_state = {key: value.copy() if isinstance(value, np.ndarray) else value
                   for key, value in first_shared.items()}

    second_shared = {"seed": np.array([7], dtype=np.int16)}
    second = _call(reader, y, first={"return_none": True}, shared=second_shared)
    assert first is None and second is None
    _assert_nested_equal(first_state, second_shared)
    assert reader.calls == 1
    assert cache.snapshot()["hits"] == 1
    assert cache.snapshot()["misses"] == 1

    # shared=None is an explicit bypass and preserves the original call path.
    assert reader.initialize(y, {"return_none": True}, 3, False, None) is None
    stats = cache.snapshot()
    assert reader.calls == 2
    assert stats["bypasses"] == 1
    assert stats["hits"] == 1 and stats["misses"] == 1


def test_tuple_result_and_shared_arrays_are_defensive_copies():
    reader = FakeLoadReplay()
    cache = install_initialize_cache(reader)
    y = np.arange(24, dtype=np.float64).reshape(6, 4)
    first_shared = {"seed": b"seed"}
    expected = _call(reader, y, shared=first_shared)
    expected = tuple(value.copy() for value in expected)

    hit_shared = {"seed": b"seed"}
    hit = _call(reader, y, shared=hit_shared)
    for actual, wanted in zip(hit, expected, strict=True):
        np.testing.assert_array_equal(actual, wanted)
    assert hit_shared["after"]["incoming"] == b"seed"
    assert reader.calls == 1

    hit[0][0] = -900.0
    hit[1][0, 0] = -901.0
    hit_shared["after"]["call"][0] = -902
    clean_shared = {"seed": b"seed"}
    clean = _call(reader, y, shared=clean_shared)
    for actual, wanted in zip(clean, expected, strict=True):
        np.testing.assert_array_equal(actual, wanted)
    assert clean_shared["after"]["call"][0] == 1
    assert cache.snapshot()["hits"] == 2


def test_suffix_is_irrelevant_but_changed_past_bytes_miss():
    reader = FakeLoadReplay()
    cache = install_initialize_cache(reader)
    y = np.arange(24, dtype=np.float64).reshape(6, 4)
    first = {"case": "a"}
    shared = {}
    base = reader.initialize(y, first, 3, False, shared)

    suffix_changed = y.copy()
    suffix_changed[5, 2] = -12345.0
    suffix_shared = {}
    suffix_result = reader.initialize(suffix_changed, first, 3, False, suffix_shared)
    for actual, wanted in zip(suffix_result, base, strict=True):
        np.testing.assert_array_equal(actual, wanted)
    assert reader.calls == 1
    assert cache.snapshot()["hits"] == 1

    past_changed = y.copy()
    past_changed[1, 2] = -12345.0
    reader.initialize(past_changed, first, 3, False, {})
    assert reader.calls == 2
    assert cache.snapshot()["misses"] == 2


@pytest.mark.parametrize("change", ["first", "shared", "anchor", "parameter", "dtype"])
def test_each_effective_input_change_invalidates(change):
    reader = FakeLoadReplay()
    cache = install_initialize_cache(reader)
    y = np.arange(24, dtype=np.float64).reshape(6, 4)
    base_first = {"case": "a", "unused_but_part_of_first": [1, 2]}
    base_shared = {"seed": b"x"}
    reader.initialize(y, base_first, 3, False, dict(base_shared))

    changed_y = y
    changed_first = dict(base_first)
    changed_shared = dict(base_shared)
    changed_anchor = False
    if change == "first":
        changed_first["unused_but_part_of_first"] = [1, 3]
    elif change == "shared":
        changed_shared["seed"] = b"y"
    elif change == "anchor":
        changed_anchor = True
    elif change == "parameter":
        reader.swing.p["gain"][0] += 0.25
    elif change == "dtype":
        changed_y = y.astype(np.float32)

    reader.initialize(changed_y, changed_first, 3, changed_anchor, changed_shared)
    assert reader.calls == 2, change
    assert cache.snapshot()["misses"] == 2


def test_entry_limit_lru_and_accounted_byte_limit():
    reader = FakeLoadReplay()
    cache = install_initialize_cache(reader, max_entries=2, max_bytes=1_000_000)
    y = np.arange(24, dtype=np.float64).reshape(6, 4)
    reader.initialize(y, {"case": "a"}, 3, False, {})
    reader.initialize(y, {"case": "b"}, 3, False, {})
    reader.initialize(y, {"case": "a"}, 3, False, {})  # make a most-recent
    reader.initialize(y, {"case": "c"}, 3, False, {})  # evict b
    before_b = reader.calls
    reader.initialize(y, {"case": "b"}, 3, False, {})
    assert reader.calls == before_b + 1
    stats = cache.snapshot()
    assert stats["entries"] == 2
    assert stats["evictions"] == 2
    assert stats["bytes"] <= stats["max_bytes"]

    # A payload budget that fits one entry but not two evicts the older entry.
    probe_reader = FakeLoadReplay()
    probe = install_initialize_cache(probe_reader, max_entries=10, max_bytes=1_000_000)
    probe_reader.initialize(y, {"case": "a"}, 3, False, {})
    one_entry_budget = probe.snapshot()["bytes"]
    byte_reader = FakeLoadReplay()
    byte_cache = install_initialize_cache(byte_reader, max_entries=10,
                                          max_bytes=one_entry_budget)
    byte_reader.initialize(y, {"case": "a"}, 3, False, {})
    byte_reader.initialize(y, {"case": "b"}, 3, False, {})
    byte_stats = byte_cache.snapshot()
    assert byte_stats["entries"] == 1
    assert byte_stats["evictions"] == 1
    assert byte_stats["bytes"] <= byte_stats["max_bytes"]

    # An entry that cannot fit is returned correctly but is not retained.
    small_reader = FakeLoadReplay()
    small = install_initialize_cache(small_reader, max_entries=2, max_bytes=1)
    for _ in range(2):
        small_reader.initialize(y, {"case": "large"}, 3, False, {})
    small_stats = small.snapshot()
    assert small_reader.calls == 2
    assert small_stats["entries"] == 0
    assert small_stats["bytes"] == 0
    assert small_stats["bytes"] <= small_stats["max_bytes"]


def test_signature_that_fits_but_leaves_no_room_for_entry_is_not_cached():
    reader = FakeLoadReplay()
    signature_size = len(_parameter_signature(reader))
    cache = install_initialize_cache(reader, max_entries=4,
                                    max_bytes=signature_size + 1)
    y = np.arange(24, dtype=np.float64).reshape(6, 4)
    for _ in range(2):
        reader.initialize(y, {"case": "a"}, 3, False, {})
    stats = cache.snapshot()
    assert signature_size < stats["max_bytes"]
    assert stats["signature_bytes"] == signature_size
    assert stats["entries"] == 0
    assert stats["bytes"] == signature_size
    assert reader.calls == 2


def test_install_is_idempotent_for_same_limits():
    reader = FakeLoadReplay()
    first = install_initialize_cache(reader, max_entries=7, max_bytes=4096)
    second = install_initialize_cache(reader, max_entries=7, max_bytes=4096)
    assert first is second
    with pytest.raises(ValueError):
        install_initialize_cache(reader, max_entries=8, max_bytes=4096)
