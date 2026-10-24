from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from product_search.web.stand_api import create_stand_app
from tests.test_stand_api import image_bytes
from tests.test_stand_application import app
from tests.test_stand_views import ready

__all__ = ["app", "ready"]  # Re-export shared pytest fixtures.


@pytest.fixture
def client(ready):
    ready.context.update(catalog_ready=True, models_ready=True, storage_ready=True)

    def read_image(version, ref):
        assert version == "frozen" and ref.startswith("original-")
        return image_bytes()

    ready.catalog.read_image = read_image
    return TestClient(create_stand_app(ready, lambda: True), raise_server_exceptions=False)


@pytest.mark.parametrize("source,rank", [(101, 1), (110, 10), (118, 18)])
def test_results_control_position_and_scoped_image_urls(client, ready, source, rank):
    ready._current["first"]["expected_source_row_input"] = str(source)
    response = client.get("/api/photo_check/first/results?combination=openclip")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    assert data["candidate_count"] == 18 and len(data["rankings"]) == 2
    assert all(r["expected_rank"] == rank and len(r["items"]) == 10 for r in data["rankings"])
    item = data["rankings"][0]["items"][0]
    assert set(item) == {"rank", "candidate_id", "source_row", "score", "photo_url"}
    image = client.get(item["photo_url"])
    assert image.status_code == 200 and image.content == image_bytes()
    assert client.get(item["photo_url"].replace("first", "foreign")).status_code == 404


def test_candidate_read_is_bound_to_combination_and_exposes_no_refs(client):
    response = client.get(
        "/api/photo_check/first/candidates/candidate-1?combination=openclip_dinov2"
    )
    assert response.status_code == 200
    data = response.json()
    assert data["candidate_id"] == "candidate-1" and data["catalog_photo_id"] == "1"
    assert data["pairs"][0]["per_model_similarity"] == {"openclip": 1.0, "dinov2": 1.0}
    assert data["regions"] == [{"ordinal": 1, "enabled": True, "mask_url": None, "crop_url": None}]
    assert "original_ref" not in data and "crop_ref" not in response.text
    assert (
        client.get("/api/photo_check/first/candidates/unknown?combination=openclip").status_code
        == 404
    )
    assert (
        client.get("/api/photo_check/first/results?combination=unknown").json()["error"]["code"]
        == "INVALID_REQUEST"
    )
    assert client.get("/api/photo_check/first/results").status_code == 422


def test_read_endpoints_preserve_partial_and_unsaved_complete(client, ready):
    record = ready._current["first"]
    record["history_status"] = "FAILED"
    data = client.get("/api/photo_check/first/results?combination=openclip").json()
    assert data["completeness"] == "COMPLETE" and data["history_status"] == "FAILED"
    part = record["result"][0]
    record.update(
        completeness="PARTIAL",
        result=(replace(part, rankings=part.rankings[:1], matches=part.matches[:1]),),
    )
    data = client.get("/api/photo_check/first/results?combination=openclip").json()
    assert data["ranking_status"] == "PARTIAL" and len(data["rankings"]) == 1
    assert data["available_matches"] == [{"candidate_id": "candidate-1", "catalog_photo_id": "1"}]
    assert data["missing_parts"]
    response = client.get("/api/photo_check/first/results?combination=dinov2")
    assert response.status_code == 409 and response.json()["error"]["code"] == "RESULT_UNAVAILABLE"
    record["state"] = "RUNNING"
    assert (
        client.get("/api/photo_check/first/results?combination=openclip").json()["error"]["code"]
        == "RESULT_NOT_READY"
    )


def test_status_is_public_and_active_terminal_record_does_not_lock_ui(client, ready):
    data = client.get("/api/status").json()
    assert data["ready"] is True and data["ui_locked"] is False and data["can_start"] is False
    assert data["block_reason"] == "BUSY"
    ready.jobs.active = None
    assert client.get("/api/status").json()["can_start"] is True
    ready.jobs.cleanup_status = "UNCONFIRMED"
    data = client.get("/api/status").json()
    assert not data["can_start"] and not data["ui_locked"]
    assert data["block_reason"] == "CLEANUP_UNCONFIRMED"


def test_missing_candidate_image_is_null_without_losing_saved_match(client, ready):
    from product_search.search.stand_contracts import StandError

    def missing(*args):
        raise StandError("ASSET_UNAVAILABLE")

    ready.catalog.read_image = missing
    response = client.get("/api/photo_check/first/candidates/candidate-1?combination=openclip")
    assert response.status_code == 200
    data = response.json()
    assert (
        data["original_url"] is None
        and data["pairs"]
        and data["scores"]["all_query_regions"] == 1.0
    )


def test_corpus_original_does_not_inherit_query_upload_pixels_limit(client, ready):
    payload = image_bytes(size=(1600, 1600))
    ready.catalog.read_image = lambda version, ref: payload
    data = client.get("/api/photo_check/first/candidates/candidate-1?combination=openclip").json()
    response = client.get(data["original_url"])
    assert response.status_code == 200 and response.content == payload
    assert response.headers["content-type"] == "image/png"
