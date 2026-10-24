"""Exercise real HTTP responses against the approved, independent OpenAPI schema."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from product_search.web.stand_api import create_stand_app
from tests.test_stand_api import setup as http_setup
from tests.test_stand_api import upload
from tests.test_stand_application import app
from tests.test_stand_calculation import setup as calculation_setup
from tests.test_stand_history_repository import database
from tests.test_stand_read_api import client
from tests.test_stand_recalculation import base, persist_base, run_variant
from tests.test_stand_views import ready

__all__ = ["app", "base", "calculation_setup", "client", "database", "http_setup", "ready"]
DOCUMENT = json.loads(
    (
        Path(__file__).resolve().parents[1] / "specs/002-local-test-stand/contracts/openapi.json"
    ).read_text()
)


def contract(response, path, method="get"):
    operation = DOCUMENT["paths"][path][method]
    assert str(response.status_code) in operation["responses"]
    rule = operation["responses"][str(response.status_code)]
    if "content" not in rule:
        assert not response.content and "content-type" not in response.headers
    elif "application/json" in rule["content"]:
        schema = {**DOCUMENT, **rule["content"]["application/json"]["schema"]}
        Draft202012Validator(schema).validate(response.json())
    else:
        assert response.headers["content-type"] in rule["content"]
        assert response.content
    if "Cache-Control" in rule.get("headers", {}):
        assert response.headers["cache-control"] == "no-store"
    if "Location" in rule.get("headers", {}):
        assert response.headers["location"] == response.json()["status_url"]
    return response


def test_initial_status_check_error_asset_and_health_match_frozen_contract(http_setup):
    client, app, _ = http_setup
    contract(client.get("/api/status"), "/api/status")
    response = contract(upload(client), "/api/photo_check", "post")
    identifier = response.json()["id"]
    response = contract(client.get(f"/api/photo_check/{identifier}"), "/api/photo_check/{id}")
    contract(
        client.get(response.json()["query"]["original_url"]),
        "/api/photo_check/{id}/assets/{asset_id}",
    )
    contract(client.get("/api/photo_check/missing"), "/api/photo_check/{id}")
    contract(upload(client, data=b"bad"), "/api/photo_check", "post")
    contract(client.get("/health"), "/health")
    bad = TestClient(create_stand_app(app, lambda: False), raise_server_exceptions=False)
    contract(bad.get("/health"), "/health")


def test_complete_partial_and_candidate_responses_match_frozen_contract(client, ready):
    contract(
        client.get("/api/photo_check/first/results?combination=openclip"),
        "/api/photo_check/{id}/results",
    )
    contract(
        client.get("/api/photo_check/first/candidates/candidate-1?combination=openclip"),
        "/api/photo_check/{id}/candidates/{candidate_id}",
    )
    contract(
        client.get("/api/photo_check/first/results?combination=unknown"),
        "/api/photo_check/{id}/results",
    )
    record = ready._current["first"]
    part = record["result"][0]
    record.update(
        completeness="PARTIAL",
        history_status="PARTIAL",
        result=(replace(part, rankings=part.rankings[:1]),),
        missing_parts=[{"combination": "openclip", "kind": "RANKING", "key": "assigned_pairs"}],
    )
    contract(
        client.get("/api/photo_check/first/results?combination=openclip"),
        "/api/photo_check/{id}/results",
    )


def test_selection_recalculation_and_completed_replay_match_frozen_contract(base):
    client, app, _, _ = base
    contract(
        client.get("/api/photo_check/first/mask-selection"), "/api/photo_check/{id}/mask-selection"
    )
    payload = {"query": {"enabled_region_ordinals": [2]}, "candidate_overrides": []}
    for completed in (False, True):
        response = contract(
            client.post(
                "/api/photo_check/first/recalculate",
                headers={"Idempotency-Key": "variant"},
                json=payload,
            ),
            "/api/photo_check/{id}/recalculate",
            "post",
        )
        assert response.status_code == (200 if completed else 202)
        if not completed:
            run_variant(app, "second")
            app.jobs.active = None


def test_sql_history_and_delete_match_frozen_contract(database, base):
    app, _, _ = persist_base(database, base)
    client = TestClient(create_stand_app(app, lambda: True), raise_server_exceptions=False)
    contract(client.get("/api/photo_check"), "/api/photo_check")
    contract(client.get("/api/photo_check?root_photo_check_id=first"), "/api/photo_check")
    contract(client.delete("/api/photo_check/first"), "/api/photo_check/{id}", "delete")
    contract(client.get("/api/photo_check/first"), "/api/photo_check/{id}")


@pytest.mark.parametrize("target", ["results", "candidates/candidate-1"])
def test_combination_is_required_and_repeated_parameters_are_not_silently_chosen(client, target):
    for suffix in ("", "?combination=openclip&combination=dinov2"):
        response = client.get(f"/api/photo_check/first/{target}{suffix}")
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "INVALID_REQUEST"


def test_history_does_not_silently_choose_one_of_repeated_scope_parameters(http_setup):
    client, app, _ = http_setup
    app.history.page = lambda **kwargs: pytest.fail("invalid scope reached history port")
    for query in (
        "limit=1&limit=2",
        "cursor=a&cursor=b",
        "root_photo_check_id=a&root_photo_check_id=b",
    ):
        response = client.get("/api/photo_check?" + query)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "INVALID_REQUEST"


@pytest.mark.parametrize(
    "content_type,encoding", [("text/plain", "utf-8"), ("application/json", "utf-16")]
)
def test_recalculation_requires_declared_json_utf8_before_acceptance(base, content_type, encoding):
    client, app, _, _ = base
    before = len(app.jobs.calls)
    payload = {"query": {"enabled_region_ordinals": [2]}, "candidate_overrides": []}
    response = client.post(
        "/api/photo_check/first/recalculate",
        headers={"Idempotency-Key": "wrong-encoding", "Content-Type": content_type},
        content=json.dumps(payload).encode(encoding),
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_REQUEST"
    assert len(app.jobs.calls) == before


@pytest.mark.parametrize("image_format", ["JPEG", "PNG"])
def test_both_supported_upload_formats_match_frozen_contract(http_setup, image_format):
    from tests.test_stand_api import image_bytes

    client, _, _ = http_setup
    contract(upload(client, data=image_bytes(image_format)), "/api/photo_check", "post")
    check = client.get("/api/photo_check/first").json()
    image = contract(
        client.get(check["query"]["original_url"]), "/api/photo_check/{id}/assets/{asset_id}"
    )
    assert image.headers["content-type"] == (
        "image/jpeg" if image_format == "JPEG" else "image/png"
    )
