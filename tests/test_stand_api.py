from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from product_search.infrastructure.stand_artifacts import StandArtifacts
from product_search.search.stand_application import StandApplication
from product_search.web.stand_api import create_stand_app
from tests.test_stand_application import History, Jobs


def image_bytes(fmt="PNG", size=(8, 8)):
    stream = BytesIO()
    Image.new("RGB", size, "red").save(stream, format=fmt)
    return stream.getvalue()


@pytest.fixture
def setup(tmp_path):
    artifacts = StandArtifacts(tmp_path / "assets")
    app = StandApplication(
        History(),
        Jobs(),
        iter(["first", "second"]).__next__,
        lambda: "2026-10-21T10:00:00Z",
        {
            "catalog_ready": True,
            "models_ready": True,
            "storage_ready": True,
            "corpus_version": "frozen",
            "processing_id": "profile",
            "catalog_photo_ids": ("1",),
            "processing": {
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
            },
        },
        artifacts=artifacts,
    )
    client = TestClient(create_stand_app(app, lambda: True), raise_server_exceptions=False)
    return client, app, artifacts


def upload(client, key="one", data=None, control=None):
    return client.post(
        "/api/photo_check",
        headers={"Idempotency-Key": key},
        files={"photo": ("photo.png", data if data is not None else image_bytes(), "image/png")},
        data={} if control is None else {"expected_source_row": control},
    )


def test_http_upload_is_idempotent_and_persists_actual_bytes(setup):
    client, app, artifacts = setup
    response = upload(client, control="018")
    assert response.status_code == 202
    assert response.headers["location"] == "/api/photo_check/first"
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {
        "id": "first",
        "kind": "INITIAL",
        "parent_photo_check_id": None,
        "root_photo_check_id": "first",
        "state": "QUEUED",
        "stage": "WAITING",
        "created_at": "2026-10-21T10:00:00Z",
        "status_url": "/api/photo_check/first",
    }
    record = app.get("first")
    assert artifacts.read(record["photo_ref"]) == image_bytes()
    assert record["expected_source_row_input"] == "018"
    assert upload(client, control="018").json()["id"] == "first"
    assert len(app.jobs.calls) == 1
    app.complete("first", (), outcome="NO_NAILS")
    assert upload(client, control="018").status_code == 200
    assert "photo_ref" not in response.text


@pytest.mark.parametrize(
    "data,status,code",
    [
        (b"invalid", 422, "INVALID_PHOTO"),
        (image_bytes("GIF"), 415, "UNSUPPORTED_PHOTO_FORMAT"),
        (image_bytes(size=(1537, 1536)), 422, "INVALID_PHOTO"),
        (b"x" * 20971521, 413, "PHOTO_TOO_LARGE"),
    ],
    ids=["corrupt", "unsupported", "pixels", "bytes"],
)
def test_invalid_upload_never_creates_job_or_artifact(setup, data, status, code):
    client, app, artifacts = setup
    response = upload(client, data=data)
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert not app.history.commands and not list(artifacts.root.iterdir())


def test_multipart_and_header_validation(setup):
    client, app, artifacts = setup
    missing = client.post("/api/photo_check", files={"photo": ("x", image_bytes())})
    assert missing.status_code == 422
    assert missing.json()["error"]["code"] == "INVALID_REQUEST"
    wrong = client.post("/api/photo_check", json={"photo": "x"}, headers={"Idempotency-Key": "k"})
    assert wrong.status_code == 400 and wrong.json()["error"]["code"] == "INVALID_MULTIPART"
    duplicate = client.post(
        "/api/photo_check",
        headers={"Idempotency-Key": "k"},
        files=[("photo", ("a", image_bytes())), ("photo", ("b", image_bytes()))],
    )
    assert duplicate.status_code == 400
    unknown = client.post(
        "/api/photo_check",
        headers={"Idempotency-Key": "k"},
        files={"photo": ("a", image_bytes())},
        data={"unexpected": "value"},
    )
    assert unknown.status_code == 400
    assert not app.jobs.calls and not list(artifacts.root.iterdir())


def test_conflict_and_busy_never_publish_unused_upload(setup):
    client, _, artifacts = setup
    assert upload(client).status_code == 202
    before = set(artifacts.root.iterdir())
    conflict = upload(client, data=image_bytes("JPEG"))
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    busy = upload(client, key="second", data=image_bytes("JPEG"))
    assert busy.status_code == 409 and busy.json()["error"]["code"] == "BUSY"
    assert set(artifacts.root.iterdir()) == before


def test_transport_redacts_unexpected_failures_and_legacy_health(setup):
    client, app, _ = setup
    assert client.get("/health").json() == {"status": "ok", "database": "ok"}

    def failure(*args, **kwargs):
        raise RuntimeError("secret DSN /private/path")

    app.accept_upload = failure
    response = upload(client)
    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "INTERNAL_ERROR", "message": "Внутренняя ошибка.", "details": {}}
    }
    assert response.headers["cache-control"] == "no-store"
    bad = TestClient(create_stand_app(app, failure), raise_server_exceptions=False)
    assert bad.get("/health").status_code == 503
    assert bad.get("/health").json() == {"detail": "База данных временно недоступна."}


def test_get_check_is_full_public_dto_and_original_asset_is_scoped(setup):
    client, app, artifacts = setup
    accepted = upload(client)
    response = client.get(accepted.headers["location"])
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == "first" and data["processing"]["id"] == "profile"
    assert data["query_representation_id"] == "first"
    assert data["query"]["regions"] == [] and data["query"]["completeness"] == "PARTIAL"
    assert data["elapsed_ms"] == 0 and data["duration_ms"] is None
    assert data["error"] is None and data["current_model"] is None
    assert data["available_combinations"] == []
    assert {"photo_ref", "photo_sha", "catalog_photo_ids", "processing_id", "result"}.isdisjoint(
        data
    )
    asset_url = data["query"]["original_url"]
    image = client.get(asset_url)
    assert image.status_code == 200 and image.content == image_bytes()
    assert image.headers["content-type"] == "image/png"
    assert image.headers["x-content-type-options"] == "nosniff"
    assert image.headers["content-disposition"] == "inline"
    assert (
        client.get("/api/photo_check/other/assets/" + app.get("first")["photo_ref"]).status_code
        == 404
    )
    foreign = artifacts.publish(image_bytes("JPEG"), "image/jpeg")
    assert client.get("/api/photo_check/first/assets/" + foreign).status_code == 404
    assert client.get("/api/photo_check/unknown").json()["error"]["code"] == "NOT_FOUND"


def test_missing_original_url_is_null_and_job_error_never_leaks_diagnostics(setup):
    client, app, artifacts = setup
    upload(client)
    ref = app.get("first")["photo_ref"]
    (artifacts.root / ref).unlink()
    record = app._current["first"]
    record.update(
        state="FAILED",
        outcome="TECHNICAL_ERROR",
        error={"code": "INVALID_OUTPUT", "message": "secret DSN", "details": {"path": "/private"}},
    )
    response = client.get("/api/photo_check/first")
    assert response.status_code == 200
    assert response.json()["query"]["original_url"] is None
    assert response.json()["query"]["completeness"] == "PARTIAL"
    assert "secret" not in response.text and "/private" not in response.text
    assert client.get("/api/photo_check/first/assets/" + ref).status_code == 404


def test_job_resource_reason_survives_public_dto_without_private_details(setup):
    client, app, _ = setup
    upload(client)
    app._current["first"].update(
        state="FAILED",
        outcome="RESOURCE_STOP",
        error={
            "code": "MEMORY_PRESSURE",
            "message": "internal detail",
            "details": {"path": "/private"},
        },
    )
    response = client.get("/api/photo_check/first")
    assert response.status_code == 200
    assert response.json()["error"]["code"] == "MEMORY_PRESSURE"
    assert "/private" not in response.text and "internal detail" not in response.text


def test_missing_photo_in_valid_multipart_is_invalid_request(setup):
    client, _, _ = setup
    response = client.post(
        "/api/photo_check",
        headers={"Idempotency-Key": "k"},
        files={"expected_source_row": (None, "1")},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_REQUEST"


def test_new_command_is_accepted_even_if_worker_fails_to_start(setup):
    client, app, _ = setup

    def fail_start(*args):
        raise RuntimeError("private driver failure")

    app.jobs.submit = fail_start
    initial = upload(client)
    assert initial.status_code == 202 and initial.json()["state"] == "FAILED"
    assert upload(client).status_code == 200


def test_check_projects_public_processing_without_losing_private_snapshot(setup):
    client, app, _ = setup
    app.context["processing"]["catalog_profile"] = {"private": "compatibility"}
    assert upload(client).status_code == 202
    response = client.get("/api/photo_check/first")
    assert response.status_code == 200
    assert "catalog_profile" not in response.json()["processing"]
    assert app.context["processing"]["catalog_profile"] == {"private": "compatibility"}


def test_stand_serves_only_local_ui_assets_with_safe_headers(setup):
    client, _, _ = setup
    response = client.get("/")
    assert response.status_code == 200
    assert "Поиск по фотографии" in response.text
    assert 'src="/stand/app.js"' in response.text
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'self'" in response.headers["content-security-policy"]
    for name in ("app.js", "api.js", "styles.css"):
        assert client.get("/stand/" + name).status_code == 200
    assert client.get("/stand/not-present.js").status_code == 404
    assert client.get("/stand/%2E%2E/stand_api.py").status_code == 404
