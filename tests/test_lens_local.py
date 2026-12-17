"""Local ML boundary: denied admission never starts a model or accepts replay output."""

import hashlib
import importlib
import json
from pathlib import Path

import pytest
from test_lens_jobs import photo


def test_lens_local_requires_new_profile_bound_grant_before_launch(tmp_path):
    m = importlib.import_module("product_search.infrastructure.lens_local")
    assert hasattr(m, "IsolatedMacCalculator"), "isolated native calculator missing"
    profile = {
        "schema": 1,
        "allowed_inputs": [hashlib.sha256(photo()).hexdigest()],
        "code": [],
        "pins": [],
        "limits": {"seconds": 1200},
        "runtime_root": str(tmp_path),
        "versions": {"smart": "v1"},
        "catalog_version": "v1",
    }
    p = tmp_path / "profile.json"
    p.write_text(json.dumps(profile))
    p.chmod(0o600)
    calc = m.IsolatedMacCalculator(
        p, hashlib.sha256(p.read_bytes()).hexdigest(), tmp_path / "absent-grant.json"
    )
    with pytest.raises(ValueError, match="EXECUTION_NOT_AUTHORIZED"):
        calc.calculate(
            {"photo": photo(), "methods": ["smart"], "versions": {"smart": "v1"}, "catalog": "v1"}
        )


def test_lens_local_rejects_input_and_source_drift_without_sdk(tmp_path):
    m = importlib.import_module("product_search.infrastructure.lens_local")
    assert hasattr(m, "load_profile"), "profile integrity gate missing"
    dependency = tmp_path / "code.py"
    dependency.write_text("value=1\n")
    profile = {
        "schema": 1,
        "code": [
            {"path": str(dependency), "sha256": hashlib.sha256(dependency.read_bytes()).hexdigest()}
        ],
        "pins": [],
    }
    p = tmp_path / "profile.json"
    p.write_text(json.dumps(profile))
    p.chmod(0o600)
    sha = hashlib.sha256(p.read_bytes()).hexdigest()
    assert m.load_profile(p, sha)["schema"] == 1
    dependency.write_text("value=2\n")
    with pytest.raises(ValueError, match="PROFILE_CHANGED"):
        m.load_profile(p, sha)


def test_lens_native_geometry_and_legacy_modes_are_separate():
    m = importlib.import_module("product_search.infrastructure.lens_local")
    assert hasattr(m, "fragment_groups"), "native crop policy missing"
    assert m.fragment_groups((100, 100), [(1, [0, 0, 10, 20])]) == [(0, 0, 12, 22)]
    from product_search.infrastructure.lens_worker import LensMacWorker

    raw = {
        "status": "OK",
        "fragment": [1, 2],
        "nails": [1, 2],
        "standalone": {"fragment": [2, 1], "nails": [2, 1]},
    }
    assert LensMacWorker.method_outcome(raw, "fragment")["order"] == [2, 1]


def test_lens_native_matching_keeps_old_denominator_and_new_assigned_score():
    m = importlib.import_module("product_search.infrastructure.lens_local")
    assert hasattr(m, "nail_orders"), "real native scoring adapter missing"
    from product_search.search.nail_contracts import MODEL_DIMENSIONS, CatalogPhoto, PhotoEmbeddings

    def embedding(count, angled=False):
        vectors = []
        for key, dim in MODEL_DIMENSIONS:
            row = (
                (0.70710678, 0.70710678) + tuple(0.0 for _ in range(dim - 2))
                if angled
                else (1.0,) + tuple(0.0 for _ in range(dim - 1))
            )
            vectors.append((key, tuple(row for _ in range(count))))
        return PhotoEmbeddings(1, "0" * 64, tuple(range(1, count + 1)), tuple(vectors))

    smart, old = m.nail_orders(
        embedding(2),
        {1: CatalogPhoto("one", embedding(1)), 2: CatalogPhoto("two", embedding(2, True))},
    )
    assert smart == [1, 2] and old == [2, 1]


def test_lens_local_catalog_images_require_login_and_pinned_bytes(tmp_path):
    m = importlib.import_module("product_search.infrastructure.lens_local")
    assert hasattr(m, "CatalogImages"), "private real thumbnails missing"
    from fastapi.testclient import TestClient
    from test_lens import fixture

    from product_search.web.lens import create_lens_app

    app, _, _, _ = fixture()
    p = tmp_path / "thumb.png"
    p.write_bytes(photo())
    images = m.CatalogImages(
        "v1", {1: {"path": str(p), "sha256": hashlib.sha256(photo()).hexdigest()}}
    )
    client = TestClient(create_lens_app(app, catalog_images=images), base_url="https://lens.test")
    assert client.get("/api/catalog/v1/1/image").status_code == 401
    client.post(
        "/api/login",
        json={"login": "admin", "password": "correct horse battery"},
        headers={"origin": "https://lens.test"},
    )
    assert client.get("/api/catalog/v1/1/image").content == photo()
    assert client.get("/api/catalog/v1/999/image").status_code == 404
    p.write_bytes(b"changed")
    assert client.get("/api/catalog/v1/1/image").status_code == 400


def test_lens_stage_admission_requires_pinned_unexpired_grant(tmp_path):
    m = importlib.import_module("product_search.infrastructure.lens_local")
    assert hasattr(m, "verify_grant"), "independently pinned grant verifier missing"
    profile = {"grant_id": "trial-1", "max_grant_seconds": 1800}
    path = tmp_path / "grant.json"
    value = {
        "status": "APPROVED_BY_OWNER",
        "action": "LENS_LOCAL_SEARCH_ONCE",
        "profile_sha256": "p",
        "input_sha256": "i",
        "grant_id": "trial-1",
        "max_admissions": 1,
        "issued_at": 100,
        "expires_at": 200,
    }
    path.write_text(json.dumps(value))
    path.chmod(0o600)
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    assert m.verify_grant(profile, path, sha, "p", "i", now=150)["grant_id"] == "trial-1"
    path.write_text(json.dumps(value, indent=2))
    with pytest.raises(ValueError, match="EXECUTION_NOT_AUTHORIZED"):
        m.verify_grant(profile, path, sha, "p", "i", now=150)
    path.write_text(json.dumps(value))
    value["expires_at"] = float("inf")
    path.write_text(json.dumps(value))
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="EXECUTION_NOT_AUTHORIZED"):
        m.verify_grant(profile, path, sha, "p", "i", now=150)


def test_lens_catalog_rejects_shifted_model_ordinals_before_ml(tmp_path):
    m = importlib.import_module("product_search.infrastructure.lens_local")
    assert hasattr(m, "validated_catalog"), "catalog lineage gate missing"
    from product_search.search.nail_contracts import MODEL_DIMENSIONS

    def write(name, data):
        p = tmp_path / name
        p.write_text(json.dumps(data))
        return p

    geometry = write(
        "geometry.json",
        [
            {
                "product_id": 1,
                "photo_id": "photo",
                "photo_sha256": "0" * 64,
                "masks": [[1, [0, 0, 1, 1]]],
            }
        ],
    )
    write(
        "source-ledger.json",
        [
            {
                "state": "READY",
                "source": {"product_record_id": 1, "catalog_photo_id": "photo"},
                "input_sha": "0" * 64,
            }
        ],
    )
    part = {
        "profile": {"version": "one"},
        "photos": [["photo", 1, "unused", "0" * 64]],
        "vectors": [
            ["photo", 2 if key == "dinov2_b14" else 1, key, [1.0] + [0.0] * (dim - 1)]
            for key, dim in MODEL_DIMENSIONS
        ],
    }
    p = write("part.json", part)
    write(
        "catalog-index.json",
        {
            "profile": part["profile"],
            "partitions": [{"path": p.name, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}],
        },
    )
    profile = {
        "indices": {"catalog_root": str(tmp_path), "geometry": str(geometry)},
        "expected_ids": [1],
    }
    with pytest.raises(ValueError, match="CATALOG_MISMATCH"):
        m.validated_catalog(profile)


def test_lens_query_write_failure_cleans_pixels_and_releases_device(tmp_path, monkeypatch):
    m = importlib.import_module("product_search.infrastructure.lens_local")
    import os
    from contextlib import contextmanager

    from product_search.infrastructure.nail_runtime import FileLease

    root = tmp_path / "run"
    shared = tmp_path / "shared"
    shared.mkdir(mode=0o700)
    profile = {
        "schema": 1,
        "allowed_inputs": [hashlib.sha256(photo()).hexdigest()],
        "code": [],
        "pins": [],
        "limits": {"seconds": 1200, "min_available_bytes": 1},
        "runtime_root": str(root),
        "shared_runtime_root": str(shared),
        "versions": {"smart": "v1"},
        "catalog_version": "v1",
        "grant_id": "one",
    }
    p = tmp_path / "profile.json"
    p.write_text(json.dumps(profile))
    p.chmod(0o600)
    monkeypatch.setattr(m, "verify_grant", lambda *args, **kwargs: {})
    monkeypatch.setattr(
        m, "observation", lambda *args: {"pressure": 1, "available": 100, "rss": 0, "swapouts": 0}
    )
    original = os.fdopen

    @contextmanager
    def broken(fd, mode):
        with original(fd, mode) as stream:
            stream.write(b"partial")
            stream.flush()
            raise OSError("synthetic write failure")
            yield stream

    monkeypatch.setattr(
        m.os, "fdopen", lambda fd, mode: broken(fd, mode) if mode == "wb" else original(fd, mode)
    )
    calc = m.IsolatedMacCalculator(
        p, hashlib.sha256(p.read_bytes()).hexdigest(), tmp_path / "grant", grant_sha="approved"
    )
    with pytest.raises(OSError, match="synthetic write failure"):
        calc.calculate(
            {"photo": photo(), "methods": ["smart"], "versions": {"smart": "v1"}, "catalog": "v1"}
        )
    assert not list(root.rglob("*.png"))
    lease = FileLease(shared, "device.lock")
    assert lease.try_acquire()
    lease.release()


def test_lens_child_stage_ticket_is_single_use(tmp_path):
    m = importlib.import_module("product_search.infrastructure.lens_local")
    import os
    import time

    run = tmp_path / "stage"
    run.mkdir(mode=0o700)
    (run / "query.png").write_bytes(photo())
    input_sha = hashlib.sha256(photo()).hexdigest()
    nonce = "private-pipe-token"
    now = time.time()
    profile = {"grant_id": "one", "max_grant_seconds": 1800, "runtime_root": str(tmp_path)}
    g = {
        "status": "APPROVED_BY_OWNER",
        "action": "LENS_LOCAL_SEARCH_ONCE",
        "profile_sha256": "p",
        "input_sha256": input_sha,
        "grant_id": "one",
        "max_admissions": 1,
        "issued_at": now - 1,
        "expires_at": now + 100,
    }
    path = tmp_path / "grant.json"
    path.write_text(json.dumps(g))
    path.chmod(0o600)
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    claim = {
        "parent_pid": os.getppid(),
        "grant_sha": sha,
        "profile_sha256": "p",
        "input_sha": input_sha,
        "nonce_sha": hashlib.sha256(nonce.encode()).hexdigest(),
    }
    c = tmp_path / "one.claim"
    c.write_text(json.dumps(claim))
    c.chmod(0o600)
    ticket = {
        "stage": "localize",
        "profile_sha256": "p",
        "parent_pid": os.getppid(),
        "run": str(run),
        "grant_path": str(path),
        "grant_sha": sha,
        "input_sha": input_sha,
        "nonce": nonce,
    }

    def pipe():
        read, write = os.pipe()
        os.write(write, json.dumps(ticket).encode())
        os.close(write)
        return read

    assert m.admit_stage(profile, "p", pipe(), "localize", run)["input_sha"] == input_sha
    with pytest.raises(FileExistsError):
        m.admit_stage(profile, "p", pipe(), "localize", run)


def test_lens_cleanup_attempts_every_image_and_releases_lock_on_unlink_failure(
    tmp_path, monkeypatch
):
    m = importlib.import_module("product_search.infrastructure.lens_local")
    from product_search.infrastructure.nail_runtime import FileLease

    shared = tmp_path / "shared"
    shared.mkdir(mode=0o700)
    root = tmp_path / "run"
    profile = {
        "schema": 1,
        "allowed_inputs": [hashlib.sha256(photo()).hexdigest()],
        "code": [],
        "pins": [],
        "limits": {"seconds": 1200, "min_available_bytes": 1},
        "runtime_root": str(root),
        "shared_runtime_root": str(shared),
        "versions": {"smart": "v1"},
        "catalog_version": "v1",
        "grant_id": "one",
    }
    p = tmp_path / "profile.json"
    p.write_text(json.dumps(profile))
    p.chmod(0o600)
    monkeypatch.setattr(m, "verify_grant", lambda *args, **kwargs: {})
    monkeypatch.setattr(
        m, "observation", lambda *args: {"pressure": 1, "available": 100, "rss": 0, "swapouts": 0}
    )

    def stage(self, profile, name, run, *args):
        data = {
            "localize": {"status": "OK"},
            "legacy": {"full": [1]},
            "classify": {"category": "NAILS"},
        }[name]
        (run / (name + ".json")).write_text(json.dumps(data))
        (run / "crop.png").write_bytes(photo())
        return 1

    monkeypatch.setattr(m.IsolatedMacCalculator, "_stage", stage)
    attempted = []
    original = Path.unlink

    def unlink(path, *args, **kwargs):
        attempted.append(path.name)
        if path.name == "query.png":
            raise OSError("synthetic unlink denial")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink)
    calc = m.IsolatedMacCalculator(
        p, hashlib.sha256(p.read_bytes()).hexdigest(), tmp_path / "grant", grant_sha="approved"
    )
    with pytest.raises(ValueError, match="QUERY_CLEANUP_FAILED"):
        calc.calculate(
            {"photo": photo(), "methods": ["smart"], "versions": {"smart": "v1"}, "catalog": "v1"}
        )
    assert {"query.png", "crop.png"} <= set(attempted)
    lease = FileLease(shared, "device.lock")
    assert lease.try_acquire()
    lease.release()


def test_lens_profile_parses_the_bytes_whose_digest_was_verified(tmp_path, monkeypatch):
    m = importlib.import_module("product_search.infrastructure.lens_local")
    p = tmp_path / "profile.json"
    p.write_text(json.dumps({"schema": 1, "code": [], "pins": [], "allowed_inputs": ["approved"]}))
    p.chmod(0o600)
    sha = hashlib.sha256(p.read_bytes()).hexdigest()
    original = Path.read_bytes

    def changed(path):
        if path == p:
            return json.dumps(
                {"schema": 1, "code": [], "pins": [], "allowed_inputs": ["unapproved"]}
            ).encode()
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", changed)
    assert m.load_profile(p, sha)["allowed_inputs"] == ["approved"]


def test_lens_prepare_refuses_oversized_pixels_before_decoding(tmp_path):
    import scripts.prepare_lens_local as script

    assert hasattr(script, "prepare_control"), "bounded preparation decoder missing"
    from PIL import Image

    source = tmp_path / "large.png"
    Image.new("RGB", (2000, 1200)).save(source)
    with pytest.raises(ValueError, match="INVALID_CONTROL_INPUT"):
        script.prepare_control(source, tmp_path / "control.png")


@pytest.mark.parametrize(
    "field,value", [("pressure", 2), ("available", 9), ("rss", 21), ("swapouts", 4)]
)
def test_stop_records_only_trigger_and_limit(tmp_path, field, value):
    from product_search.infrastructure.lens_local import check_resources

    sample = {"pressure": 1, "available": 10, "rss": 20, "swapouts": 3, "secret": "private"}
    limits = {"min_available_bytes": 10, "rss_bytes": 20}
    check_resources(tmp_path, "localize", sample, limits, 3, 0)
    assert not list(tmp_path.iterdir())
    threshold = sample[field]
    sample[field] = value
    with pytest.raises(ValueError, match="RESOURCE_STOP"):
        check_resources(tmp_path, "localize", sample, limits, 3, 0)
    report = tmp_path / "stop.json"
    assert report.stat().st_mode & 0o777 == 0o600
    assert json.loads(report.read_text()) == {
        "stage": "localize",
        "metric": field,
        "observed": value,
        "limit": threshold,
    }


def test_warning_profile_keeps_other_limits(tmp_path):
    from product_search.infrastructure.lens_local import check_resources

    limits = {"min_available_bytes": 10, "rss_bytes": 20, "allow_pressure_warning": True}
    sample = {"pressure": 2, "available": 10, "rss": 20, "swapouts": 3}
    check_resources(tmp_path, "localize", sample, limits, 3, 0)
    for change in (
        {"pressure": 4},
        {"pressure": 0},
        {"available": 9},
        {"rss": 21},
        {"swapouts": 4},
    ):
        with pytest.raises(ValueError, match="RESOURCE_STOP"):
            check_resources(tmp_path, "localize", sample | change, limits, 3, 0)


def test_interactive_window_requires_explicit_session_and_binds_each_run(tmp_path):
    from product_search.infrastructure.lens_local import claim_path, verify_grant

    profile = {
        "interactive": True,
        "grant_id": "session",
        "max_grant_seconds": 28800,
        "runtime_root": str(tmp_path),
    }
    path = tmp_path / "grant"
    g = {
        "action": "LENS_LOCAL_INTERACTIVE",
        "grant_id": "session",
        "profile_sha256": "p",
        "status": "APPROVED_BY_OWNER",
        "max_admissions": None,
        "input_sha256": None,
        "issued_at": 1,
        "expires_at": 28801,
    }
    path.write_text(json.dumps(g))
    path.chmod(0o600)
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    for raw in (b"first", b"second"):
        assert verify_grant(profile, path, sha, "p", hashlib.sha256(raw).hexdigest(), now=2) == g
    for changes, now in (
        ({}, 28801),
        ({"interactive": False}, 2),
        ({"max_grant_seconds": 1800}, 2),
    ):
        with pytest.raises(ValueError):
            verify_grant(profile | changes, path, sha, "p", "a" * 64, now=now)
    assert claim_path(profile, "a") != claim_path(profile, "b")
    assert claim_path(profile, "a").parent == tmp_path
    assert claim_path(profile | {"interactive": False}, "a") == tmp_path / "session.claim"


def test_interactive_state_does_not_resume_previous_session(tmp_path):
    from product_search.infrastructure.lens_local import state_path

    profile = {"interactive": True, "runtime_root": str(tmp_path / "runtime"), "grant_id": "first"}
    assert state_path(profile) != state_path(profile | {"grant_id": "second"})
    assert state_path(profile | {"interactive": False}) == tmp_path / "lens-state.json"
