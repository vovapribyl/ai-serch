"""Private pinned stand configuration. Loading never starts SQL, workers or SDKs."""

import hashlib
import json
import re
import time
from dataclasses import dataclass
from pathlib import Path

from product_search.search.nail_contracts import DecodeProfile, LocalizationProfile, ModelIdentity
from product_search.search.replenishment_contracts import ExecutionPackage
from product_search.search.stand_contracts import StandError
from product_search.search.stand_ranking import NAMES

from .nail_native_bindings import MODEL_PINS
from .nail_runtime import validate_runtime_root
from .stand_jobs import _finite
from .stand_runtime import verify_runtime
from .stand_worker import read_private_snapshot

CONTROL_LIMIT = 65536
ROOTS = ("model_root", "shared_runtime_root", "stand_artifact_root", "corpus_assets_root")
REFS = (
    "corpus_manifest_ref",
    "processing_snapshot_ref",
    "localization_runtime_ref",
    "database_target_ref",
    "code_inventory_ref",
    "runtime_environment_ref",
    "claims_ref",
)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _ref(value):
    if (
        type(value) is not dict
        or type(value.get("path")) is not str
        or not Path(value["path"]).is_absolute()
        or type(value.get("sha256")) is not str
        or re.fullmatch("[0-9a-f]{64}", value["sha256"]) is None
    ):
        raise ValueError("Pinned absolute reference required")
    return Path(value["path"])


def read_ref(value):
    return read_private_snapshot(_ref(value), max_bytes=CONTROL_LIMIT, expected_sha=value["sha256"])


@dataclass(frozen=True)
class StandProfile:
    path: Path
    sha256: str
    runtime: object
    _document: bytes
    _documents: bytes
    _authorization: bytes

    @property
    def data(self):
        return json.loads(self._document)

    @property
    def documents(self):
        return json.loads(self._documents)

    def authorized(self, *, now=None):
        try:
            grant = read_ref(json.loads(self._authorization))
            at = time.time() if now is None else now
            return (
                grant["status"] == "APPROVED_BY_OWNER"
                and grant["action"] == "PHOTO_CHECK_INITIAL"
                and grant["profile_sha256"] == self.sha256
                and _finite(at)
                and _finite(grant["expires_at"])
                and at < grant["expires_at"]
            )
        except Exception:  # noqa: BLE001 -- a missing/revoked/mutated permission never authorizes native work.
            return False


def load_stand_profile(path, expected_sha, authorization):
    try:
        ref = {"path": str(path), "sha256": expected_sha}
        value = read_ref(ref)
        if value["status"] != "CONFIGURED" or value["device"] != "mps":
            raise ValueError()
        # The independent grant binds these exact profile bytes; no self-grant field.
        package = ExecutionPackage(**value["execution_package"])
        draft = StandProfile(
            Path(path), expected_sha, None, canonical(value), b"{}", canonical(authorization)
        )
        if not draft.authorized():
            raise ValueError()
        models = tuple(ModelIdentity(**m) for m in value["models"])
        if (
            tuple((m.model_key, m.revision, m.manifest_sha256, m.dimension) for m in models)
            != MODEL_PINS
        ):
            raise ValueError()
        bindings = value["bindings"]
        if set(bindings) != set(ROOTS + REFS):
            raise ValueError()
        for name in ROOTS:
            if type(bindings[name]) is not str or not Path(bindings[name]).is_absolute():
                raise ValueError()
            validate_runtime_root(Path(bindings[name]))
        roots = [Path(bindings[k]).resolve() for k in ROOTS]
        if any(
            a == b or a in b.parents or b in a.parents
            for i, a in enumerate(roots)
            for b in roots[i + 1 :]
        ):
            raise ValueError()
        documents = {name: read_ref(bindings[name]) for name in REFS}
        expected = {
            "input_set_sha": bindings["corpus_manifest_ref"]["sha256"],
            "semantic_profile_sha": bindings["processing_snapshot_ref"]["sha256"],
            "code_sha": hashlib.sha256(canonical(documents["code_inventory_ref"])).hexdigest(),
            "model_sha": hashlib.sha256(canonical(value["models"])).hexdigest(),
            "runtime_sha": bindings["runtime_environment_ref"]["sha256"],
            "claims_sha": bindings["claims_ref"]["sha256"],
        }
        runtime = verify_runtime(package, expected, value["ceilings"])
        if (
            package.db_seconds < 1
            or "PHOTO_CHECK_INITIAL" not in documents["claims_ref"]["actions"]
        ):
            raise ValueError()
        target = documents["database_target_ref"]
        if (
            target["host"] != "127.0.0.1"
            or type(target["port"]) is not int
            or not 1 <= target["port"] <= 65535
            or any(
                type(target[k]) is not str or not target[k] for k in ("database", "user", "schema")
            )
            or re.fullmatch("[A-Za-z_][A-Za-z0-9_]*", target["schema"]) is None
        ):
            raise ValueError()
        processing = documents["processing_snapshot_ref"]
        if not processing["id"] or re.fullmatch("[0-9a-f]{64}", processing["fingerprint"]) is None:
            raise ValueError()
        decode = DecodeProfile(**processing["decode_profile"])
        LocalizationProfile(**processing["localization_profile"])
        if (
            decode.max_source_bytes > package.max_source_bytes
            or decode.max_decoded_pixels > package.max_pixels
        ):
            raise ValueError()
        aliases = dict(zip(NAMES, (m.model_key for m in models)))
        identity = tuple(
            (
                aliases.get(m["model_key"], m["model_key"]),
                m["revision"],
                m["manifest_digest"],
                m["dimension"],
            )
            for m in processing["models"]
        )
        if (
            identity != MODEL_PINS
            or processing["catalog_profile"] != documents["corpus_manifest_ref"]["profile"]
        ):
            raise ValueError()
        corpus = bindings["corpus_manifest_ref"]
        if (
            type(corpus["version"]) is not str
            or not corpus["version"]
            or re.fullmatch("[0-9a-f]{64}", corpus["ledger_sha256"]) is None
        ):
            raise ValueError()
        return StandProfile(
            Path(path),
            expected_sha,
            runtime,
            canonical(value),
            canonical(documents),
            canonical(authorization),
        )
    except Exception:  # noqa: BLE001 -- private paths, grants and SQL targets never escape startup errors.
        raise StandError("STAND_NOT_READY") from None
