import hashlib
import json
import platform
import time
from dataclasses import asdict
from pathlib import Path

import pytest

from product_search.infrastructure.nail_build_composition import publish_private_json
from product_search.infrastructure.stand_profile import load_stand_profile
from product_search.search.stand_contracts import StandError
from tests.test_nail_native_bindings import MODELS
from tests.test_stand_api import setup as http_setup
from tests.test_stand_catalog import frozen
from tests.test_stand_jobs import package

__all__ = ["frozen", "http_setup", "package"]


def write(path, value):
    publish_private_json(path, value)
    return {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


@pytest.fixture
def profile_files(tmp_path, package, frozen, http_setup):
    tmp_path.chmod(0o700)
    ip, sha, ledger_sha, index = frozen
    _, app, _ = http_setup
    processing = json.loads(json.dumps(app.context["processing"]))
    for row, model in zip(processing["models"], MODELS):
        row["revision"], row["manifest_digest"] = model.revision, model.manifest_sha256
    processing["decode_profile"] = {"max_source_bytes": 20971520, "max_decoded_pixels": 2359296}
    processing["localization_profile"] = {"extractor_fingerprint": "a" * 64}
    processing["catalog_profile"] = index["profile"]
    bindings = {}
    for name in ("model_root", "shared_runtime_root", "stand_artifact_root", "corpus_assets_root"):
        folder = tmp_path / name
        folder.mkdir(mode=0o700)
        bindings[name] = str(folder)
    bindings["corpus_manifest_ref"] = {
        "path": str(ip),
        "sha256": sha,
        "ledger_sha256": ledger_sha,
        "version": "frozen",
    }
    docs = {
        "processing_snapshot_ref": processing,
        "localization_runtime_ref": {"manifest": {}, "files": {}},
        "code_inventory_ref": {"src/product_search/main.py": "a" * 64},
        "runtime_environment_ref": {
            "python": platform.python_version(),
            "machine": platform.machine(),
            "packages": ["synthetic==1"],
            "vcs": {"lang-sam": "a" * 40, "sam-2": "b" * 40},
            "device": "mps",
            "dtype": "float32",
            "operator_fallback": None,
        },
        "claims_ref": {"actions": ["PHOTO_CHECK_INITIAL", "MASK_RECALCULATION"]},
        "database_target_ref": {
            "host": "127.0.0.1",
            "port": 5432,
            "database": "stand_test_synthetic",
            "user": "stand_test",
            "schema": "public",
        },
    }
    for key, value in docs.items():
        bindings[key] = write(tmp_path / (key + ".json"), value)
    models = [asdict(m) for m in MODELS]
    canonical = lambda v: hashlib.sha256(
        json.dumps(v, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()
    execution = asdict(package)
    execution.update(
        input_set_sha=sha,
        semantic_profile_sha=bindings["processing_snapshot_ref"]["sha256"],
        code_sha=canonical(docs["code_inventory_ref"]),
        model_sha=canonical(models),
        runtime_sha=bindings["runtime_environment_ref"]["sha256"],
        claims_sha=bindings["claims_ref"]["sha256"],
    )
    caps = {
        key: execution[key]
        for key in (
            "max_source_bytes",
            "max_pixels",
            "max_regions",
            "max_wire_bytes",
            "max_vector_bytes",
            "max_admissions",
            "rss_ceiling_bytes",
            "mps_ceiling_bytes",
        )
    }
    value = {
        "status": "CONFIGURED",
        "device": "mps",
        "models": models,
        "execution_package": execution,
        "ceilings": caps,
        "bindings": bindings,
    }
    ref = write(tmp_path / "stand-profile.json", value)
    authorization = write(
        tmp_path / "authorization.json",
        {
            "status": "APPROVED_BY_OWNER",
            "action": "PHOTO_CHECK_INITIAL",
            "profile_sha256": ref["sha256"],
            "expires_at": time.time() + 3600,
        },
    )
    return ref, authorization, value


def test_complete_profile_is_pinned_and_does_not_import_sdk(profile_files):
    ref, authorization, value = profile_files
    profile = load_stand_profile(Path(ref["path"]), ref["sha256"], authorization)
    assert profile.runtime.package.max_regions == 10
    assert profile.data["models"] == value["models"]
    snapshot = profile.data
    snapshot["device"] = "cuda"
    assert profile.data["device"] == "mps"


@pytest.mark.parametrize(
    "bad", ["profile_sha", "expired", "foreign_grant", "null", "ceiling", "model", "remote_db"]
)
def test_bad_profile_cannot_authorize_execution(profile_files, bad):
    ref, auth, value = profile_files
    if bad == "profile_sha":
        ref["sha256"] = "f" * 64
    elif bad in ("expired", "foreign_grant"):
        grant = {
            "status": "APPROVED_BY_OWNER",
            "action": "PHOTO_CHECK_INITIAL",
            "profile_sha256": ref["sha256"],
            "expires_at": 0 if bad == "expired" else time.time() + 10,
        }
        if bad == "foreign_grant":
            grant["profile_sha256"] = "f" * 64
        auth = write(Path(auth["path"]), grant)
    else:
        if bad == "null":
            value["execution_package"]["rss_ceiling_bytes"] = None
        if bad == "ceiling":
            value["ceilings"]["max_regions"] = 9
        if bad == "model":
            value["models"][0]["revision"] = "wrong"
        if bad == "remote_db":
            value["bindings"]["database_target_ref"] = write(
                Path(ref["path"]).parent / "target.json",
                {
                    "host": "example.com",
                    "port": 5432,
                    "database": "db",
                    "user": "user",
                    "schema": "public",
                },
            )
        ref = write(Path(ref["path"]), value)
        auth = write(
            Path(auth["path"]),
            {
                "status": "APPROVED_BY_OWNER",
                "action": "PHOTO_CHECK_INITIAL",
                "profile_sha256": ref["sha256"],
                "expires_at": time.time() + 3600,
            },
        )
    with pytest.raises(StandError, match="STAND_NOT_READY"):
        load_stand_profile(Path(ref["path"]), ref["sha256"], auth)


def test_repository_template_cannot_start_even_with_a_grant(tmp_path):
    source = (
        Path(__file__).resolve().parents[1]
        / "specs/002-local-test-stand/runtime-profile.template.json"
    )
    ref = write(tmp_path / "profile.json", json.loads(source.read_text()))
    auth = write(
        tmp_path / "auth.json",
        {
            "status": "APPROVED_BY_OWNER",
            "action": "PHOTO_CHECK_INITIAL",
            "profile_sha256": ref["sha256"],
            "expires_at": time.time() + 10,
        },
    )
    with pytest.raises(StandError):
        load_stand_profile(Path(ref["path"]), ref["sha256"], auth)


@pytest.mark.parametrize("bad", ["fifo", "symlink", "permissions", "nested_roots"])
def test_private_profile_and_roots_are_fail_closed(profile_files, bad):
    import os

    ref, auth, value = profile_files
    path = Path(ref["path"])
    if bad == "fifo":
        path.unlink()
        os.mkfifo(path, 0o600)
    elif bad == "symlink":
        target = path.with_name("real-profile.json")
        path.rename(target)
        path.symlink_to(target)
    elif bad == "permissions":
        path.chmod(0o644)
    else:
        nested = Path(value["bindings"]["corpus_assets_root"]) / "nested"
        nested.mkdir(mode=0o700)
        value["bindings"]["stand_artifact_root"] = str(nested)
        ref = write(path, value)
        auth = write(
            Path(auth["path"]),
            {
                "status": "APPROVED_BY_OWNER",
                "action": "PHOTO_CHECK_INITIAL",
                "profile_sha256": ref["sha256"],
                "expires_at": time.time() + 3600,
            },
        )
    with pytest.raises(StandError):
        load_stand_profile(Path(ref["path"]), ref["sha256"], auth)
