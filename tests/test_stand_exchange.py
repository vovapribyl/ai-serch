from dataclasses import replace

import pytest

from product_search.infrastructure.stand_exchange import StandCalculationExchange
from product_search.search.stand_contracts import StandError
from tests.test_stand_jobs import package, verified
from tests.test_stand_query_completion import calculation_setup, http_setup, prepared

__all__ = ["calculation_setup", "http_setup", "package"]


@pytest.fixture
def exchange(http_setup, calculation_setup, package):
    _, app, files, calculated = prepared(http_setup, calculation_setup)
    runtime = verified(replace(package, max_wire_bytes=1048576, max_vector_bytes=1048576))
    codec = StandCalculationExchange(
        files,
        runtime,
        check_id="first",
        processing_id="profile",
        photo_sha=app.get("first")["photo_sha"],
        catalog_photo_ids=("1", "2"),
        embedding_revisions=calculated.embedding_revisions,
    )
    return codec, calculated, app


def test_full_calculation_roundtrip_through_references_and_then_application(exchange):
    codec, calculated, app = exchange
    ref = codec.publish(calculated)
    restored = codec.read(ref)
    assert restored == calculated
    record = app.finish_calculation("first", restored)
    assert record["state"] == "COMPLETED" and record["history_status"] == "SAVED"


@pytest.mark.parametrize("change", ["identity", "revision", "ranking", "missing_file", "wire_cap"])
def test_transport_rejects_foreign_incomplete_or_unbounded_result(exchange, change):
    codec, calculated, app = exchange
    ref = codec.publish(calculated)
    if change == "identity":
        codec.photo_sha = "f" * 64
    if change == "revision":
        codec.embedding_revisions = tuple((k, "other") for k, _ in calculated.embedding_revisions)
    if change == "ranking":
        import json

        from product_search.infrastructure.replenishment_cli import _json

        value = _json(codec.artifacts.read(ref))
        value["results"] = value["results"][:1]
        ref = codec.artifacts.publish(json.dumps(value).encode(), "application/json")
    if change == "missing_file":
        from product_search.infrastructure.replenishment_cli import _json

        value = _json(codec.artifacts.read(ref))
        (codec.artifacts.root / value["query"]["regions"][0]["mask_ref"]).unlink()
    if change == "wire_cap":
        codec.runtime = verified(replace(codec.runtime.package, max_wire_bytes=16))
    with pytest.raises(StandError):
        codec.read(ref)
    assert app.get("first")["state"] == "QUEUED"


def test_variant_exchange_never_reads_or_republishes_images(exchange, monkeypatch):
    from product_search.search.stand_calculation import RecalculatedPhoto
    from product_search.search.stand_contracts import Selection
    from product_search.search.stand_ranking import rank
    from tests.helpers.stand_fixtures import product

    codec, calculated, _app = exchange
    codec.selection = Selection((1,), (("1", ()),))
    value = RecalculatedPhoto(
        rank(calculated.embeddings, (product(1), product(2)), codec.selection)
    )
    monkeypatch.setattr(
        codec.artifacts, "publish_query", lambda *a: pytest.fail("recalc republished query")
    )
    import product_search.infrastructure.stand_exchange as module

    monkeypatch.setattr(module.Image, "open", lambda *a: pytest.fail("recalc decoded image"))
    ref = codec.publish(value)
    assert codec.read(ref) == value
    codec.selection = Selection((1,))
    with pytest.raises(StandError):
        codec.read(ref)
