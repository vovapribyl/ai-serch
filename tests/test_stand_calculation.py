from types import SimpleNamespace

import pytest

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
from product_search.search.stand_calculation import StandLocalization, calculate_initial
from product_search.search.stand_contracts import StandError
from tests.helpers.stand_fixtures import product
from tests.test_nail_image_processor import Images, Localization


class Encoder:
    def __init__(self):
        self.calls = []
        self.bad = False

    def encode(self, key, crops, profile):
        self.calls.append((key, crops, profile))
        if self.bad:
            return ((float("nan"),),)
        dimension = dict(MODEL_DIMENSIONS)[key]
        return tuple((1.0,) + (0.0,) * (dimension - 1) for crop in crops)


class Catalog:
    def __init__(self):
        self.closed = False
        self.called = False
        self.fail = False

    def iter_products(self, version):
        assert version == "frozen"
        self.called = True
        try:
            yield product(1)
            if self.fail:
                raise OSError("private input file")
            yield product(2)
        finally:
            self.closed = True


@pytest.fixture
def setup():
    region = LocalizedRegion(1, "nail", 0.9, (0.0, 0.0, 3.0, 2.0), BinaryMask(3, 2, b"\xff" * 6))
    localizer = Localization(NailLocalization("OK", (region,)))
    processor = NailImageProcessor(
        Images(),
        StandLocalization(localizer),
        DecodeProfile(20971520, 2359296),
        LocalizationProfile("a" * 64),
        10,
    )
    return SimpleNamespace(
        photo=PhotoInput(1, "a" * 32, "b" * 64),
        processor=processor,
        embedding=Encoder(),
        profile=EmbeddingProfile(tuple((k, "synthetic-v1") for k, _ in MODEL_DIMENSIONS)),
        catalog=Catalog(),
        localizer=localizer,
        stages=[],
    )


def run(s):
    return calculate_initial(
        s.photo,
        s.processor,
        s.embedding,
        s.profile,
        s.catalog,
        "frozen",
        s.stages.append,
        max_solver_states=16384,
    )


def test_initial_calculation_reuses_crops_three_embeddings_and_full_fourteen_orders(setup):
    result = run(setup)
    assert result.outcome == "OK" and len(result.results) == 7
    assert all(len(c.rankings) == 2 and len(c.rankings[0].items) == 2 for c in result.results)
    assert result.processed.regions[0].rgb_crop == setup.embedding.calls[0][1][0]
    assert [key for key, *_ in setup.embedding.calls] == [k for k, _ in MODEL_DIMENSIONS]
    assert result.embeddings.region_ordinals == (1,)
    assert setup.stages == ["LOCALIZATION", "EMBEDDING", "RANKING"]
    assert setup.catalog.closed


def test_no_nails_never_calls_models_or_catalog(setup):
    setup.localizer.result = NailLocalization("NO_NAILS", ())
    result = run(setup)
    assert result.outcome == "NO_NAILS" and result.embeddings is None and result.results == ()
    assert not setup.embedding.calls and not setup.catalog.called
    assert setup.stages == ["LOCALIZATION"]


def test_region_limit_stops_before_encoding_and_catalog(setup):
    region = setup.localizer.result.regions[0]
    setup.localizer.result = NailLocalization(
        "OK",
        tuple(
            LocalizedRegion(i, "nail", 0.9, region.detector_box_xyxy, region.mask)
            for i in range(1, 12)
        ),
    )
    with pytest.raises(StandError, match="REGION_COUNT_LIMIT"):
        run(setup)
    assert not setup.embedding.calls and not setup.catalog.called


def test_bad_first_vector_stops_before_other_models(setup):
    setup.embedding.bad = True
    with pytest.raises(StandError, match="INVALID_OUTPUT"):
        run(setup)
    assert len(setup.embedding.calls) == 1 and not setup.catalog.called


def test_catalog_failure_closes_generator_and_returns_no_invented_ranking(setup):
    setup.catalog.fail = True
    with pytest.raises(OSError):
        run(setup)
    assert setup.catalog.closed


def test_mismatched_processed_photo_is_rejected(setup):
    original = setup.processor.process

    def process(photo):
        from dataclasses import replace

        return replace(original(photo), input_sha256="c" * 64)

    setup.processor.process = process
    with pytest.raises(StandError, match="INVALID_OUTPUT"):
        run(setup)
    assert not setup.embedding.calls and not setup.catalog.called


def test_calculated_result_is_accepted_and_read_through_http_without_new_encoding(setup):
    from fastapi.testclient import TestClient

    from product_search.search.stand_application import StandApplication
    from product_search.web.stand_api import create_stand_app
    from tests.test_stand_application import History, Jobs
    from tests.test_stand_views import Catalog as CatalogView

    application = StandApplication(
        History(),
        Jobs(),
        lambda: "check",
        lambda: "2026-10-22T10:00:00Z",
        {
            "corpus_version": "frozen",
            "processing_id": "synthetic-profile",
            "catalog_photo_ids": ("1", "2"),
            "catalog_ready": True,
            "models_ready": True,
            "storage_ready": True,
        },
        catalog=CatalogView(2),
    )
    application.accept_initial("key", "asset", setup.photo.input_sha256, "102")
    calculated = run(setup)
    application.complete("check", calculated.results, calculated.outcome)
    calls = len(setup.embedding.calls)
    client = TestClient(create_stand_app(application, lambda: True), raise_server_exceptions=False)
    for combination in calculated.results:
        response = client.get(
            "/api/photo_check/check/results", params={"combination": combination.combination}
        )
        assert response.status_code == 200
        data = response.json()
        assert data["completeness"] == "COMPLETE" and data["candidate_count"] == 2
        assert data["ranking_status"] == "INSUFFICIENT_CANDIDATES"
        assert all(
            order["expected_rank"] == 2 and len(order["items"]) == 2 for order in data["rankings"]
        )
    assert len(setup.embedding.calls) == calls == 3
