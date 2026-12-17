"""Breaks caught: running without admission, target leakage and unsafe fallback."""

import importlib

import pytest
from test_lens import fixture
from test_lens_jobs import submit


def test_lens_worker_requires_admission_and_preserves_old_modes():
    m = importlib.import_module("product_search.infrastructure.lens_worker")
    assert hasattr(m, "LensMacWorker"), "Mac adapter missing"
    app, a, _, _ = fixture()
    ident = submit(app, a, methods=["smart", "fragment"])

    class Local:
        def calculate(self, work):
            assert "target" not in work
            return {
                "fragment": list(range(1, 13)),
                "nails": list(range(1, 13)),
                "full": list(range(1, 13)),
                "category": "NAILS",
                "status": "OK",
                "catalog": "v1",
                "versions": work["versions"],
            }

    worker = m.LensMacWorker(app, Local(), admit=lambda work: False, catalog="v1")
    with pytest.raises(ValueError, match="EXECUTION_DENIED"):
        worker.run(ident)
    worker = m.LensMacWorker(app, Local(), admit=lambda work: True, catalog="v1")
    # Expired denied work is recoverable under a new attempt.
    app.store["checks"][ident]["lease"] = 0
    worker.run(ident)
    result = app.read(a, ident)
    assert result["state"] == "SUCCEEDED"
    assert result["outcomes"]["fragment"]["order"] == list(range(1, 13))
    assert result["outcomes"]["smart"]["order"][:9] == list(range(1, 10))


def test_lens_worker_independent_unavailable_smart_preserves_fragment():
    from product_search.infrastructure.lens_worker import LensMacWorker

    app, a, _, _ = fixture()
    ident = submit(app, a, methods=["smart", "fragment"])

    class Local:
        def calculate(self, work):
            return {
                "fragment": list(range(1, 13)),
                "full": list(range(1, 13)),
                "category": "NAILS",
                "status": "OK",
                "catalog": "v1",
                "versions": work["versions"],
            }

    LensMacWorker(app, Local(), admit=lambda work: True, catalog="v1").run(ident)
    c = app.read(a, ident)
    assert c["state"] == "SUCCEEDED"
    assert c["outcomes"]["fragment"]["order"] == list(range(1, 13))
    assert c["outcomes"]["smart"]["error"] == "UNAVAILABLE"


def test_lens_worker_malformed_nails_preserves_valid_fragment():
    from product_search.infrastructure.lens_worker import LensMacWorker

    app, a, _, _ = fixture()
    ident = submit(app, a, methods=["smart", "fragment"])

    class Local:
        def calculate(self, work):
            return {
                "fragment": list(range(1, 13)),
                "nails": [1, 1],
                "full": list(range(1, 13)),
                "category": "NAILS",
                "status": "OK",
                "catalog": "v1",
                "versions": work["versions"],
            }

    LensMacWorker(app, Local(), admit=lambda work: True, catalog="v1").run(ident)
    assert app.read(a, ident)["outcomes"]["fragment"]["order"] == list(range(1, 13))


def test_lens_worker_renews_long_calculation_without_passing_attempt_to_ml():
    from product_search.infrastructure.lens_worker import LensMacWorker

    app, a, _, clock = fixture()
    ident = submit(app, a, methods=["fragment"])

    class Calculate:
        supports_heartbeat = True

        def calculate(self, work, *, heartbeat):
            assert "attempt" not in work and "lease" not in work
            clock[0] += 40
            heartbeat()
            clock[0] += 40
            heartbeat()
            return {
                "status": "OK",
                "catalog": "v1",
                "versions": work["versions"],
                "fragment": list(range(1, 13)),
            }

    LensMacWorker(app, Calculate(), admit=lambda work: True, catalog="v1").run(ident)
    assert app.read(a, ident)["state"] == "SUCCEEDED"
