"""Independent frozen 104-case oracle; no photos, models or experiment execution."""

import json
import os
from pathlib import Path

import pytest

from product_search.lens import rank

ROOT = Path(
    os.environ.get(
        "LENS_REPLAY_ROOT", Path.home() / ".codex/worktrees/stand-fragment-003/Ai/artifacts"
    )
)


def test_lens_frozen_104():
    if not ROOT.is_dir():
        pytest.skip("external private frozen rankings unavailable")
    rd = lambda p: json.loads((ROOT / p).read_text())
    result = rd("five-quota2211-104/results.json")
    expected = rd("five-quota2211-104/top10.json")["adaptive-last1"]
    direct = next(v for v in result["direct"] if v["key"] == "adaptive-last1")
    raw = {x["key"]: x for x in rd("catalog-second-fragment/results-raw.json")["rows"]}
    nails = {
        x["key"]: x
        for x in rd("catalog-second-fragment/native-assigned-normalization/results.json")["rows"]
    }
    full = rd("retrieval-three104/full-retrieval.json")["orders"]
    decision = rd("retrieval-three104/decisions.json")["records"]
    hits = fallbacks = 0
    for i, q in enumerate(result["queries"]):
        k = q["key"]
        fallback = q["original_status"] != "OK"
        order, _ = rank(
            raw[k]["after_order"] if not fallback else [],
            nails[k]["global_new_order"] if not fallback else [],
            full[decision[k]["photo_sha256"]],
            q["prediction"],
            fallback=fallback,
        )
        assert order[:10] == expected[i], f"top10 mismatch at case {i}"
        assert order.index(q["target"]) + 1 == direct["ranks"][i], f"rank mismatch at case {i}"
        assert len(order) == len(set(order)) == 542
        hits += q["target"] in order[:10]
        fallbacks += fallback
    assert (hits, fallbacks) == (81, 7)
