"""Breaks caught: quota inversion, duplicate slots, wrong tail and unsafe fallback."""

import importlib


def test_lens_ranking_adaptive_rrf_and_fallback():
    m = importlib.import_module("product_search.lens")
    assert hasattr(m, "rank"), "ranking behavior missing"
    f = list(range(1, 21))
    n = list(range(7, 21)) + list(range(1, 7))
    h = list(range(11, 21)) + list(range(1, 11))
    order, sources = m.rank(f, n, h, "NAILS")
    assert order[:9] == [1, 2, 3, 4, 5, 6, 7, 8, 11]
    assert len(order) == len(set(order)) == 20
    assert sources[1] == "fragment"
    assert m.rank([], [], h, "ACCESSORY", fallback=True)[0] == h
    import pytest

    with pytest.raises(ValueError):
        m.rank([], [], h, "NAILS", fallback=True, stopped=True)
