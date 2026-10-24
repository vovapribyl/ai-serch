from dataclasses import replace

import pytest

from product_search.search.nail_contracts import NailLocalization, PhotoInput
from product_search.search.stand_contracts import StandError
from tests.test_stand_api import image_bytes, upload
from tests.test_stand_api import setup as http_setup
from tests.test_stand_calculation import run
from tests.test_stand_calculation import setup as calculation_setup

__all__ = ["calculation_setup", "http_setup"]


def prepared(http_setup, calculation_setup):
    client, app, files = http_setup
    app.context["catalog_photo_ids"] = ("1", "2")
    assert upload(client, data=image_bytes(size=(3, 2))).status_code == 202
    record = app.get("first")
    calculation_setup.photo = PhotoInput(1, "a" * 32, record["photo_sha"])
    return client, app, files, run(calculation_setup)


def test_finished_query_has_readable_masks_vectors_selection_and_public_urls(
    http_setup, calculation_setup
):
    client, app, files, calculated = prepared(http_setup, calculation_setup)
    finished = app.finish_calculation("first", calculated)
    assert finished["state"] == "COMPLETED" and finished["history_status"] == "SAVED"
    assert finished["selection"].query_enabled_region_ordinals == (1,)
    assert files.read_query_vectors(finished["query"], "profile") == calculated.embeddings
    response = client.get("/api/photo_check/first")
    assert response.status_code == 200
    query = response.json()["query"]
    assert query["completeness"] == "COMPLETE" and query["regions"][0]["enabled"] is True
    for key in ("mask_url", "crop_url"):
        asset = client.get(query["regions"][0][key])
        assert asset.status_code == 200 and asset.headers["content-type"] == "image/png"
    assert (
        client.get("/api/photo_check/first/assets/" + finished["query"]["vectors_ref"]).status_code
        == 404
    )
    with pytest.raises(StandError):
        app.finish_calculation("first", calculated)


@pytest.mark.parametrize("change", ["input", "profile", "ranking"])
def test_foreign_or_incomplete_worker_output_never_publishes_query(
    http_setup, calculation_setup, change
):
    _, app, files, calculated = prepared(http_setup, calculation_setup)
    if change == "input":
        calculated = replace(
            calculated, processed=replace(calculated.processed, input_sha256="f" * 64)
        )
    if change == "profile":
        calculated = replace(
            calculated,
            embedding_revisions=tuple((k, "other") for k, _ in calculated.embedding_revisions),
        )
    if change == "ranking":
        calculated = replace(calculated, results=calculated.results[:1])
    before = set(files.root.iterdir())
    with pytest.raises(StandError):
        app.finish_calculation("first", calculated)
    assert app.get("first")["state"] == "QUEUED" and set(files.root.iterdir()) == before


def test_query_write_failure_keeps_checked_rankings_in_memory_without_claiming_saved(
    http_setup, calculation_setup, monkeypatch
):
    _, app, files, calculated = prepared(http_setup, calculation_setup)

    def fail(*a, **kw):
        raise OSError("private disk path")

    monkeypatch.setattr(files, "publish_query", fail)
    record = app.finish_calculation("first", calculated)
    assert record["state"] == "COMPLETED" and record["completeness"] == "COMPLETE"
    assert record["history_status"] == "FAILED" and record["result"] == calculated.results
    assert app.history.records["first"]["state"] == "QUEUED"


def test_no_nails_materializes_empty_selection_and_empty_representation(
    http_setup, calculation_setup
):
    calculation_setup.localizer.result = NailLocalization("NO_NAILS", ())
    client, app, _, calculated = prepared(http_setup, calculation_setup)
    record = app.finish_calculation("first", calculated)
    assert record["query"]["status"] == "NO_NAILS" and record["query"]["vectors_ref"] is None
    assert record["selection"] == {"query_enabled_region_ordinals": [], "candidate_overrides": []}
    assert client.get("/api/photo_check/first").json()["query"]["completeness"] == "COMPLETE"


def test_lost_query_file_has_consistent_history_status_across_read_endpoints(
    http_setup, calculation_setup
):
    from tests.test_stand_views import Catalog

    client, app, files, calculated = prepared(http_setup, calculation_setup)
    app.catalog = Catalog(2)
    record = app.finish_calculation("first", calculated)
    (files.root / record["query"]["vectors_ref"]).unlink()
    check = client.get("/api/photo_check/first").json()
    result = client.get("/api/photo_check/first/results?combination=openclip").json()
    assert check["query"]["completeness"] == "PARTIAL"
    assert check["history_status"] == result["history_status"] == "PARTIAL"
    assert result["completeness"] == "COMPLETE"  # checked orders remain available in memory
