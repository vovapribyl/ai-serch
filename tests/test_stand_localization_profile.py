import hashlib
import json
from types import SimpleNamespace

import pytest

from product_search.infrastructure.stand_composition import verify_localization
from product_search.infrastructure.stand_profile import canonical
from product_search.search.stand_contracts import StandError
from tests.test_candidate_i_bootstrap import bootstrap_inputs


@pytest.mark.parametrize("size,accepted", [(172505, True), (1048577, False)])
def test_localizer_lock_has_separate_bounded_budget(tmp_path, monkeypatch, size, accepted):
    from services.candidate_i import bootstrap

    manifest, files, _, _ = bootstrap_inputs(tmp_path)
    lock = files["lock"].read_bytes()
    files["lock"].write_bytes(lock + b"#" * (size - len(lock)))
    config = json.loads(files["config"].read_bytes())
    config["dependency_lock_fingerprint"] = (
        "sha256:" + hashlib.sha256(files["lock"].read_bytes()).hexdigest()
    )
    del config["config_fingerprint"]
    config["config_fingerprint"] = "sha256:" + hashlib.sha256(canonical(config)).hexdigest()
    files["config"].write_bytes(canonical(config))
    for name in ("config", "lock"):
        raw = files[name].read_bytes()
        manifest["files"][name] = {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    fingerprint = hashlib.sha256(canonical(manifest)).hexdigest()
    profile = SimpleNamespace(
        documents={
            "localization_runtime_ref": {"manifest": manifest, "files": files},
            "runtime_environment_ref": {
                **manifest["runtime"],
                "packages": manifest["packages"],
                "vcs": manifest["vcs"],
            },
            "processing_snapshot_ref": {
                "localization_profile": {"extractor_fingerprint": fingerprint}
            },
        },
        runtime=SimpleNamespace(
            package=SimpleNamespace(max_pixels=10000, max_regions=10, max_wire_bytes=1000000)
        ),
    )
    monkeypatch.delenv("PYTORCH_ENABLE_MPS_FALLBACK", raising=False)
    monkeypatch.setattr(bootstrap, "installed_inventory", lambda: manifest["packages"])
    monkeypatch.setattr(bootstrap, "installed_vcs", lambda: manifest["vcs"])
    if accepted:
        assert verify_localization(profile) is True
        files["lock"].write_bytes(b"x" * size)
        with pytest.raises(StandError, match="STAND_NOT_READY"):
            verify_localization(profile)
    else:
        with pytest.raises(StandError, match="STAND_NOT_READY"):
            verify_localization(profile)
