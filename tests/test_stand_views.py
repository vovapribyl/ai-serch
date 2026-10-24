"""Read models use saved orders and frozen metadata, never vector calculation."""

from copy import deepcopy
from dataclasses import replace

import pytest

from product_search.search.stand_contracts import Selection, StandError
from product_search.search.stand_ranking import rank
from tests.helpers.stand_fixtures import photo, product
from tests.test_stand_application import app

__all__ = ["app", "ready"]  # Re-export shared pytest fixtures.


class Catalog:
    def __init__(self, count):
        self.photos = tuple(
            {
                "photo_id": str(i),
                "candidate_id": "candidate-" + str(i),
                "product_id": i,
                "photo_ordinal": 1,
                "source_row": 100 + i,
                "original_ref": "original-" + str(i),
                "regions": ({"ordinal": 1, "mask_ref": None, "crop_ref": None},),
            }
            for i in range(1, count + 1)
        )
        self.states = {100 + i: "READY" for i in range(1, count + 1)} | {
            900: "DEFERRED",
            901: "NO_NAILS",
        }
        self.calls = []

    def snapshot(self, version):
        self.calls.append(version)
        assert version == "frozen"
        return {
            "version": version,
            "photos": deepcopy(self.photos),
            "source_states": dict(self.states),
        }


@pytest.fixture
def ready(app):
    app.catalog = Catalog(18)
    app.context["catalog_photo_ids"] = tuple(str(i) for i in range(1, 19))
    app.accept_initial("key", "asset", "a" * 64, "118")
    app.complete("first", rank(photo(1), (product(i) for i in range(1, 19))))
    return app


def test_full_rank_18_is_read_without_recomputing_and_control_uses_source_row(ready, monkeypatch):
    import product_search.search.stand_ranking as ranking

    monkeypatch.setattr(ranking, "rank", lambda *a, **kw: pytest.fail("read recomputed vectors"))
    view = ready.results("first", "openclip")
    assert view["candidate_count"] == 18 and view["completeness"] == "COMPLETE"
    assert view["ranking_status"] == "COMPLETE"
    assert view["expected"] == {
        "input": "118",
        "source_row": 118,
        "status": "READY",
        "message": None,
    }
    for order in view["rankings"]:
        assert len(order["items"]) == 10 and order["expected_rank"] == 18
        assert order["items"][0]["candidate_id"] == "candidate-1"
        assert order["items"][0]["source_row"] == 101
    assert ready.catalog.calls == ["frozen"]


@pytest.mark.parametrize(
    "value,status,row",
    [
        (None, "NOT_PROVIDED", None),
        ("", "NOT_PROVIDED", None),
        ("abc", "INVALID", None),
        ("-1", "INVALID", None),
        ("0", "INVALID", None),
        ("999", "UNKNOWN", 999),
        ("900", "DEFERRED", 900),
        ("901", "NO_NAILS", 901),
        ("101", "READY", 101),
    ],
)
def test_control_status_does_not_change_saved_orders(ready, value, status, row):
    ready._current["first"]["expected_source_row_input"] = value
    view = ready.results("first", "dinov2")
    assert view["expected"]["status"] == status and view["expected"]["source_row"] == row
    assert [i["candidate_id"] for i in view["rankings"][0]["items"]] == [
        "candidate-" + str(i) for i in range(1, 11)
    ]
    assert view["rankings"][0]["expected_rank"] == (1 if status == "READY" else None)


def test_partial_keeps_whole_order_and_factual_candidate_count(ready):
    record = ready._current["first"]
    part = record["result"][0]
    record.update(
        completeness="PARTIAL",
        history_status="PARTIAL",
        state="FAILED",
        outcome="TIMEOUT",
        result=(replace(part, rankings=part.rankings[:1], matches=part.matches[:2]),),
        missing_parts=[{"combination": "openclip", "kind": "RANKING", "key": "assigned_pairs"}],
    )
    view = ready.results("first", "openclip")
    assert view["candidate_count"] == 18
    assert view["completeness"] == view["ranking_status"] == "PARTIAL"
    assert len(view["rankings"]) == 1 and len(view["rankings"][0]["items"]) == 10
    assert view["rankings"][0]["expected_rank"] == 18
    assert len(view["available_matches"]) == 2 and view["missing_parts"]
    with pytest.raises(StandError, match="RESULT_UNAVAILABLE"):
        ready.results("first", "siglip2")


def test_complete_unsaved_result_is_not_partial(ready):
    ready._current["first"]["history_status"] = "FAILED"
    view = ready.results("first", "siglip2")
    assert view["completeness"] == "COMPLETE" and view["history_status"] == "FAILED"


@pytest.mark.parametrize("count", [0, 1, 9])
def test_small_complete_rankings_are_not_partial(ready, count):
    record = ready._current["first"]
    selection = Selection((1,), tuple((str(i), ()) for i in range(count + 1, 19)))
    record.update(
        selection=selection,
        kind="MASK_RECALCULATION",
        result=rank(photo(1), (product(i) for i in range(1, 19)), selection),
    )
    view = ready.results("first", "openclip")
    assert view["candidate_count"] == count and view["ranking_status"] == "INSUFFICIENT_CANDIDATES"
    assert view["completeness"] == "COMPLETE"
    assert all(len(r["items"]) == count and r["expected_rank"] is None for r in view["rankings"])
    assert view["expected"]["status"] == "EXCLUDED_FROM_CHECK"


def test_candidate_reads_saved_pairs_and_preserves_excluded_original_regions(ready):
    view = ready.candidate("first", "candidate-1", "openclip_dinov2")
    assert view["catalog_photo_id"] == "1" and view["source_row"] == 101
    assert view["pairs"][0]["query_region"] == view["pairs"][0]["candidate_region"] == 1
    assert set(view["pairs"][0]["per_model_similarity"]) == {"openclip", "dinov2"}
    record = ready._current["first"]
    record["selection"] = Selection((1,), (("1", ()),))
    record["result"] = rank(photo(1), (product(i) for i in range(1, 19)), record["selection"])
    view = ready.candidate("first", "candidate-1", "openclip")
    assert view["match_status"] == "EXCLUDED" and view["pairs"] == []
    assert view["scores"] == {"all_query_regions": None, "assigned_pairs": None}
    assert view["regions"] == [{"ordinal": 1, "enabled": False, "mask_ref": None, "crop_ref": None}]
    with pytest.raises(StandError, match="NOT_FOUND"):
        ready.candidate("first", "foreign", "openclip")


def test_active_and_terminal_without_results_are_distinct(ready):
    record = ready._current["first"]
    record["state"] = "RUNNING"
    with pytest.raises(StandError, match="RESULT_NOT_READY"):
        ready.results("first", "openclip")
    record.update(state="FAILED", result=())
    with pytest.raises(StandError, match="RESULT_UNAVAILABLE"):
        ready.results("first", "openclip")
    with pytest.raises(StandError, match="INVALID_REQUEST"):
        ready.results("first", "unknown")


def test_status_separates_ui_lock_from_cleanup_and_readiness(ready):
    ready.context.update(catalog_ready=True, models_ready=True, storage_ready=True)
    status = ready.status()
    assert status["ready"] is True and status["can_start"] is False
    assert (
        status["ui_locked"] is False
    )  # terminal view, even while physical cleanup holds admission
    ready.jobs.cleanup_status = "UNCONFIRMED"
    status = ready.status()
    assert not status["can_start"] and status["block_reason"] == "CLEANUP_UNCONFIRMED"
    ready._current["first"]["state"] = "RUNNING"
    assert ready.status()["ui_locked"] is True
    ready.jobs.active = None
    ready.jobs.cleanup_status = "CONFIRMED"
    assert ready.status()["can_start"] is True
    ready.context["models_ready"] = False
    assert ready.status()["block_reason"] == "STAND_NOT_READY"


def test_status_and_admission_both_close_on_unverified_environment(ready):
    ready.jobs.active = None
    ready.context.update(catalog_ready=True, models_ready=True, storage_ready=False)
    assert ready.status()["can_start"] is False
    with pytest.raises(StandError, match="STAND_NOT_READY"):
        ready.accept_initial("other", "asset", "b" * 64)
    assert "other" not in ready.history.commands


def test_busy_does_not_make_unknown_runtime_ready(ready):
    from product_search.infrastructure.stand_jobs import StandJobs
    from tests.test_stand_jobs import Driver

    ready.context.update(catalog_ready=True, models_ready=True, storage_ready=True)
    ready.jobs = StandJobs(Driver(), lambda: 0, None)
    ready.jobs.active = "first"
    assert ready.status()["ready"] is False
    assert ready.status()["can_start"] is False
