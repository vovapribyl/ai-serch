from dataclasses import replace
from io import BytesIO

import pytest
from PIL import Image

from product_search.infrastructure.stand_artifacts import StandArtifacts
from product_search.search.nail_contracts import NailLocalization
from product_search.search.stand_contracts import StandError
from tests.test_stand_calculation import run
from tests.test_stand_calculation import setup as calculation_setup

__all__ = ["calculation_setup"]


def test_materialized_query_roundtrip_preserves_geometry_pixels_and_all_vectors(
    calculation_setup, tmp_path
):
    calculated = run(calculation_setup)
    files = StandArtifacts(tmp_path / "files")
    doc = files.publish_query(calculated.processed, calculated.embeddings, "profile")
    assert doc["completeness"] == "COMPLETE" and doc["processing_id"] == "profile"
    assert doc["photo_sha"] == calculated.processed.input_sha256
    region = doc["regions"][0]
    original = calculated.processed.regions[0]
    assert region["ordinal"] == 1 and region["enabled"] is True
    assert tuple(region["detector_box_xyxy"]) == original.detector_box_xyxy
    assert tuple(region["crop_box_xyxy"]) == original.crop_box_xyxy
    with Image.open(BytesIO(files.read(region["mask_ref"]))) as mask:
        assert mask.mode == "L" and mask.tobytes() == original.mask.pixels
    with Image.open(BytesIO(files.read(region["crop_ref"]))) as crop:
        assert crop.mode == "RGB" and crop.tobytes() == original.rgb_crop.pixels
    assert files.read_query_vectors(doc, "profile") == calculated.embeddings
    before = set(files.root.iterdir())
    assert files.publish_query(calculated.processed, calculated.embeddings, "profile") == doc
    assert set(files.root.iterdir()) == before


def test_no_nails_is_complete_empty_query_without_vector_file(calculation_setup, tmp_path):
    calculation_setup.localizer.result = NailLocalization("NO_NAILS", ())
    calculated = run(calculation_setup)
    files = StandArtifacts(tmp_path / "files")
    doc = files.publish_query(calculated.processed, None, "profile")
    assert doc["status"] == "NO_NAILS" and doc["regions"] == [] and doc["vectors_ref"] is None
    assert doc["completeness"] == "COMPLETE" and not list(files.root.iterdir())


@pytest.mark.parametrize("change", ["sha", "ordinal", "missing_vectors", "profile"])
def test_inconsistent_query_rejected_before_any_files(calculation_setup, tmp_path, change):
    calculated = run(calculation_setup)
    vectors = calculated.embeddings
    profile = "profile"
    if change == "sha":
        vectors = replace(vectors, input_sha256="c" * 64)
    if change == "ordinal":
        vectors = replace(vectors, photo_ordinal=2)
    if change == "missing_vectors":
        vectors = None
    if change == "profile":
        profile = ""
    files = StandArtifacts(tmp_path / "files")
    with pytest.raises(StandError):
        files.publish_query(calculated.processed, vectors, profile)
    assert not list(files.root.iterdir())


def test_vector_input_requires_same_profile_and_untampered_file(calculation_setup, tmp_path):
    calculated = run(calculation_setup)
    files = StandArtifacts(tmp_path / "files")
    doc = files.publish_query(calculated.processed, calculated.embeddings, "profile")
    with pytest.raises(StandError):
        files.read_query_vectors(doc, "other")
    (files.root / doc["vectors_ref"]).write_bytes(b"tampered")
    with pytest.raises(StandError):
        files.read_query_vectors(doc, "profile")
