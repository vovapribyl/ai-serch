"""Breaks caught: retries improving metrics and ordinary/unowned data in denominator."""

import pytest
from test_lens import fixture
from test_lens_jobs import submit


def test_lens_stats_first_evaluable_and_admin_ownership():
    app, a, u, clock = fixture()
    assert hasattr(app, "complete"), "evaluation requires completed checks"
    for i in range(10):
        clock[0] += 1
        c = submit(app, a, str(i))
        w = app.claim(c, "agent", "v1")
        app.complete(
            c,
            w["attempt"],
            "v1",
            {"smart": {"order": list(range(1, 13)) if i < 8 else list(range(2, 13)) + [1]}},
        )
        # Distinct photo fingerprints represent independent synthetic test photos.
        app.store["groups"][app.read(a, c)["group"]]["sha"] = str(i)
        app.label(a, c, 1)
    assert app.stats(a)["methods"]["smart@v1"] == {
        "n": 10,
        "hits": 8,
        "excluded": 0,
        "accuracy": 0.8,
    }
    c = submit(app, u, "private")
    with pytest.raises(ValueError, match="NOT_FOUND"):
        app.label(a, c, 1)
    with pytest.raises(ValueError, match="FORBIDDEN"):
        app.stats(u)
    clock[0] += 1
    c = submit(app, a, "retry")
    app.store["groups"][app.read(a, c)["group"]]["sha"] = "9"
    w = app.claim(c, "agent", "v1")
    app.complete(c, w["attempt"], "v1", {"smart": {"order": list(range(1, 13))}})
    app.label(a, c, 1)
    assert app.stats(a)["methods"]["smart@v1"]["hits"] == 8
    app.label(a, c, None)
    assert app.stats(a)["methods"]["smart@v1"]["n"] == 9


def test_lens_annotation_position_twelve_and_common_sample():
    app, a, u, _ = fixture()
    ident = submit(app, a, methods=["smart", "fragment"])
    w = app.claim(ident, "agent", "v1")
    app.complete(
        ident,
        w["attempt"],
        "v1",
        {"smart": {"order": list(range(1, 13))}, "fragment": {"error": "TECHNICAL"}},
    )
    app.label(a, ident, 12)
    assert hasattr(app, "annotation"), "annotation reading missing"
    assert app.annotation(a, ident)["methods"]["smart"] == {"position": 12, "hit": False}
    assert app.stats(a)["shared_n"] == 0
    with pytest.raises(ValueError, match="FORBIDDEN"):
        app.annotation(u, ident)


def test_lens_annotation_shared_photo_and_invalid_article_keeps_label():
    app, a, _, _ = fixture()
    ident = submit(app, a)
    w = app.claim(ident, "agent", "v1")
    app.complete(ident, w["attempt"], "v1", {"smart": {"order": list(range(1, 13))}})
    app.label(a, ident, 12)
    other = submit(app, a, "same-photo")
    assert app.annotation(a, other)["target"] == 12
    assert hasattr(app, "label_article"), "catalog article resolver missing"
    with pytest.raises(ValueError, match="INVALID_LABEL"):
        app.label_article(a, ident, "typo")
    assert app.annotation(a, ident)["target"] == 12
