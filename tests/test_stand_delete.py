"""Only confirmed cleanup is deletion; shared content and the corpus survive."""

import pytest
from sqlalchemy import event, func, select

from product_search.infrastructure.stand_repository import (
    StandHistory,
    assets,
    checks,
    commands,
    groups,
    query,
    units,
    uses,
)
from product_search.search.stand_application import StandApplication
from product_search.search.stand_contracts import Selection, StandError
from tests.test_stand_api import setup as http_setup
from tests.test_stand_calculation import setup as calculation_setup
from tests.test_stand_history_repository import database
from tests.test_stand_recalculation import base, persist_base, run_variant

__all__ = ["base", "calculation_setup", "database", "http_setup"]


def setup_variant(database, base):
    app, repo, parent = persist_base(database, base)
    app.accept_recalculation("child-key", "first", Selection((2,)))
    run_variant(app, "second")
    app.jobs.active = None
    return app, repo, parent


def test_sql_delete_parent_preserves_child_query_assets_and_tombstone(database, base):
    app, repo, parent = setup_variant(database, base)
    before = app.get("second")
    source = app.artifacts.read(parent["photo_ref"])
    app.delete("first")
    with pytest.raises(StandError, match="NOT_FOUND"):
        app.get("first")
    assert app.get("second") == before
    assert app.artifacts.read(parent["photo_ref"]) == source
    page = app.history_page(root_id="first")
    assert page["group"]["root_deleted"] is True
    assert repo.lookup("one")["deleted"] is True
    with pytest.raises(StandError, match="PHOTO_CHECK_DELETED"):
        app.accept_upload("one", source, "image/png")
    app.delete("first")
    assert app.results("second", "openclip")["completeness"] == "COMPLETE"


def test_sql_last_variant_removes_owned_files_metadata_but_preserves_corpus(database, base):
    app, repo, _parent = setup_variant(database, base)
    corpus_ref = app.artifacts.publish(b"synthetic corpus file", "image/png")
    with repo.engine.begin() as conn:
        conn.execute(
            assets.insert(),
            {
                "id": corpus_ref,
                "kind": "IMAGE",
                "scope": "CORPUS",
                "content_ref": corpus_ref,
                "digest": corpus_ref,
                "mime": "image/png",
                "bytes": 21,
                "availability": "AVAILABLE",
            },
        )
        conn.execute(uses.insert(), {"asset_id": corpus_ref, "check_id": "second"})
    app.delete("first")
    app.delete("second")
    app.delete("second")
    assert app.artifacts.read(corpus_ref) == b"synthetic corpus file"
    assert [p.name for p in app.artifacts.root.iterdir()] == [corpus_ref]
    with repo.engine.connect() as conn:
        for table in (checks, groups, query, uses, units):
            assert conn.execute(select(func.count()).select_from(table)).scalar_one() == 0
        assert (
            conn.execute(
                select(func.count()).select_from(commands).where(commands.c.deleted == True)
            ).scalar_one()
            == 2
        )
    assert app.history_page()["groups"] == []


def test_cleanup_failure_is_hidden_not_success_and_retry_survives_restart(
    database, base, monkeypatch
):
    app, repo, _ = setup_variant(database, base)
    original = app.artifacts.release
    hits = []

    def fail(ref, **kw):
        hits.append(ref)
        raise OSError("private cleanup path")

    monkeypatch.setattr(app.artifacts, "release", fail)
    with pytest.raises(StandError, match="DELETE_FAILED"):
        app.delete("first")
    assert hits
    with pytest.raises(StandError, match="NOT_FOUND"):
        app.get("first")
    with repo.engine.connect() as conn:
        row = conn.execute(select(checks).where(checks.c.id == "first")).mappings().one()
        assert row["delete_state"] == "PENDING" and row["delete_plan"]
    assert app.status()["can_start"] is False
    with pytest.raises(StandError, match="DELETE_FAILED"):
        app.delete("first")
    fresh = StandApplication(
        StandHistory(repo.engine, artifacts=app.artifacts, bindings=repo.bindings),
        app.jobs,
        lambda: "unused",
        app.now,
        app.context,
        artifacts=app.artifacts,
        catalog=app.catalog,
    )
    monkeypatch.setattr(app.artifacts, "release", original)
    fresh.delete("first")
    assert fresh.get("second")["id"] == "second"
    with repo.engine.connect() as conn:
        assert conn.execute(select(checks).where(checks.c.id == "first")).first() is None


def test_sql_mark_failure_rolls_back_visibility_uses_and_key(database, base):
    app, repo, _ = setup_variant(database, base)
    before = app.get("first")

    def fail(conn, cursor, statement, parameters, context, many):
        if statement.lstrip().startswith("UPDATE") and "stand_commands" in statement:
            raise OSError("synthetic receipt failure")

    event.listen(repo.engine, "before_cursor_execute", fail)
    try:
        with pytest.raises(StandError, match="DELETE_FAILED"):
            app.delete("first")
    finally:
        event.remove(repo.engine, "before_cursor_execute", fail)
    assert app.get("first") == before and repo.lookup("one")["deleted"] is False
    with repo.engine.connect() as conn:
        row = conn.execute(select(checks).where(checks.c.id == "first")).mappings().one()
        assert row["delete_state"] == "ACTIVE" and row["delete_plan"] is None
        assert (
            conn.execute(
                select(func.count()).select_from(uses).where(uses.c.check_id == "first")
            ).scalar_one()
            > 0
        )


def test_http_delete_busy_failure_and_confirmed_empty_response(database, base, monkeypatch):
    client, original, _, _ = base
    app, repo, _ = setup_variant(database, base)
    # HTTP factory is bound to the base; install the persisted ports/current state.
    original.history = repo
    original._current = app._current
    original.artifacts = app.artifacts
    original.catalog = app.catalog
    original.jobs = app.jobs
    app.jobs.active = "other"
    response = client.delete("/api/photo_check/first")
    assert response.status_code == 409 and response.json()["error"]["code"] == "BUSY"
    app.jobs.active = None
    release = app.artifacts.release
    monkeypatch.setattr(
        app.artifacts, "release", lambda *a, **kw: (_ for _ in ()).throw(OSError("private path"))
    )
    response = client.delete("/api/photo_check/first")
    assert response.status_code == 500 and response.json()["error"]["code"] == "DELETE_FAILED"
    assert client.get("/api/photo_check/first").status_code == 404
    monkeypatch.setattr(app.artifacts, "release", release)
    for _ in range(2):
        response = client.delete("/api/photo_check/first")
        assert response.status_code == 204 and response.content == b""
        assert (
            "content-type" not in response.headers
            and response.headers["cache-control"] == "no-store"
        )


def test_release_rejects_changed_content_under_a_known_reference(tmp_path):
    from product_search.infrastructure.stand_artifacts import StandArtifacts

    store = StandArtifacts(tmp_path / "assets")
    ref = store.publish(b"original", "image/png")
    (store.root / ref).write_bytes(b"changed")
    with pytest.raises(StandError):
        store.release(ref, in_use=False, scope="STAND")
    assert (store.root / ref).read_bytes() == b"changed"


def test_delete_and_start_are_serialized_under_the_same_guard(database, base, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    app, repo, parent = setup_variant(database, base)
    payload = app.artifacts.read(parent["photo_ref"])
    entered, release, attempt = Event(), Event(), Event()
    original = app.artifacts.release
    paused = []

    def slow(ref, **kw):
        if not paused:
            paused.append(ref)
            entered.set()
            assert release.wait(5)
        return original(ref, **kw)

    monkeypatch.setattr(app.artifacts, "release", slow)

    def start():
        attempt.set()
        return app.accept_upload("after-delete", payload, "image/png")

    with ThreadPoolExecutor(max_workers=2) as pool:
        deletion = pool.submit(app.delete, "first")
        assert entered.wait(5)
        creation = pool.submit(start)
        assert attempt.wait(5)
        assert not creation.done()
        release.set()
        deletion.result(timeout=5)
        accepted = creation.result(timeout=5)
    assert accepted["id"] == "third" and repo.get("first") is None
    assert len(app.jobs.calls) == 3


def test_restart_resumes_unlink_before_progress_commit(database, base, monkeypatch):
    from types import SimpleNamespace

    app, repo, _ = setup_variant(database, base)
    original = repo.deletion_step
    failed = []

    def crash(identifier, ref):
        if not failed and not (app.artifacts.root / ref).exists():
            failed.append(ref)
            raise OSError("synthetic crash after unlink")
        return original(identifier, ref)

    monkeypatch.setattr(repo, "deletion_step", crash)
    with pytest.raises(StandError, match="DELETE_FAILED"):
        app.delete("first")
    assert failed
    with repo.engine.connect() as conn:
        plan = conn.scalar(select(checks.c.delete_plan).where(checks.c.id == "first"))
        assert next(p for p in plan["assets"] if p["id"] == failed[0])["done"] is False
    fresh_repo = StandHistory(repo.engine, artifacts=app.artifacts, bindings=repo.bindings)
    fresh = StandApplication(
        fresh_repo,
        app.jobs,
        lambda: "unused",
        app.now,
        app.context,
        artifacts=app.artifacts,
        catalog=app.catalog,
    )
    fresh.jobs.available = False
    fresh.jobs.driver = SimpleNamespace(recovery_ready=lambda: True)
    assert fresh.recover_after_restart() == 0
    assert fresh_repo.pending_deletions() == () and fresh.get("second")["id"] == "second"


def test_last_query_cleanup_with_multiple_pending_checks(database, base, monkeypatch):
    app, repo, _ = setup_variant(database, base)
    original = app.artifacts.release
    monkeypatch.setattr(
        app.artifacts, "release", lambda *a, **kw: (_ for _ in ()).throw(OSError("failure"))
    )
    for id in ("first", "second"):
        with pytest.raises(StandError, match="DELETE_FAILED"):
            app.delete(id)
    assert len(repo.pending_deletions()) == 2
    monkeypatch.setattr(app.artifacts, "release", original)
    fresh = StandApplication(
        repo,
        app.jobs,
        lambda: "unused",
        app.now,
        app.context,
        artifacts=app.artifacts,
        catalog=app.catalog,
    )
    fresh.delete("second")
    fresh.delete("first")
    assert list(app.artifacts.root.iterdir()) == []
    with repo.engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(query)) == 0


def test_identical_photo_of_another_group_keeps_its_shared_content(database, base):
    app, _repo, parent = setup_variant(database, base)
    payload = app.artifacts.read(parent["photo_ref"])
    app.accept_upload("other-group", payload, "image/png")
    app.finish_calculation("third", base[3])
    app.jobs.active = None
    app.delete("first")
    app.delete("second")
    assert app.artifacts.read(parent["photo_ref"]) == payload
    assert app.results("third", "openclip")["completeness"] == "COMPLETE"
    app.delete("third")
    assert list(app.artifacts.root.iterdir()) == []


def test_finish_metadata_failure_keeps_durable_plan_for_retry(database, base, monkeypatch):
    app, repo, _ = setup_variant(database, base)
    original = repo.finish_delete
    monkeypatch.setattr(
        repo,
        "finish_delete",
        lambda *a: (_ for _ in ()).throw(OSError("synthetic final TX failure")),
    )
    with pytest.raises(StandError, match="DELETE_FAILED"):
        app.delete("first")
    with repo.engine.connect() as conn:
        plan = conn.scalar(select(checks.c.delete_plan).where(checks.c.id == "first"))
        assert all(p["done"] for p in plan["assets"])
    monkeypatch.setattr(repo, "finish_delete", original)
    app.delete("first")
    assert repo.get("first") is None


def test_concurrent_same_key_commits_one_command_check_and_job(database, base):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    app, repo, parent = setup_variant(database, base)
    payload = app.artifacts.read(parent["photo_ref"])
    barrier = Barrier(2)

    def start():
        barrier.wait(timeout=5)
        return app.accept_upload("same-concurrent-key", payload, "image/png")

    with ThreadPoolExecutor(max_workers=2) as pool:
        left = pool.submit(start)
        right = pool.submit(start)
        assert left.result(timeout=5)["id"] == right.result(timeout=5)["id"] == "third"
    with repo.engine.connect() as conn:
        assert (
            conn.scalar(
                select(func.count())
                .select_from(commands)
                .where(commands.c.key == "same-concurrent-key")
            )
            == 1
        )
        assert (
            conn.scalar(select(func.count()).select_from(checks).where(checks.c.id == "third")) == 1
        )
    assert len(app.jobs.calls) == 3


def test_failed_final_save_still_cleans_known_uncommitted_result_files(database, base):
    app, repo, parent = persist_base(database, base)
    # Seed the durable acceptance-only snapshot left by a rolled-back final TX.
    from sqlalchemy import delete

    with repo.engine.begin() as conn:
        conn.execute(delete(units))
        conn.execute(delete(uses).where(uses.c.check_id == "first"))
        conn.execute(
            delete(uses).where(uses.c.query_id == "first", uses.c.asset_id != parent["photo_ref"])
        )
        conn.execute(
            query.update()
            .where(query.c.id == "first")
            .values(
                payload={
                    "original": parent["photo_ref"],
                    "photo_sha": parent["photo_sha"],
                    "query": None,
                }
            )
        )
        conn.execute(assets.delete().where(assets.c.id != parent["photo_ref"]))
    app.delete("first")
    assert list(app.artifacts.root.iterdir()) == []


def test_commit_ambiguity_does_not_leave_shared_files_after_both_deletions(
    database, base, monkeypatch
):
    app, repo, _parent = setup_variant(database, base)
    original = repo.begin_delete
    once = True

    def commit_then_lose_response(check_id, **kwargs):
        nonlocal once
        plan = original(check_id, **kwargs)
        if check_id == "first" and once:
            once = False
            raise OSError("synthetic lost commit response")
        return plan

    monkeypatch.setattr(repo, "begin_delete", commit_then_lose_response)
    with pytest.raises(StandError, match="DELETE_FAILED"):
        app.delete("first")
    app.delete("second")
    app.delete("first")
    assert list(app.artifacts.root.iterdir()) == []
    assert repo.get("first") is None and repo.get("second") is None


def test_rolled_back_attempt_still_protects_active_shared_query(database, base, monkeypatch):
    app, repo, parent = setup_variant(database, base)
    original = repo.begin_delete

    def fail_before_mark(check_id, **kwargs):
        if check_id == "first":
            raise OSError("synthetic failure before TX")
        return original(check_id, **kwargs)

    monkeypatch.setattr(repo, "begin_delete", fail_before_mark)
    with pytest.raises(StandError, match="DELETE_FAILED"):
        app.delete("first")
    app.delete("second")
    assert app.get("first")["id"] == "first"
    assert app.artifacts.read(parent["photo_ref"])
    assert repo.deletion_state("first") == "ACTIVE"


def test_uncertain_owner_lookup_failure_keeps_cleanup_pending(database, base, monkeypatch):
    app, repo, _parent = setup_variant(database, base)
    original = repo.begin_delete

    def lose_first_commit(check_id, **kwargs):
        plan = original(check_id, **kwargs)
        if check_id == "first":
            raise OSError("synthetic lost commit response")
        return plan

    monkeypatch.setattr(repo, "begin_delete", lose_first_commit)
    with pytest.raises(StandError, match="DELETE_FAILED"):
        app.delete("first")
    files = set(app.artifacts.root.iterdir())
    monkeypatch.setattr(repo, "deletion_state", lambda _: (_ for _ in ()).throw(OSError()))
    with pytest.raises(StandError, match="DELETE_FAILED"):
        app.delete("second")
    assert set(app.artifacts.root.iterdir()) == files
    assert set(repo.pending_deletions()) == {"first", "second"}
