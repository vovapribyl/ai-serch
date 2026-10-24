"""History port against the explicitly owned temporary PostgreSQL."""

import os
from copy import deepcopy
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from product_search.infrastructure.stand_artifacts import StandArtifacts
from product_search.infrastructure.stand_repository import StandHistory, metadata
from product_search.search.stand_ranking import rank
from tests.helpers.stand_fixtures import photo, product


@pytest.fixture
def database():
    dsn = os.environ.get("STAND_TEST_DATABASE_URL")
    if os.environ.get("STAND_ALLOW_DB_TESTS") != "1" or not dsn:
        pytest.skip("requires owner-approved temporary stand database")
    url = make_url(dsn)
    assert url.drivername == "postgresql+psycopg" and url.host in ("localhost", "127.0.0.1")
    assert url.database.startswith("stand_test_")
    schema = "stand_test_" + uuid4().hex
    engine = create_engine(url, execution_options={"schema_translate_map": {None: schema}})
    try:
        with engine.begin() as conn:
            assert conn.execute(text("SELECT current_database()")).scalar_one() == url.database
            conn.execute(text(f'CREATE SCHEMA "{schema}"'))
            metadata.create_all(conn)
        yield engine
    finally:
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()


@pytest.fixture
def saved(database, tmp_path):
    assets = StandArtifacts(tmp_path / "assets")
    ref = assets.publish(b"synthetic photo", "image/png")
    bindings = {
        "corpus": {
            "corpus_version": "corpus",
            "manifest_ref": "manifest",
            "digest": "a" * 64,
            "profiles": {"catalog_photo_ids": ["1", "2"]},
        },
        "processing": {"id": "profile", "fingerprint": "b" * 64, "profiles": {"models": []}},
    }
    repo = StandHistory(database, artifacts=assets, bindings=bindings)
    record = {
        "corpus_version": "corpus",
        "processing_id": "profile",
        "catalog_photo_ids": ("1", "2"),
        "id": "first",
        "kind": "INITIAL",
        "parent_photo_check_id": None,
        "root_photo_check_id": "first",
        "state": "QUEUED",
        "stage": "WAITING",
        "outcome": None,
        "created_at": "2026-10-21T10:00:00Z",
        "expected_source_row_input": "21",
        "photo_ref": ref,
        "photo_sha": ref,
        "selection": None,
        "history_status": "SAVED",
        "cleanup_status": "NOT_STARTED",
        "result": (),
        "completeness": "NONE",
    }
    command = {
        "key": "key",
        "digest": "c" * 64,
        "kind": "INITIAL",
        "base_id": None,
        "check_id": "first",
        "deleted": False,
    }
    return repo, record, command


def test_accept_and_lookup_roundtrip_without_sql_rows_in_core(saved):
    repo, record, command = saved
    repo.accept(command, record)
    assert repo.lookup("key") == command
    loaded = repo.get("first")
    for field in (
        "id",
        "root_photo_check_id",
        "photo_ref",
        "photo_sha",
        "expected_source_row_input",
        "state",
        "selection",
        "catalog_photo_ids",
        "created_at",
    ):
        assert loaded[field] == record[field]
    assert loaded["result"] == () and loaded["completeness"] == "NONE"


def test_full_results_read_back_without_recomputation_and_detect_missing_part(saved):
    repo, record, command = saved
    repo.accept(command, record)
    record.update(
        state="COMPLETED",
        stage="FINISHED",
        outcome="OK",
        finished_at="2026-10-21T10:00:01Z",
        cleanup_status="CONFIRMED",
        result=rank(photo(1), (product(1), product(2))),
        completeness="COMPLETE",
    )
    repo.save(record)
    loaded = repo.get("first")
    assert loaded["result"] == record["result"] and loaded["completeness"] == "COMPLETE"
    assert len(loaded["result"]) == 7
    repo.save(record)  # immutable unit retry is harmless
    loaded["result"][0]
    with repo.engine.connect() as conn:
        unit = (
            conn.execute(
                select(metadata.tables["stand_units"]).where(
                    metadata.tables["stand_units"].c.kind == "RANKING"
                )
            )
            .mappings()
            .first()
        )
    (repo.artifacts.root / unit["asset_id"]).unlink()
    partial = repo.get("first")
    assert partial["completeness"] == "PARTIAL" and partial["history_status"] == "PARTIAL"
    assert partial["missing_parts"]


def test_failed_receipt_insert_rolls_back_new_query_group_check(saved):
    repo, record, command = saved
    repo.accept(command, record)
    record.update(state="FAILED", outcome="TECHNICAL_ERROR")
    repo.save(record)
    second = dict(record, id="second", root_photo_check_id="second", state="QUEUED", outcome=None)
    with pytest.raises(IntegrityError):
        repo.accept(dict(command, check_id="second"), second)
    assert repo.get("second") is None
    with repo.engine.connect() as conn:
        for name in ("stand_checks", "stand_groups", "stand_query", "stand_commands"):
            assert (
                conn.execute(select(func.count()).select_from(metadata.tables[name])).scalar_one()
                == 1
            )


def test_asset_ownership_constraints_are_enforced_by_postgres(saved):
    repo, record, command = saved
    repo.accept(command, record)
    table = metadata.tables["stand_asset_uses"]
    with repo.engine.begin() as conn:
        for extra in ({}, {"check_id": "first", "query_id": "first"}, {"query_id": "first"}):
            with pytest.raises(IntegrityError), conn.begin_nested():
                conn.execute(table.insert(), dict(asset_id=record["photo_ref"], **extra))


def test_snapshot_conflict_cannot_silently_rebind_existing_corpus(saved):
    from product_search.search.stand_contracts import StandError

    repo, record, command = saved
    repo.accept(command, record)
    record.update(state="FAILED", outcome="TECHNICAL_ERROR")
    repo.save(record)
    different = deepcopy(repo.bindings)
    different["corpus"]["digest"] = "d" * 64
    other = StandHistory(repo.engine, artifacts=repo.artifacts, bindings=different)
    second = dict(record, id="second", root_photo_check_id="second", state="QUEUED", outcome=None)
    with pytest.raises(StandError, match="STORAGE_ERROR"):
        other.accept(dict(command, key="other", check_id="second"), second)
    assert repo.get("second") is None and repo.lookup("other") is None


def test_core_with_real_history_retains_unsaved_complete_result_on_file_failure(saved):
    from product_search.search.stand_application import StandApplication
    from tests.test_stand_application import Jobs

    repo, record, _ = saved
    context = {k: record[k] for k in ("corpus_version", "processing_id", "catalog_photo_ids")}
    context.update(catalog_ready=True, models_ready=True, storage_ready=True)
    app = StandApplication(repo, Jobs(), lambda: "first", lambda: "2026-10-21T10:00:00Z", context)
    app.accept_initial("key", record["photo_ref"], record["photo_sha"])

    def fail_publish(*args):
        raise OSError("synthetic disk full")

    repo.artifacts.publish = fail_publish
    result = rank(photo(1), (product(1), product(2)))
    app.complete("first", result)
    assert app.get("first")["history_status"] == "FAILED"
    assert app.get("first")["completeness"] == "COMPLETE"
    restored = repo.get("first")
    assert restored["state"] == "QUEUED" and restored["result"] == ()


def test_metadata_failure_never_exposes_partially_published_units(saved):
    from sqlalchemy import event

    repo, record, command = saved
    repo.accept(command, record)
    record.update(
        state="COMPLETED",
        stage="FINISHED",
        outcome="OK",
        finished_at="2026-10-21T10:00:01Z",
        cleanup_status="CONFIRMED",
        result=rank(photo(1), (product(1), product(2))),
        completeness="COMPLETE",
    )
    writes = []

    def fail_second_unit(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO") and "stand_units" in statement:
            writes.append(True)
            if len(writes) == 2:
                raise RuntimeError("synthetic SQL failure")

    event.listen(repo.engine, "before_cursor_execute", fail_second_unit)
    try:
        with pytest.raises(RuntimeError, match="synthetic SQL failure"):
            repo.save(record)
    finally:
        event.remove(repo.engine, "before_cursor_execute", fail_second_unit)
    assert len(writes) == 2
    with repo.engine.connect() as conn:
        for table, count in (("stand_units", 0), ("stand_assets", 1), ("stand_asset_uses", 1)):
            assert (
                conn.execute(select(func.count()).select_from(metadata.tables[table])).scalar_one()
                == count
            )
    assert repo.get("first")["state"] == "QUEUED"


def test_unit_digest_disagreement_is_degraded_not_published_complete(saved):
    repo, record, command = saved
    repo.accept(command, record)
    record.update(
        state="COMPLETED",
        stage="FINISHED",
        outcome="OK",
        finished_at="2026-10-21T10:00:01Z",
        cleanup_status="CONFIRMED",
        result=rank(photo(1), (product(1), product(2))),
        completeness="COMPLETE",
    )
    repo.save(record)
    with repo.engine.begin() as conn:
        table = metadata.tables["stand_units"]
        conn.execute(table.update().where(table.c.check_id == "first").values(digest="bad digest"))
    degraded = repo.get("first")
    assert degraded["completeness"] != "COMPLETE" and degraded["missing_parts"]


def test_missing_original_is_explicit_but_saved_rankings_remain_available(saved):
    repo, record, command = saved
    repo.accept(command, record)
    record.update(
        state="COMPLETED",
        stage="FINISHED",
        outcome="OK",
        finished_at="2026-10-21T10:00:01Z",
        cleanup_status="CONFIRMED",
        result=rank(photo(1), (product(1), product(2))),
        completeness="COMPLETE",
    )
    repo.save(record)
    (repo.artifacts.root / record["photo_ref"]).unlink()
    loaded = repo.get("first")
    assert loaded["history_status"] == "PARTIAL" and loaded["original_available"] is False
    assert any(part["kind"] == "ORIGINAL" for part in loaded["missing_parts"])
    assert len(loaded["result"]) == 7 and len(loaded["result"][0].rankings) == 2


def test_error_and_timing_diagnostics_survive_history_readback(saved):
    repo, record, command = saved
    repo.accept(command, record)
    record.update(
        state="FAILED",
        outcome="TIMEOUT",
        elapsed_ms=1500,
        duration_ms=1500,
        current_model="dinov2_b14",
        error={"code": "TIMEOUT", "message": "Истёк срок проверки", "details": {}},
    )
    repo.save(record)
    loaded = repo.get("first")
    for key in ("error", "elapsed_ms", "duration_ms", "current_model"):
        assert loaded[key] == record[key]


def test_http_check_survives_new_application_instance(saved):
    from fastapi.testclient import TestClient

    from product_search.search.stand_application import StandApplication
    from product_search.web.stand_api import create_stand_app
    from tests.test_stand_api import image_bytes
    from tests.test_stand_application import Jobs

    repo, _, _ = saved
    profile = {
        "id": "profile",
        "fingerprint": "b" * 64,
        "models": [
            {
                "model_key": key,
                "revision": "synthetic-v1",
                "dimension": dim,
                "manifest_digest": "a" * 64,
            }
            for key, dim in [("openclip", 512), ("dinov2", 768), ("siglip2", 768)]
        ],
        "decode_profile": {},
        "localization_profile": {},
        "crop_profile": {},
        "matching_revision": "synthetic-v1",
        "formula_revisions": {"all_query_regions": "v1", "assigned_pairs": "v1"},
        "tie_break": {},
    }
    repo.bindings["processing"]["profiles"] = {
        k: v for k, v in profile.items() if k not in ("id", "fingerprint")
    }
    context = {
        "catalog_ready": True,
        "models_ready": True,
        "storage_ready": True,
        "corpus_version": "corpus",
        "processing_id": "profile",
        "catalog_photo_ids": ("1", "2"),
        "processing": profile,
    }

    def application():
        return StandApplication(
            repo,
            Jobs(),
            lambda: "first",
            lambda: "2026-10-21T10:00:00Z",
            context,
            artifacts=repo.artifacts,
        )

    first = TestClient(create_stand_app(application(), lambda: True), raise_server_exceptions=False)
    response = first.post(
        "/api/photo_check",
        headers={"Idempotency-Key": "upload"},
        files={"photo": ("photo.png", image_bytes(), "image/png")},
    )
    assert response.status_code == 202
    second = TestClient(
        create_stand_app(application(), lambda: True), raise_server_exceptions=False
    )
    restored = second.get(response.headers["location"])
    assert restored.status_code == 200
    data = restored.json()
    assert data["processing"] == profile and data["query_representation_id"] == "first"
    assert second.get(data["query"]["original_url"]).content == image_bytes()


def test_saved_results_are_read_via_http_and_lost_order_stays_explicit(saved):
    from types import SimpleNamespace

    from fastapi.testclient import TestClient

    from product_search.search.stand_application import StandApplication
    from product_search.web.stand_api import create_stand_app
    from tests.test_stand_application import Jobs
    from tests.test_stand_views import Catalog

    repo, record, command = saved
    record["expected_source_row_input"] = "102"
    repo.accept(command, record)
    record.update(
        state="COMPLETED",
        stage="FINISHED",
        outcome="OK",
        finished_at="2026-10-21T10:00:01Z",
        cleanup_status="CONFIRMED",
        result=rank(photo(1), (product(1), product(2))),
        completeness="COMPLETE",
    )
    repo.save(record)
    snapshot = Catalog(2).snapshot("frozen")
    snapshot["version"] = "corpus"

    def read_snapshot(version):
        assert version == "corpus"
        return deepcopy(snapshot)

    app = StandApplication(
        repo,
        Jobs(),
        lambda: "unused",
        lambda: "2026-10-22T10:00:00Z",
        {},
        catalog=SimpleNamespace(snapshot=read_snapshot),
    )
    client = TestClient(create_stand_app(app, lambda: True), raise_server_exceptions=False)
    url = "/api/photo_check/first/results?combination=openclip"
    response = client.get(url)
    assert response.status_code == 200
    data = response.json()
    assert data["completeness"] == "COMPLETE" and data["candidate_count"] == 2
    assert len(data["rankings"]) == 2 and all(r["expected_rank"] == 2 for r in data["rankings"])
    units = metadata.tables["stand_units"]
    with repo.engine.connect() as conn:
        ref = conn.execute(
            select(units.c.asset_id).where(
                units.c.check_id == "first",
                units.c.combination == "openclip",
                units.c.kind == "RANKING",
                units.c.unit_key == "assigned_pairs",
            )
        ).scalar_one()
    (repo.artifacts.root / ref).unlink()
    data = client.get(url).json()
    assert data["ranking_status"] == data["completeness"] == "PARTIAL"
    assert data["candidate_count"] == 2 and len(data["rankings"]) == 1
    assert data["rankings"][0]["expected_rank"] == 2
    assert len(data["available_matches"]) == 2 and data["missing_parts"]


def test_query_artifacts_uses_and_vectors_survive_repository_readback(saved):
    from product_search.infrastructure.stand_repository import uses
    from product_search.search.nail_contracts import (
        BinaryMask,
        ProcessedPhoto,
        RegionCrop,
        RgbImage,
    )

    repo, record, command = saved
    frame = RgbImage(1, 1, b"\xff" * 3)
    processed = ProcessedPhoto(
        1,
        record["photo_sha"],
        "OK",
        (RegionCrop(1, (0.0, 0.0, 1.0, 1.0), (0, 0, 1, 1), BinaryMask(1, 1, b"\xff"), frame),),
    )
    vectors = photo(1)
    from dataclasses import replace

    vectors = replace(vectors, input_sha256=record["photo_sha"])
    repo.accept(command, record)
    record["query"] = repo.artifacts.publish_query(processed, vectors, "profile")
    repo.save(record)
    loaded = repo.get("first")
    assert loaded["query"] == record["query"]
    assert repo.artifacts.read_query_vectors(loaded["query"], "profile") == vectors
    refs = {
        record["photo_ref"],
        record["query"]["vectors_ref"],
        record["query"]["regions"][0]["mask_ref"],
        record["query"]["regions"][0]["crop_ref"],
    }
    with repo.engine.connect() as conn:
        owned = set(
            conn.execute(select(uses.c.asset_id).where(uses.c.query_id == "first")).scalars()
        )
    assert owned == refs
    repo.save(record)  # exact retry must keep the same immutable representation
    changed = deepcopy(record)
    changed["query"]["regions"][0]["crop_box_xyxy"] = [0, 0, 2, 2]
    from product_search.search.stand_contracts import StandError

    with pytest.raises(StandError, match="STORAGE_ERROR"):
        repo.save(changed)
    assert repo.get("first")["query"] == record["query"]
    missing = record["query"]["regions"][0]["mask_ref"]
    (repo.artifacts.root / missing).unlink()
    degraded = repo.get("first")
    assert degraded["query"]["completeness"] == "PARTIAL"
    assert degraded["query"]["regions"][0]["mask_ref"] is None
    assert degraded["history_status"] == "PARTIAL"
    assert any(p["kind"] == "QUERY_MASK" for p in degraded["missing_parts"])


def materialize_query(repo, record):
    from dataclasses import replace

    from product_search.search.nail_contracts import (
        BinaryMask,
        ProcessedPhoto,
        RegionCrop,
        RgbImage,
    )

    frame = RgbImage(1, 1, b"\xff" * 3)
    processed = ProcessedPhoto(
        1,
        record["photo_sha"],
        "OK",
        (RegionCrop(1, (0.0, 0.0, 1.0, 1.0), (0, 0, 1, 1), BinaryMask(1, 1, b"\xff"), frame),),
    )
    return repo.artifacts.publish_query(
        processed, replace(photo(1), input_sha256=record["photo_sha"]), "profile"
    )


def test_query_and_asset_uses_rollback_together_with_result_failure(saved):
    from sqlalchemy import event

    repo, record, command = saved
    repo.accept(command, record)
    record.update(
        query=materialize_query(repo, record),
        result=rank(photo(1), (product(1), product(2))),
        completeness="COMPLETE",
    )

    def fail_unit(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO") and "stand_units" in statement:
            raise RuntimeError("injected failure after query registration")

    event.listen(repo.engine, "before_cursor_execute", fail_unit)
    try:
        with pytest.raises(RuntimeError):
            repo.save(record)
    finally:
        event.remove(repo.engine, "before_cursor_execute", fail_unit)
    assert repo.get("first")["query"] is None
    with repo.engine.connect() as conn:
        assert (
            conn.execute(
                select(func.count()).select_from(metadata.tables["stand_assets"])
            ).scalar_one()
            == 1
        )
        assert (
            conn.execute(
                select(func.count()).select_from(metadata.tables["stand_asset_uses"])
            ).scalar_one()
            == 1
        )
        assert (
            conn.execute(
                select(func.count()).select_from(metadata.tables["stand_units"])
            ).scalar_one()
            == 0
        )


def test_identical_original_and_crop_share_file_without_changing_asset_role(saved):
    from io import BytesIO

    from PIL import Image

    repo, record, command = saved
    stream = BytesIO()
    Image.new("RGB", (1, 1), "white").save(stream, format="PNG")
    ref = repo.artifacts.publish(stream.getvalue(), "image/png")
    record.update(photo_ref=ref, photo_sha=ref, photo_mime="image/png")
    repo.accept(command, record)
    record["query"] = materialize_query(repo, record)
    assert record["query"]["regions"][0]["crop_ref"] == ref
    repo.save(record)
    assert repo.get("first")["query"] == record["query"]
    with repo.engine.connect() as conn:
        assert (
            conn.execute(
                select(func.count()).select_from(metadata.tables["stand_assets"])
            ).scalar_one()
            == 3
        )
        assert (
            conn.execute(
                select(func.count()).select_from(metadata.tables["stand_asset_uses"])
            ).scalar_one()
            == 3
        )


def test_upload_calculation_query_and_rankings_restore_through_http(saved):
    from io import BytesIO

    from fastapi.testclient import TestClient
    from PIL import Image

    from product_search.search.nail_contracts import (
        MODEL_DIMENSIONS,
        BinaryMask,
        DecodeProfile,
        EmbeddingProfile,
        LocalizationProfile,
        LocalizedRegion,
        NailLocalization,
        PhotoInput,
    )
    from product_search.search.nail_image_processor import NailImageProcessor
    from product_search.search.stand_application import StandApplication
    from product_search.search.stand_calculation import StandLocalization, calculate_initial
    from product_search.search.stand_ranking import NAMES
    from product_search.web.stand_api import create_stand_app
    from tests.test_nail_image_processor import Images, Localization
    from tests.test_stand_application import Jobs
    from tests.test_stand_calculation import Encoder
    from tests.test_stand_views import Catalog as CatalogView

    repo, _, _ = saved
    profile = {
        "id": "profile",
        "fingerprint": "b" * 64,
        "models": [
            {
                "model_key": alias,
                "revision": "synthetic-v1",
                "dimension": dimension,
                "manifest_digest": "a" * 64,
            }
            for alias, (_, dimension) in zip(NAMES, MODEL_DIMENSIONS)
        ],
        "decode_profile": {},
        "localization_profile": {},
        "crop_profile": {},
        "matching_revision": "synthetic-v1",
        "formula_revisions": {"all_query_regions": "v1", "assigned_pairs": "v1"},
        "tie_break": {},
    }
    repo.bindings["processing"]["profiles"] = {
        k: v for k, v in profile.items() if k not in ("id", "fingerprint")
    }
    context = {
        "corpus_version": "corpus",
        "processing_id": "profile",
        "catalog_photo_ids": ("1", "2"),
        "processing": profile,
        "catalog_ready": True,
        "models_ready": True,
        "storage_ready": True,
    }

    class Catalog:
        def snapshot(self, version):
            assert version == "corpus"
            return {**CatalogView(2).snapshot("frozen"), "version": "corpus"}

        def iter_products(self, version):
            assert version == "corpus"
            yield product(1)
            yield product(2)

    catalog = Catalog()

    def application():
        return StandApplication(
            repo,
            Jobs(),
            lambda: "first",
            lambda: "2026-10-22T10:00:00Z",
            context,
            artifacts=repo.artifacts,
            catalog=catalog,
        )

    app = application()
    client = TestClient(create_stand_app(app, lambda: True), raise_server_exceptions=False)
    stream = BytesIO()
    Image.frombytes("RGB", (3, 2), bytes(range(18))).save(stream, format="PNG")
    accepted = client.post(
        "/api/photo_check",
        headers={"Idempotency-Key": "materialized"},
        files={"photo": ("photo.png", stream.getvalue(), "image/png")},
    )
    assert accepted.status_code == 202
    record = app.get("first")
    region = LocalizedRegion(1, "nail", 0.9, (0.0, 0.0, 3.0, 2.0), BinaryMask(3, 2, b"\xff" * 6))
    processor = NailImageProcessor(
        Images(),
        StandLocalization(Localization(NailLocalization("OK", (region,)))),
        DecodeProfile(20971520, 2359296),
        LocalizationProfile("a" * 64),
        10,
    )
    encoder = Encoder()
    calculated = calculate_initial(
        PhotoInput(1, "a" * 32, record["photo_sha"]),
        processor,
        encoder,
        EmbeddingProfile(tuple((key, "synthetic-v1") for key, _ in MODEL_DIMENSIONS)),
        catalog,
        "corpus",
        lambda stage: None,
        max_solver_states=16384,
    )
    assert app.finish_calculation("first", calculated)["history_status"] == "SAVED"
    restored = TestClient(
        create_stand_app(application(), lambda: True), raise_server_exceptions=False
    )
    response = restored.get("/api/photo_check/first")
    assert response.status_code == 200
    query = response.json()["query"]
    assert query["completeness"] == "COMPLETE" and query["regions"][0]["enabled"]
    assert restored.get(query["regions"][0]["mask_url"]).status_code == 200
    assert restored.get(query["regions"][0]["crop_url"]).status_code == 200
    ratings = restored.get("/api/photo_check/first/results?combination=openclip").json()
    assert ratings["completeness"] == "COMPLETE" and len(ratings["rankings"]) == 2
    assert len(encoder.calls) == 3
    doc = repo.get("first")["query"]
    assert repo.artifacts.read_query_vectors(doc, "profile") == calculated.embeddings
    (repo.artifacts.root / doc["vectors_ref"]).unlink()
    lost = restored.get("/api/photo_check/first").json()
    assert lost["history_status"] == "PARTIAL" and lost["query"]["completeness"] == "PARTIAL"
    assert restored.get(lost["query"]["regions"][0]["crop_url"]).status_code == 200


def test_worker_stage_and_failure_survive_new_application(saved):
    from product_search.search.stand_application import StandApplication
    from tests.test_stand_application import Jobs

    repo, record, command = saved
    repo.accept(command, record)
    jobs = Jobs()
    jobs.active = "first"
    app = StandApplication(repo, jobs, lambda: "unused", lambda: "2026-10-22T10:00:00Z", {})
    app.worker_stage("first", "LOCALIZATION")
    assert repo.get("first")["stage"] == "LOCALIZATION"
    jobs.active = None
    app.worker_failed("first", "REGION_COUNT_LIMIT")
    restored = StandApplication(
        repo, jobs, lambda: "unused", lambda: "2026-10-22T10:00:00Z", {}
    ).get("first")
    assert restored["state"] == "FAILED" and restored["stage"] == "LOCALIZATION"
    assert restored["outcome"] == "REGION_COUNT_LIMIT"
    assert restored["history_status"] == "SAVED" and restored["cleanup_status"] == "CONFIRMED"
    assert restored["result"] == ()


def test_startup_interrupt_is_atomic_idempotent_and_preserves_receipt(saved):
    repo, record, command = saved
    repo.accept(command, record)
    record.update(state="RUNNING", stage="EMBEDDING", started_at=record["created_at"])
    repo.save(record)
    assert repo.interrupt_unfinished("2026-10-22T10:00:00Z") == 1
    restored = repo.get("first")
    assert restored["state"] == "INTERRUPTED" and restored["stage"] == "EMBEDDING"
    assert restored["outcome"] == "RESTART_INTERRUPTED"
    assert restored["cleanup_status"] == "CONFIRMED"
    assert restored["finished_at"] == "2026-10-22T10:00:00Z"
    assert repo.lookup("key") == command
    assert repo.interrupt_unfinished("2026-10-23T10:00:00Z") == 0
    assert repo.get("first")["finished_at"] == restored["finished_at"]


def test_startup_preserves_terminal_result_and_artifacts(saved):
    repo, record, command = saved
    repo.accept(command, record)
    record.update(
        state="COMPLETED",
        stage="FINISHED",
        outcome="OK",
        result=rank(photo(1), (product(1), product(2))),
        completeness="COMPLETE",
    )
    repo.save(record)
    before = repo.get("first")
    assert repo.interrupt_unfinished("2026-10-22T10:00:00Z") == 0
    after = repo.get("first")
    assert after == before
