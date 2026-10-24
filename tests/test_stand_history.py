"""Grouped history is a read model; listing and restoring never calculate."""

import pytest
from sqlalchemy import insert, select, update

from product_search.infrastructure.stand_repository import checks
from product_search.search.stand_contracts import StandError
from tests.test_stand_api import setup as http_setup
from tests.test_stand_application import app
from tests.test_stand_calculation import setup as calculation_setup
from tests.test_stand_history_repository import database, saved
from tests.test_stand_recalculation import base, persist_base, run_variant

__all__ = ["app", "base", "calculation_setup", "database", "http_setup", "saved"]


def summary(id="one"):
    return {
        "id": id,
        "kind": "INITIAL",
        "parent_photo_check_id": None,
        "root_photo_check_id": "one",
        "created_at": "2026-10-22T10:00:00Z",
        "state": "FAILED",
        "outcome": "TIMEOUT",
        "expected_source_row_input": "118",
        "duration_ms": 123,
        "photo_ref": None,
    }


def test_empty_page_and_validated_limits_precede_storage(app):
    calls = []
    app.history.page = lambda **kw: calls.append(kw) or {"groups": [], "next_key": None}
    assert app.history_page() == {"groups": [], "next_cursor": None}
    assert calls[0]["limit"] == 20
    for limit in (0, 101, True, "20"):
        with pytest.raises(StandError, match="INVALID_REQUEST"):
            app.history_page(limit=limit)
    assert len(calls) == 1


def test_cursor_binds_mode_group_and_rejects_malformed_tokens(app):
    calls = []

    def page(**kw):
        calls.append(kw)
        return {
            "groups": [
                {
                    "root_photo_check_id": "one",
                    "root_deleted": False,
                    "check_count": 2,
                    "latest_created_at": "2026-10-22T10:00:00Z",
                }
            ],
            "next_key": ("2026-10-22T10:00:00Z", "one"),
        }

    app.history.page = page
    token = app.history_page(limit=1)["next_cursor"]
    assert token
    app.history_page(cursor=token)
    assert calls[-1]["after"] == ("2026-10-22T10:00:00Z", "one")
    for value in ("", "bad token", "A" * 5000):
        with pytest.raises(StandError, match="INVALID_REQUEST"):
            app.history_page(cursor=value)
    with pytest.raises(StandError, match="INVALID_REQUEST"):
        app.history_page(root_id="one", cursor=token)


def test_current_result_precedes_persisted_summary_without_loading_rankings(app):
    current = summary()
    current.update(state="COMPLETED", outcome="OK", history_status="FAILED")
    app._current["one"] = current
    app.history.page = lambda **kw: {
        "group": {"root_photo_check_id": "one", "root_deleted": False, "check_count": 1},
        "items": [summary()],
        "next_key": None,
    }
    app.history.get = lambda *a: pytest.fail("list loaded full result")
    result = app.history_page(root_id="one")
    assert result["items"][0]["state"] == "COMPLETED" and result["items"][0]["outcome"] == "OK"
    assert result["items"][0]["duration_ms"] == 123


def test_history_read_error_is_not_empty_success(app):
    def broken(**kw):
        raise OSError("private path must not escape")

    app.history.page = broken
    with pytest.raises(StandError, match="STORAGE_ERROR"):
        app.history_page()


def seed(repo, record, command, count=23):
    for i in range(count):
        id = f"g{i:03}"
        row = dict(
            record, id=id, state="COMPLETED", outcome="NO_NAILS", created_at="2026-10-22T10:00:00Z"
        )
        repo.accept(dict(command, key=id, check_id=id), row)


def test_sql_group_pages_default_and_ties_are_stable(saved):
    repo, record, command = saved
    seed(repo, record, command)
    first = repo.page(root_id=None, after=None, limit=20)
    assert len(first["groups"]) == 20 and first["next_key"]
    second = repo.page(root_id=None, after=first["next_key"], limit=20)
    assert [x["root_photo_check_id"] for x in first["groups"] + second["groups"]] == [
        f"g{i:03}" for i in range(23)
    ]
    assert second["next_key"] is None


def test_sql_group_entries_exceed_page_keep_variants_when_root_hidden(saved):
    repo, record, command = saved
    seed(repo, record, command, count=1)
    with repo.engine.begin() as connection:
        parent = dict(connection.execute(select(checks)).mappings().one())
        connection.execute(
            insert(checks),
            [
                dict(
                    parent,
                    id=f"v{i:03}",
                    parent_id="g000",
                    kind="MASK_RECALCULATION",
                    selection={"query_enabled_region_ordinals": [1], "candidate_overrides": []},
                )
                for i in range(23)
            ],
        )
        connection.execute(
            update(checks)
            .where(checks.c.id == "g000")
            .values(delete_state="PENDING", delete_plan={})
        )
    first = repo.page(root_id="g000", after=None, limit=20)
    assert first["group"] == {
        "root_photo_check_id": "g000",
        "root_deleted": True,
        "check_count": 23,
    }
    second = repo.page(root_id="g000", after=first["next_key"], limit=20)
    assert [x["id"] for x in first["items"] + second["items"]] == [f"v{i:03}" for i in range(23)]
    assert all(x["parent_photo_check_id"] == "g000" for x in first["items"])
    with repo.engine.begin() as connection:
        connection.execute(update(checks).values(delete_state="PENDING", delete_plan={}))
    assert repo.page(root_id=None, after=None, limit=20)["groups"] == []
    with pytest.raises(StandError, match="NOT_FOUND"):
        repo.page(root_id="g000", after=None, limit=20)


def test_http_two_page_shapes_errors_and_no_store(http_setup):
    client, app, _ = http_setup
    app.history.page = lambda **kw: {"groups": [], "next_key": None}
    response = client.get("/api/photo_check")
    assert response.status_code == 200
    assert response.json() == {"groups": [], "next_cursor": None}
    assert response.headers["cache-control"] == "no-store"
    for query in ("limit=0", "limit=101", "limit=nope", "root_photo_check_id=", "cursor=invalid"):
        response = client.get("/api/photo_check?" + query)
        assert response.status_code == 422 and response.json()["error"]["code"] == "INVALID_REQUEST"
    app.history.page = lambda **kw: {
        "group": {"root_photo_check_id": "one", "root_deleted": True, "check_count": 1},
        "items": [summary()],
        "next_key": None,
    }
    response = client.get("/api/photo_check?root_photo_check_id=one")
    assert response.status_code == 200
    assert response.json()["items"][0]["thumbnail_url"] is None
    assert "photo_ref" not in response.text


def test_sql_restart_and_missing_file_open_variant_without_computation(database, base, monkeypatch):
    import product_search.search.stand_ranking as ranking
    from product_search.search.stand_application import StandApplication
    from product_search.search.stand_contracts import Selection

    app, repo, parent = persist_base(database, base)
    app.accept_recalculation("variant", "first", Selection((2,)))
    run_variant(app, "second")
    with repo.engine.begin() as connection:
        connection.execute(
            update(checks)
            .where(checks.c.id == "first")
            .values(delete_state="PENDING", delete_plan={})
        )
    monkeypatch.setattr(ranking, "rank", lambda *a, **kw: pytest.fail("history reranked"))
    restarted = StandApplication(
        repo,
        app.jobs,
        lambda: "unused",
        app.now,
        app.context,
        artifacts=app.artifacts,
        catalog=app.catalog,
    )
    page = restarted.history_page(root_id="first")
    assert page["group"]["root_deleted"] is True and page["items"][0]["id"] == "second"
    result = restarted.results("second", "openclip")
    assert result["completeness"] == "COMPLETE"
    (app.artifacts.root / parent["photo_ref"]).unlink()
    assert restarted.history_page(root_id="first")["items"][0]["thumbnail_ref"] is None
    assert restarted.describe("second")["query"]["completeness"] == "PARTIAL"
    assert restarted.results("second", "openclip")["completeness"] == "PARTIAL"
    assert len(app.jobs.calls) == 2


def test_group_cursor_cannot_be_used_for_another_group(app):
    app.history.page = lambda **kw: {
        "group": {"root_photo_check_id": kw["root_id"], "root_deleted": False, "check_count": 2},
        "items": [summary()],
        "next_key": ("2026-10-22T10:00:00Z", "one"),
    }
    token = app.history_page(root_id="one", limit=1)["next_cursor"]
    with pytest.raises(StandError, match="INVALID_REQUEST"):
        app.history_page(root_id="two", cursor=token)


def test_http_read_failure_unknown_group_and_maximum_page(http_setup):
    client, app, _ = http_setup
    calls = []
    app.history.page = lambda **kw: calls.append(kw) or {"groups": [], "next_key": None}
    assert client.get("/api/photo_check?limit=100").status_code == 200
    assert calls[-1]["limit"] == 100

    def missing(**kw):
        raise StandError("NOT_FOUND")

    app.history.page = missing
    assert client.get("/api/photo_check?root_photo_check_id=missing").status_code == 404

    def broken(**kw):
        raise OSError("private database information")

    app.history.page = broken
    response = client.get("/api/photo_check")
    assert response.status_code == 500 and response.json()["error"]["code"] == "STORAGE_ERROR"
    assert "private" not in response.text


def test_sql_interrupted_history_after_restart_does_not_resume(saved, monkeypatch):
    repo, record, command = saved
    repo.accept(command, record)
    assert repo.interrupt_unfinished("2026-10-23T10:00:00Z") == 1
    monkeypatch.setattr(
        repo.artifacts, "read", lambda *a, **kw: pytest.fail("metadata listing loaded assets")
    )
    page = repo.page(root_id="first", after=None, limit=20)
    assert page["items"][0]["state"] == "INTERRUPTED"
    assert page["items"][0]["outcome"] == "RESTART_INTERRUPTED"


def test_sql_hidden_or_foreign_original_not_offered_as_thumbnail(database, base):
    from product_search.infrastructure.stand_repository import assets

    app, repo, _ = persist_base(database, base)
    with repo.engine.begin() as connection:
        connection.execute(
            update(assets).where(assets.c.kind == "ORIGINAL").values(availability="UNAVAILABLE")
        )
    assert app.history_page(root_id="first")["items"][0]["thumbnail_ref"] is None


def test_nested_malformed_cursor_is_a_request_error(app):
    import base64

    cursor = base64.urlsafe_b64encode(("[" * 1530 + "]" * 1530).encode()).decode().rstrip("=")
    assert len(cursor) <= 4096
    with pytest.raises(StandError, match="INVALID_REQUEST"):
        app.history_page(cursor=cursor)
