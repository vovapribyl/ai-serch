from copy import deepcopy
from dataclasses import replace

import pytest

from product_search.search.nail_contracts import NailLocalization
from product_search.search.stand_calculation import calculate_recalculation
from product_search.search.stand_contracts import Selection, StandError
from tests.helpers.stand_fixtures import product
from tests.test_stand_api import setup as http_setup
from tests.test_stand_calculation import setup as calculation_setup
from tests.test_stand_history_repository import database
from tests.test_stand_jobs import package, verified
from tests.test_stand_query_completion import prepared
from tests.test_stand_views import Catalog

__all__ = ["calculation_setup", "database", "http_setup", "package"]


@pytest.fixture
def base(http_setup, calculation_setup):
    region = calculation_setup.localizer.result.regions[0]
    calculation_setup.localizer.result = NailLocalization(
        "OK", (region, replace(region, ordinal=2))
    )
    client, app, files, calculated = prepared(http_setup, calculation_setup)
    app.catalog = Catalog(2)
    app.catalog.iter_products = lambda version: iter((product(1), product(2)))
    app.finish_calculation("first", calculated)
    app.jobs.active = None
    app.id_factory = iter(["second", "third", "fourth"]).__next__
    return client, app, files, calculated


def run_variant(app, identifier, stages=None):
    record = app.get(identifier)

    def report(stage):
        app.worker_stage(identifier, stage)
        if stages is not None:
            stages.append(stage)

    calculated = calculate_recalculation(
        app.artifacts.read_query_vectors(record["query"], record["processing_id"]),
        app.catalog,
        record["corpus_version"],
        record["selection"],
        report,
    )
    report("SAVING")
    return app.finish_calculation(identifier, calculated)


def test_recalc_admits_immutable_variant_before_execution_and_key_replay_precedes_busy(base):
    _, app, _, _ = base
    before = deepcopy(app.get("first"))
    selection = Selection((2,), (("1", ()),))
    child = app.accept_recalculation("recalc-key", "first", selection)
    assert child["id"] == "second" and child["kind"] == "MASK_RECALCULATION"
    assert child["parent_photo_check_id"] == child["root_photo_check_id"] == "first"
    assert child["query_representation_id"] == before["query_representation_id"]
    assert child["selection"] == selection and child["result"] == ()
    assert app.history.records["second"]["state"] == "QUEUED"
    assert app.jobs.calls[-1][1]["kind"] == "MASK_RECALCULATION"
    assert app.accept_recalculation("recalc-key", "first", selection)["id"] == "second"
    assert len(app.jobs.calls) == 2
    assert app.get("first") == before
    with pytest.raises(StandError, match="IDEMPOTENCY_CONFLICT"):
        app.accept_recalculation("recalc-key", "first", Selection((1, 2)))


def test_recalc_uses_saved_vectors_excludes_and_restores_without_changing_original(
    base, monkeypatch
):
    _client, app, _files, _ = base
    import product_search.search.nail_image_processor as processor

    monkeypatch.setattr(
        processor.NailImageProcessor,
        "process",
        lambda *a: pytest.fail("recalc called image processor"),
    )
    original = app.get("first")
    app.accept_recalculation("recalc-key", "first", Selection((2,), (("1", ()),)))
    stages = []
    run_variant(app, "second", stages)
    child = app.get("second")
    assert child["state"] == "COMPLETED" and stages == ["RANKING", "SAVING"]
    assert all(len(c.rankings) == 2 and len(c.rankings[0].items) == 1 for c in child["result"])
    assert all(c.matches[0].status == "EXCLUDED" for c in child["result"])
    assert app.get("first") == original
    selection = app.mask_selection("second")
    assert selection["query"]["available_region_ordinals"] == [1, 2]
    assert selection["query"]["enabled_region_ordinals"] == [2]
    assert selection["candidate_overrides"] == [
        {"catalog_photo_id": "1", "enabled_region_ordinals": []}
    ]
    app.jobs.active = None
    app.accept_recalculation("restore", "second", Selection((1, 2)))
    run_variant(app, "third")
    assert app.get("third")["result"] == original["result"]
    assert app.get("third")["parent_photo_check_id"] == "second"
    assert app.get("third")["root_photo_check_id"] == "first"
    assert app.get("third")["query"] == original["query"]


@pytest.mark.parametrize(
    "selection",
    [Selection((9,)), Selection((1,), (("foreign", ()),)), Selection((1,), (("1", (7,)),))],
)
def test_invalid_references_do_not_accept_or_launch(base, selection):
    _, app, _, _ = base
    with pytest.raises(StandError, match="INVALID_MASK_SELECTION"):
        app.accept_recalculation("bad", "first", selection)
    assert set(app.history.records) == {"first"} and len(app.jobs.calls) == 1


def test_missing_vectors_or_failed_accept_never_trigger_fallback_models(base):
    _, app, files, _ = base
    app.history.fail_accept = True
    with pytest.raises(StandError, match="STORAGE_ERROR"):
        app.accept_recalculation("bad", "first", Selection((1,)))
    assert len(app.jobs.calls) == 1
    app.history.fail_accept = False
    query = app.get("first")["query"]
    (files.root / query["vectors_ref"]).unlink()
    with pytest.raises(StandError, match="RECALCULATION_INPUTS_UNAVAILABLE"):
        app.accept_recalculation("missing", "first", Selection((1,)))
    assert len(app.jobs.calls) == 1


def test_recalc_key_is_global_and_normalizes_selection_order(base):
    _, app, _, _ = base
    first = app.accept_recalculation(
        "recalc", "first", Selection((2, 1), (("2", (1,)), ("1", (1,))))
    )
    assert (
        app.accept_recalculation("recalc", "first", Selection((1, 2), (("1", (1,)), ("2", (1,)))))[
            "id"
        ]
        == first["id"]
    )
    with pytest.raises(StandError, match="IDEMPOTENCY_CONFLICT"):
        app.accept_recalculation("one", "first", Selection((1,)))


def persist_base(database, base):
    from product_search.infrastructure.stand_repository import StandHistory

    _, app, files, _ = base
    parent = app.get("first")
    profile = parent["processing"]
    bindings = {
        "corpus": {
            "corpus_version": "frozen",
            "manifest_ref": "synthetic",
            "digest": "a" * 64,
            "profiles": {"catalog_photo_ids": ["1", "2"]},
        },
        "processing": {
            "id": profile["id"],
            "fingerprint": profile["fingerprint"],
            "profiles": {k: v for k, v in profile.items() if k not in ("id", "fingerprint")},
        },
    }
    repo = StandHistory(database, artifacts=files, bindings=bindings)
    repo.accept(app.history.commands["one"], parent)
    repo.save(parent)
    app.history = repo
    return app, repo, parent


def test_sql_variant_shares_query_group_and_roundtrips_excluded_match(database, base):
    from sqlalchemy import func, select

    from product_search.infrastructure.stand_repository import checks, groups, query

    app, repo, parent = persist_base(database, base)
    app.accept_recalculation("recalc", "first", Selection((2,), (("1", ()),)))
    assert repo.get("second")["state"] == "QUEUED"
    run_variant(app, "second")
    restored = repo.get("second")
    assert restored["completeness"] == "COMPLETE" and restored["history_status"] == "SAVED"
    assert restored["kind"] == "MASK_RECALCULATION" and restored["parent_photo_check_id"] == "first"
    assert (
        restored["query_representation_id"] == "first"
        and restored["result"] == app.get("second")["result"]
    )
    assert repo.get("first")["result"] == parent["result"]
    with database.connect() as c:
        assert c.scalar(select(func.count()).select_from(query)) == 1
        assert c.scalar(select(func.count()).select_from(groups)) == 1
        assert c.scalar(select(func.count()).select_from(checks)) == 2


def test_sql_variant_accept_rollback_never_starts_worker(database, base):
    from sqlalchemy import event, func, select

    from product_search.infrastructure.stand_repository import checks

    app, repo, _ = persist_base(database, base)
    hit = []

    def fail(conn, cursor, statement, parameters, context, executemany):
        if "INSERT INTO" in statement and "stand_commands" in statement:
            hit.append(True)
            raise OSError("synthetic failure")

    event.listen(database, "before_cursor_execute", fail)
    try:
        with pytest.raises(StandError, match="STORAGE_ERROR"):
            app.accept_recalculation("recalc", "first", Selection((1,)))
    finally:
        event.remove(database, "before_cursor_execute", fail)
    assert hit and len(app.jobs.calls) == 1 and repo.lookup("recalc") is None
    with database.connect() as c:
        assert c.scalar(select(func.count()).select_from(checks)) == 1


def test_http_mask_selection_recalc_excluded_and_restore(base):
    client, app, _, _ = base
    saved = client.get("/api/photo_check/first/mask-selection")
    assert saved.status_code == 200 and saved.json()["query"]["enabled_region_ordinals"] == [1, 2]
    body = {
        "query": {"enabled_region_ordinals": [2]},
        "candidate_overrides": [{"catalog_photo_id": "1", "enabled_region_ordinals": []}],
    }
    response = client.post(
        "/api/photo_check/first/recalculate", headers={"Idempotency-Key": "recalc"}, json=body
    )
    assert response.status_code == 202 and response.headers["location"] == "/api/photo_check/second"
    run_variant(app, "second")
    candidate = client.get("/api/photo_check/second/candidates/candidate-1?combination=openclip")
    assert candidate.status_code == 200 and candidate.json()["match_status"] == "EXCLUDED"
    assert candidate.json()["pairs"] == [] and candidate.json()["scores"] == {
        "all_query_regions": None,
        "assigned_pairs": None,
    }
    assert client.get("/api/photo_check/second").json()["query"]["regions"][0]["enabled"] is False
    assert client.get("/api/photo_check/first").json()["query"]["regions"][0]["enabled"] is True
    assert (
        client.post(
            "/api/photo_check/first/recalculate", headers={"Idempotency-Key": "recalc"}, json=body
        ).status_code
        == 200
    )


@pytest.mark.parametrize(
    "body,code",
    [
        (
            {"query": {"enabled_region_ordinals": []}, "candidate_overrides": []},
            "EMPTY_QUERY_SELECTION",
        ),
        (
            {"query": {"enabled_region_ordinals": [True]}, "candidate_overrides": []},
            "INVALID_MASK_SELECTION",
        ),
        (
            {"query": {"enabled_region_ordinals": [1, 1]}, "candidate_overrides": []},
            "INVALID_MASK_SELECTION",
        ),
        ({"query": {"enabled_region_ordinals": [1]}}, "INVALID_MASK_SELECTION"),
        (
            {"query": {"enabled_region_ordinals": [1]}, "candidate_overrides": [], "other": 1},
            "INVALID_MASK_SELECTION",
        ),
    ],
)
def test_http_rejects_invalid_full_selection_before_accept(base, body, code):
    client, app, _, _ = base
    response = client.post(
        "/api/photo_check/first/recalculate", headers={"Idempotency-Key": "bad"}, json=body
    )
    assert response.status_code == 422 and response.json()["error"]["code"] == code
    assert len(app.jobs.calls) == 1


def test_vector_adapter_uses_only_saved_vectors_and_guarded_catalog(base, package, monkeypatch):
    import product_search.infrastructure.stand_models as module

    _, app, files, _ = base
    app.accept_recalculation("recalc", "first", Selection((2,), (("1", ()),)))
    request = app.jobs.calls[-1][1]
    monkeypatch.setattr(
        module, "native_factories", lambda *a, **k: pytest.fail("recalc constructed model factory")
    )
    monkeypatch.setattr(files, "publish_query", lambda *a: pytest.fail("recalc constructed crops"))
    original_read = files.read

    def read(ref, **kwargs):
        assert ref != request["photo_ref"], "recalc read original image"
        return original_read(ref, **kwargs)

    monkeypatch.setattr(files, "read", read)
    calculator = module.StandVectorCalculator(
        runtime=verified(replace(package, max_wire_bytes=1048576, max_vector_bytes=1048576)),
        artifacts=files,
        catalog=app.catalog,
        corpus_version="frozen",
        processing_id="profile",
        permit=lambda: True,
        observe=lambda: {"timestamp": 10.0, "rss": 1, "mps": 0},
        clock=lambda: 10.0,
    )
    stages = []
    result = calculator(request, stages.append)
    assert stages == ["RANKING"] and len(result.results) == 7
    assert all(c.matches[0].status == "EXCLUDED" for c in result.results)


@pytest.mark.parametrize(
    "bad,code",
    [("grant", "STAND_NOT_READY"), ("rss", "RESOURCE_STOP"), ("identity", "INVALID_REQUEST")],
)
def test_vector_adapter_fails_closed(base, package, bad, code):
    from product_search.infrastructure.stand_models import StandVectorCalculator

    _, app, files, _ = base
    app.accept_recalculation("recalc", "first", Selection((1,)))
    request = deepcopy(app.jobs.calls[-1][1])
    if bad == "identity":
        request["processing_id"] = "foreign"
    calculator = StandVectorCalculator(
        runtime=verified(package),
        artifacts=files,
        catalog=app.catalog,
        corpus_version="frozen",
        processing_id="profile",
        permit=lambda: bad != "grant",
        observe=lambda: {
            "timestamp": 10.0,
            "rss": package.rss_ceiling_bytes + 1 if bad == "rss" else 1,
            "mps": 0,
        },
        clock=lambda: 10.0,
    )
    with pytest.raises(StandError, match=code):
        calculator(request, lambda stage: None)


@pytest.mark.parametrize(
    "state,outcome", [("FAILED", "TIMEOUT"), ("INTERRUPTED", "RESTART_INTERRUPTED")]
)
def test_unsuccessful_source_cannot_start_a_variant(base, state, outcome):
    _, app, _, _ = base
    app._current["first"].update(state=state, outcome=outcome)
    with pytest.raises(StandError, match="SOURCE_CHECK_NOT_READY"):
        app.accept_recalculation("bad-source", "first", Selection((1,)))


def test_complete_variant_rejects_result_which_ignored_selection(base):
    from product_search.search.stand_calculation import RecalculatedPhoto

    _, app, _, initial = base
    app.accept_recalculation("choice", "first", Selection((2,)))
    with pytest.raises(StandError, match="INVALID_OUTPUT"):
        app.finish_calculation("second", RecalculatedPhoto(initial.results))


def test_full_results_keep_match_links_for_excluded_candidate(base):
    client, app, _, _ = base
    app.accept_recalculation("exclude", "first", Selection((1,), (("1", ()),)))
    run_variant(app, "second")
    data = client.get("/api/photo_check/second/results?combination=openclip").json()
    assert data["completeness"] == "COMPLETE"
    assert {"candidate_id": "candidate-1", "catalog_photo_id": "1"} in data["available_matches"]


def test_recalc_rejects_pair_pointing_to_nonexistent_candidate_region(base):
    from dataclasses import replace

    from product_search.search.stand_calculation import calculate_recalculation

    _, app, _, _ = base
    child = app.accept_recalculation("foreign-region", "first", Selection((2,)))
    vectors = app.artifacts.read_query_vectors(child["query"], child["processing_id"])
    result = calculate_recalculation(
        vectors, app.catalog, "frozen", child["selection"], lambda s: None
    )
    result = replace(
        result,
        results=tuple(
            replace(
                c,
                matches=tuple(
                    replace(
                        m, pairs=tuple((q, 999, score, details) for q, c, score, details in m.pairs)
                    )
                    for m in c.matches
                ),
            )
            for c in result.results
        ),
    )
    with pytest.raises(StandError, match="INVALID_OUTPUT"):
        app.finish_calculation("second", result)


def test_recalc_rejects_pair_with_foreign_model_detail(base):
    from dataclasses import replace

    from product_search.search.stand_calculation import calculate_recalculation

    _, app, _, _ = base
    child = app.accept_recalculation("foreign-model", "first", Selection((2,)))
    vectors = app.artifacts.read_query_vectors(child["query"], child["processing_id"])
    result = calculate_recalculation(
        vectors, app.catalog, "frozen", child["selection"], lambda s: None
    )
    result = replace(
        result,
        results=tuple(
            replace(
                c,
                matches=tuple(
                    replace(
                        m,
                        pairs=tuple(
                            (q, ordinal, score, (("foreign_model", score),))
                            for q, ordinal, score, details in m.pairs
                        ),
                    )
                    for m in c.matches
                ),
            )
            for c in result.results
        ),
    )
    with pytest.raises(StandError, match="INVALID_OUTPUT"):
        app.finish_calculation("second", result)


def test_variant_cannot_replace_saved_query_with_no_nails(base):
    from product_search.search.stand_calculation import RecalculatedPhoto

    _, app, _, _ = base
    app.accept_recalculation("no-nails", "first", Selection((2,)))
    with pytest.raises(StandError, match="INVALID_OUTPUT"):
        app.finish_calculation("second", RecalculatedPhoto((), "NO_NAILS"))
