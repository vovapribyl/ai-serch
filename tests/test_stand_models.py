"""Concrete composition with intercepted provider imports: never loads a model."""

from dataclasses import replace
from types import SimpleNamespace

import pytest

from product_search.infrastructure.stand_artifacts import StandArtifacts
from product_search.infrastructure.stand_models import StandModelCalculator
from product_search.search.nail_contracts import DecodeProfile, LocalizationProfile
from product_search.search.stand_contracts import StandError
from tests.test_nail_native_bindings import MODELS
from tests.test_stand_api import image_bytes
from tests.test_stand_calculation import setup as calculation_setup
from tests.test_stand_jobs import package, verified

__all__ = ["calculation_setup", "package"]


@pytest.fixture
def binding(tmp_path, calculation_setup, package):
    files = StandArtifacts(tmp_path / "files")
    ref = files.publish(image_bytes(size=(3, 2)), "image/png")
    imports, checks = [], []

    def provider(key, revision, dim):
        return SimpleNamespace(
            model_key=key,
            revision=revision,
            embedding_dim=dim,
            encode_image=lambda image: (1.0,) + (0.0,) * (dim - 1),
        )

    def importer(module):
        imports.append(module)
        return SimpleNamespace(
            OpenClipImageProvider=lambda revision, path, device: provider(
                "openclip_b32", revision, 512
            ),
            TransformersImageProvider=lambda key, revision, path, dim, device: provider(
                key, revision, dim
            ),
        )

    config = {
        "runtime": verified(replace(package, max_vector_bytes=32768)),
        "artifacts": files,
        "catalog": calculation_setup.catalog,
        "corpus_version": "frozen",
        "model_root": tmp_path / "models",
        "models": MODELS,
        "decode_profile": DecodeProfile(20971520, 2359296),
        "localization_profile": LocalizationProfile("a" * 64),
        "localization": calculation_setup.localizer,
        "permit": lambda: True,
        "observe": lambda: {"timestamp": 0, "rss": 1, "mps": 1},
        "clock": lambda: 0,
        "importer": importer,
        "verifier": lambda path, sha: checks.append(sha),
    }
    return SimpleNamespace(
        config=config,
        ref=ref,
        imports=imports,
        checks=checks,
        localizer=calculation_setup.localizer,
    )


def test_composition_is_lazy_and_uses_pinned_three_models_and_actual_artifact(binding):
    calculate = StandModelCalculator(**binding.config)
    assert binding.imports == binding.checks == []
    stages = []
    result = calculate(
        {"kind": "INITIAL", "photo_ref": binding.ref, "photo_sha": binding.ref}, stages.append
    )
    assert len(binding.imports) == len(binding.checks) == 3
    assert result.processed.input_sha256 == binding.ref
    assert len(result.results) == 7 and all(len(r.rankings) == 2 for r in result.results)
    assert result.embedding_revisions == tuple((m.model_key, m.revision) for m in MODELS)
    assert stages == ["LOCALIZATION", "EMBEDDING", "RANKING"]


@pytest.mark.parametrize("reason", ["permit", "observation", "oversized", "profile"])
def test_unready_runtime_never_imports_sdk(binding, reason):
    if reason == "permit":
        binding.config["permit"] = lambda: False
    if reason == "observation":
        binding.config["observe"] = lambda: {"timestamp": 0, "rss": float("nan"), "mps": 1}
    if reason == "oversized":
        binding.config["observe"] = lambda: {"timestamp": 0, "rss": 10001, "mps": 1}
    if reason == "profile":
        binding.config["decode_profile"] = DecodeProfile(20971521, 2359296)
    with pytest.raises(StandError):
        calculate = StandModelCalculator(**binding.config)
        calculate(
            {"kind": "INITIAL", "photo_ref": binding.ref, "photo_sha": binding.ref}, lambda s: None
        )
    assert not binding.imports


def test_no_nails_skips_all_providers(binding):
    from product_search.search.nail_contracts import NailLocalization

    binding.localizer.result = NailLocalization("NO_NAILS", ())
    result = StandModelCalculator(**binding.config)(
        {"kind": "INITIAL", "photo_ref": binding.ref, "photo_sha": binding.ref}, lambda s: None
    )
    assert result.outcome == "NO_NAILS" and not binding.imports


def test_wrong_source_and_arbitrary_paths_never_reach_localization(binding):
    calculate = StandModelCalculator(**binding.config)
    with pytest.raises(StandError):
        calculate(
            {"kind": "INITIAL", "photo_ref": "../../file", "photo_sha": binding.ref}, lambda s: None
        )
    assert not binding.imports


def test_fresh_admission_is_rechecked_for_each_model_even_when_cached(binding):
    decisions = iter([True] * 8 + [False] * 20)
    binding.config["permit"] = lambda: next(decisions)
    calculate = StandModelCalculator(**binding.config)
    with pytest.raises((StandError, ValueError)):
        calculate(
            {"kind": "INITIAL", "photo_ref": binding.ref, "photo_sha": binding.ref}, lambda s: None
        )
    assert len(binding.imports) < 3
