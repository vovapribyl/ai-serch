from pathlib import Path

import pytest

from product_search.core.settings import Settings
from product_search.main import build_application
from product_search.search.stand_contracts import StandError


def settings(tmp_path):
    return Settings(
        "127.0.0.1",
        8000,
        "postgresql+psycopg://stand:secret@127.0.0.1:5432/stand_test",
        tmp_path,
        Path(__file__).resolve().parents[1],
    )


def test_main_routes_stand_mode_to_explicit_composition(tmp_path, monkeypatch):
    import product_search.infrastructure.stand_composition as composition

    sentinel = object()
    monkeypatch.setenv("MVP_MODE", "stand")
    monkeypatch.setattr(composition, "build_stand_application", lambda value: sentinel)
    assert build_application(settings(tmp_path)) is sentinel


def test_missing_profile_fails_before_database_engine_creation(tmp_path, monkeypatch):
    import product_search.infrastructure.stand_composition as composition

    monkeypatch.setenv("MVP_MODE", "stand")
    for key in (
        "MVP_STAND_PROFILE",
        "MVP_STAND_PROFILE_SHA256",
        "MVP_STAND_AUTHORIZATION",
        "MVP_STAND_AUTHORIZATION_SHA256",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(
        composition, "create_engine", lambda *a, **k: pytest.fail("DB touched before valid profile")
    )
    with pytest.raises(StandError, match="STAND_NOT_READY"):
        build_application(settings(tmp_path))


from tests.test_stand_history_repository import database
from tests.test_stand_profile import frozen, http_setup, package, profile_files, write

__all__ = ["database", "frozen", "http_setup", "package", "profile_files"]


def test_composition_does_not_connect_or_start_processes_at_build(
    profile_files, tmp_path, monkeypatch
):
    import product_search.infrastructure.stand_composition as composition
    from product_search.infrastructure.stand_catalog import load_catalog
    from product_search.infrastructure.stand_profile import load_stand_profile

    ref, auth, value = profile_files
    profile = load_stand_profile(Path(ref["path"]), ref["sha256"], auth)
    corpus = value["bindings"]["corpus_manifest_ref"]
    frozen_catalog = load_catalog(corpus["path"], corpus["sha256"], corpus["ledger_sha256"])
    monkeypatch.setattr(composition, "verify_static_inputs", lambda p: frozen_catalog)

    class Engine:
        def execution_options(self, **kwargs):
            return self

        def connect(self):
            pytest.fail("SQL during construction")

    monkeypatch.setattr(composition, "create_engine", lambda *args, **kwargs: Engine())
    configured = Settings(
        "127.0.0.1",
        8000,
        "postgresql+psycopg://stand_test:secret@127.0.0.1:5432/stand_test_synthetic",
        tmp_path,
        Path.cwd(),
    )
    api = composition.compose_stand_application(configured, profile)
    assert api.state.stand.jobs.active is None
    assert api.state.stand.jobs.driver.child is None
    assert api.state.stand.status()["can_start"] is False


def test_composed_startup_recovers_sql_and_duplicate_does_not_launch_worker(
    database, profile_files, tmp_path, monkeypatch
):
    import time

    from fastapi.testclient import TestClient

    import product_search.infrastructure.stand_composition as composition
    from product_search.infrastructure.stand_catalog import load_catalog
    from product_search.infrastructure.stand_profile import load_stand_profile
    from product_search.search.stand_application import StandApplication
    from tests.test_stand_api import image_bytes, upload
    from tests.test_stand_application import Jobs

    ref, auth, value = profile_files
    url = database.url
    schema = database.get_execution_options()["schema_translate_map"][None]
    target = {
        "host": url.host,
        "port": url.port,
        "database": url.database,
        "user": url.username,
        "schema": schema,
    }
    value["bindings"]["database_target_ref"] = write(
        Path(ref["path"]).parent / "db-target.json", target
    )
    ref = write(Path(ref["path"]), value)
    auth = write(
        Path(auth["path"]),
        {
            "status": "APPROVED_BY_OWNER",
            "action": "PHOTO_CHECK_INITIAL",
            "profile_sha256": ref["sha256"],
            "expires_at": time.time() + 3600,
        },
    )
    profile = load_stand_profile(Path(ref["path"]), ref["sha256"], auth)
    corpus = value["bindings"]["corpus_manifest_ref"]
    frozen_catalog = load_catalog(corpus["path"], corpus["sha256"], corpus["ledger_sha256"])
    monkeypatch.setattr(composition, "verify_static_inputs", lambda p: frozen_catalog)
    monkeypatch.setattr(composition, "create_engine", lambda *args, **kwargs: database)
    configured = Settings(
        "127.0.0.1", 8000, url.render_as_string(hide_password=False), tmp_path, Path.cwd()
    )
    api = composition.compose_stand_application(configured, profile)
    app = api.state.stand
    # Simulate a committed command whose previous HTTP process has disappeared.
    old = StandApplication(
        app.history,
        Jobs(),
        lambda: "old",
        lambda: "2026-10-21T10:00:00Z",
        app.context,
        artifacts=app.artifacts,
        catalog=app.catalog,
    )
    old.accept_upload("one", image_bytes(), "image/png")
    assert app.history.get("old")["state"] == "QUEUED"
    with TestClient(api) as client:
        assert client.get("/api/status").json()["can_start"] is True
        assert client.get("/api/photo_check/old").json()["outcome"] == "RESTART_INTERRUPTED"
        response = upload(client, key="one")
        assert response.status_code == 200
        assert response.json()["id"] == "old"
        assert app.jobs.driver.child is None
    assert app.jobs.driver.lease is None


def test_worker_recalculation_skips_model_preflight_and_device_binding(profile_files, monkeypatch):
    import os
    import time
    from types import SimpleNamespace

    import product_search.infrastructure.stand_composition as module
    from product_search.infrastructure.nail_build_composition import publish_private_json
    from product_search.search.stand_contracts import Selection

    ref, auth, data = profile_files
    root = Path(data["bindings"]["shared_runtime_root"])
    owner = {"run_ref": "variant", "owner_token": "a" * 32, "epoch": 1}
    request = {
        "kind": "MASK_RECALCULATION",
        "processing_id": "profile",
        "corpus_version": "frozen",
        "photo_ref": "a" * 64,
        "photo_sha": "a" * 64,
        "query": {},
        "selection": {"query_enabled_region_ordinals": [1], "candidate_overrides": [["1", []]]},
    }
    control = {
        "owner": owner,
        "command": request,
        "lease_fd": 1,
        "end_at": time.monotonic() + 20,
        "profile_path": ref["path"],
        "profile_sha256": ref["sha256"],
        "authorization": auth,
    }
    control_ref = write(root / "control.json", control)
    publish_private_json(
        root / (owner["owner_token"] + "-observation.json"),
        {
            "owner_token": owner["owner_token"],
            "pid": os.getpid(),
            "timestamp": time.monotonic(),
            "rss": 1,
            "mps": 0,
        },
    )
    calls = []

    def preflight(profile, *, models=True):
        calls.append(models)
        return object()

    monkeypatch.setattr(module, "verify_static_inputs", preflight)
    monkeypatch.setattr(
        module, "verify_localization", lambda *a, **k: pytest.fail("recalc touched localization")
    )
    monkeypatch.setattr(
        module,
        "StandCatalog",
        lambda *a: SimpleNamespace(snapshot=lambda v: {"photos": [{"photo_id": "1"}]}),
    )

    def vector_calculator(**dependencies):
        calls.append("vector")
        return lambda request, report: "result"

    # A prospective role is injected to verify selection of the vector-only path.
    monkeypatch.setattr(module, "StandVectorCalculator", vector_calculator, raising=False)

    def host(owner, command, calculate, exchange, *args, **kwargs):
        assert calculate(command, lambda stage: None) == "result"
        assert exchange.selection == Selection((1,), (("1", ()),))

    monkeypatch.setattr(module, "run_stand_worker", host)
    module.worker_main(control_ref["path"], control_ref["sha256"])
    assert calls == [False, "vector"]
